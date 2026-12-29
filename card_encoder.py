# -*- coding: utf-8 -*-
# ============================================================
# КОДИРОВЩИК MATICA CHICA — card_encoder.py
# Алгоритм (НОВАЯ ЛОГИКА ОПЕРАТОРА, схема 01.png, подтверждена
# стендовым прогоном 21.11 17:10-17:12 - стенд_лог.txt):
#   1. flush_buffer
#   2. Si (захват). Неудача -> ТИП 1: ОБЯЗАТЕЛЬНО нажать кнопку
#      панели принтера (ошибка гаснет, принтер готов) -> «Да» -
#      повтор захвата ТОЙ ЖЕ карты. Отказ/СТОП - конец серии.
#   3. Pmc;h  4. Dm;N;DATA  5. Smw (стенка тишины 7 сек).
#      Ошибка (ERROR MAGN / T / тихая TIMEOUT) -> ТИП 2:
#      1) переложить прошлую карту из выходного лотка в приемный;
#      2) кнопка панели - принтер сам заберет карту и заново
#      закодирует -> «Да» - Smr всех записываемых дорожек:
#      совпало - Se + инкремент (успех ТОЙ ЖЕ карты);
#      НЕ совпало - ЦИКЛ ТИПА 2 заново (до совпадения), брака НЕТ -
#      лотка брака нет, карты не пропускаем. Отказ - Se, конец.
#   6. Чекбокс проверки: сверка всех записываемых дорожек после
#      УСПЕШНОЙ записи. Не пройдена - авто-повтор до max_retries,
#      исчерпаны - вопрос оператору (Да - писать снова, Нет - Se).
#   7. Se (выброс) -> инкремент счетчиков -> следующая карта.
# Rst ИЗ РАБОЧИХ ВЕТОК УБРАН (подтверждено стендом: Smr проходит
# даже при фоне 'ERROR MAGN', кнопка панели гасит ошибку).
#
# Правки по прогону стенда (структура 21.11 вечер):
#  - REJECTED_SAME_NUMBER УДАЛЕН: брака автоматом нет.
#  - исчерпание авто-повторов (SEND_FAIL, сверка после успеха) -
#    вопрос оператору "exhausted" (Да - писать снова с нуля,
#    Нет - Se и конец серии).
#  - СТОП: карта внутри -> Sr (осознанное решение оператора).
# Ss в цепочке НЕТ. Сверка ПО ВХОЖДЕНИЮ (V13.6, потоки дают
# обрывки). Аварийные строки - КРАСНЫМ (ERROR).
# V3 (база данных): шаг 0 - проверка готовности дорожек ДО Si
# (check_ready у DatabaseSource): конец базы - чистое завершение
# серии (DB_END), пустая ячейка/нет базы - авария (DB_EMPTY).
# Инкремент базы дедуплицируется по общему store: одна база
# сдвигается ОДИН раз за карту (две дорожки на одной базе не
# уезжают друг от друга).
# ============================================================
import time
from logger import logger


class CardEncoder(object):
    def __init__(self, driver):
        self.driver = driver
        self.track_sources = {1: None, 2: None, 3: None}
        self.verify_enabled = False

    def set_track_source(self, track_num, source):
        """GUI вызывает этот метод перед каждой серией"""
        self.track_sources[track_num] = source

    def set_verify(self, flag):
        """Включение/выключение проверки записи чтением Smr"""
        self.verify_enabled = bool(flag)

    def _get_data_for_tracks(self, enabled_tracks):
        """Генерирует данные для указанных дорожек"""
        data_to_write = []
        for t in enabled_tracks:
            src = self.track_sources.get(t)
            if src:
                val = src.get_value()
                if val:
                    data_to_write.append((t, val))
                    logger.log("Дорожка %d: подготовлены данные '%s'" % (t, val))
        return data_to_write

    def _verify_tracks(self, data_list, emit):
        """Smr всех записываемых дорожек, сверка ПО ВХОЖДЕНИЮ
        (подтверждено стендом: чтение проходит даже при фоне
        'ERROR MAGN'). Возвращает True, если ВСЕ дорожки сверились.
        V5 (правка 2.2 ANALIZ): сверка БЕЗ strip. Раньше было
        d.strip() in rdata - если записанная строка из одних пробелов
        (или пустая), d.strip() давал '' и '' in rdata всегда True:
        сверка «проходила» на любом ответе принтера. Теперь сверяем
        строку КАК ЕСТЬ (d in rdata) - по мастеру: записанная DATA
        должна СОДЕРЖАТЬСЯ в прочитанном токене. Плюс явная защита:
        пустая/пробельная запись - аномалия (до сюда не должно
        доходить после шага 0), считаем провалом."""
        for t, d in data_list:
            emit("Проверка чтением (Smr;%d)..." % t, 0.7)
            rok, rdata, rel = self.driver.cmd_read(t)
            # Пустая/пробельная запись - сверять нечего, это не успех
            if d.strip() == "":
                emit("Сверка дорожки %d НЕ пройдена: пустая запись" % t,
                     0.7, "ERROR")
                return False
            if rok and d in rdata:
                emit("Сверка дорожки %d пройдена: прочитано %r"
                     % (t, rdata.strip()), 0.8)
            else:
                bad = rdata if rdata else "VERIFY_FAIL"
                emit("Сверка дорожки %d НЕ пройдена: прочитано %r"
                     % (t, bad), 0.7, "ERROR")
                return False
        return True

    def _capture_card(self, emit, ask_decision, stopped):
        """Si до 10 сек. ЛЮБАЯ неудача -> ТИП 1 (подтверждено стендом:
        после нажатия кнопки панели Si принимается без Rst). Отказ
        оператора -> "CANCELLED". Возвращает (ok, токен_причины)."""
        while True:
            if stopped():
                return False, "STOPPED"
            emit("Захват карты (Si)...", 0.1)
            ok, resp, elapsed = self.driver.cmd_capture()
            if ok:
                emit("Карта в позиции синхронизации (%.2f сек)." % elapsed, 0.2)
                return True, resp
            if resp == "FEEDER EMPTY":
                emit("Карта не захвачена (FEEDER EMPTY, %.2f сек)." % elapsed, 0.0, "ERROR")
            else:
                emit("Захват не удался: %s (%.2f сек)." % (resp, elapsed), 0.0, "ERROR")
            # Rst НЕ отправляем: ошибку снимает кнопка панели (ТИП 1)
            decision = "reject"
            if ask_decision:
                decision = ask_decision("feeder")
            if decision == "retry":
                continue  # Повтор захвата ТОЙ ЖЕ карты
            return False, "CANCELLED"

    def _write_and_verify(self, data_list, hico, max_retries,
                          emit, ask_decision, stopped):
        """Pmc;h -> Dm;N;DATA -> Smw. Ошибка -> ЦИКЛ ТИПА 2 (до
        совпадения чтением, брака нет). Сверка после успешной записи
        - авто-повтор до max_retries, исчерпано - вопрос оператору.
        Возвращает (success, причина)."""
        attempt = 1
        while True:
            if stopped():
                return False, "STOPPED"

            if attempt > 1:
                emit("Повтор записи (попытка %d)..." % attempt, 0.4)
            ok, resp, elapsed = self.driver.cmd_write(data_list, hico)

            if not ok:
                if resp == "SEND_FAIL":
                    # Сбой ОТПРАВКИ (USB): кнопка панели ни при чем.
                    emit("Ошибка записи: SEND_FAIL (%.2f сек)." % elapsed, 0.3, "ERROR")
                    attempt += 1
                    if attempt > max_retries:
                        # Лотка брака нет - решение за оператором
                        decision = "reject"
                        if ask_decision:
                            decision = ask_decision("exhausted")
                        if decision == "retry":
                            attempt = 1  # Сброс попыток - писать снова
                            continue
                        emit("Выброс карты (Se)...", 1.0)
                        self.driver.cmd_eject()
                        return False, "CANCELLED"
                    time.sleep(0.5)
                    continue

                # ЛЮБАЯ ошибка записи -> ЦИКЛ ТИПА 2 (подтверждено
                # стендом: Smr проходит при фоне 'ERROR MAGN')
                emit("Ошибка записи: %s (%.2f сек)." % (resp, elapsed), 0.3, "ERROR")
                while True:
                    if stopped():
                        return False, "STOPPED"
                    decision = "reject"
                    if ask_decision:
                        decision = ask_decision("magn")
                    if decision != "retry":
                        # Отказ: карта ВНУТРИ принтера - выбрасываем
                        emit("Выброс карты (Se)...", 1.0)
                        eok, eres, _eel = self.driver.cmd_eject()
                        if not eok:
                            emit("Выброс не прошел (%s): нажмите кнопку панели и "
                                 "уберите карту вручную." % eres, 1.0, "ERROR")
                        return False, "CANCELLED"
                    if self._verify_tracks(data_list, emit):
                        emit("Перекодировка подтверждена чтением.", 0.8)
                        return True, ""
                    # НЕ совпало - ЦИКЛ ТИПА 2 заново: снова диалог,
                    # оператор снова перекодирует. До совпадения.
                    emit("Перекодировка НЕ подтвердилась чтением - ТИП 2 заново.", 1.0, "ERROR")

            emit("Запись завершена (%.2f сек)." % elapsed, 0.6)
            emit("Проверка записи (Smr): %s (дорожки: %s)"
                 % ("ВКЛ" if self.verify_enabled else "ВЫКЛ",
                    ",".join([str(t) for t, _ in data_list])), 0.6)

            if not self.verify_enabled:
                return True, ""

            # Сверка после УСПЕШНОЙ записи: карта на позиции, принтер
            # в норме - авто-повтор записи до max_retries
            if not self._verify_tracks(data_list, emit):
                attempt += 1
                if attempt > max_retries:
                    decision = "reject"
                    if ask_decision:
                        decision = ask_decision("exhausted")
                    if decision == "retry":
                        attempt = 1
                        continue
                    emit("Выброс карты (Se)...", 1.0)
                    self.driver.cmd_eject()
                    return False, "CANCELLED"
                continue
            return True, ""

    def _increment_sources(self, enabled_tracks):
        """Инкремент - ОДИН РАЗ на уникальный СЧЕТЧИК за одну карту.
        Контейнеры (is_container) обходятся рекурсивно, дедупликация
        по id объекта. V3: источники на ОДНОЙ общей базе дедуплицируются
        по id(store) - база сдвигается ОДИН раз за карту."""
        seen = set()
        seen_stores = set()   # V3: дедуп по ОБЩЕЙ базе
        to_increment = []

        def collect(src):
            if src is None or id(src) in seen:
                return
            seen.add(id(src))
            if getattr(src, "is_container", False):
                # Контейнер: сам не инкрементируем, спускаемся к детям
                collect(getattr(src, "source1", None))
                collect(getattr(src, "source2", None))
            elif hasattr(src, "increment"):
                # V3: две дорожки на ОДНОЙ базе - сдвиг строки ОДИН раз
                # за карту. Дедуп по id(store), не по id(источника).
                store = getattr(src, "store", None)
                if store is not None:
                    if id(store) in seen_stores:
                        return
                    seen_stores.add(id(store))
                to_increment.append(src)

        for t in enabled_tracks:
            collect(self.track_sources.get(t))

        for src in to_increment:
            src.increment()
            logger.log("Счетчик '%s' -> %s" % (src.name, src.get_value()))

    def encode_card(self, enabled_tracks, hico=True, max_retries=3,
                    on_event=None, ask_decision=None, should_stop=None):
        """
        Главный метод. Возвращает словарь с результатом.
        ask_decision(qtype): "feeder" (ТИП 1) / "magn" (ТИП 2) /
        "exhausted" (попытки исчерпаны). Возвращает "retry"/"reject".
        Возвращаемые причины: "OK", "CANCELLED", "STOPPED",
        "NO_DATA", "DB_END" (база кончилась - чистый конец),
        "DB_EMPTY" (база не загружена / пустая ячейка - авария).
        Автоматического брака НЕТ - карты не пропускаем.
        """
        def emit(msg, prog, level="INFO"):
            logger.log(msg, level)
            if on_event:
                on_event(msg, prog)

        def stopped():
            if should_stop and should_stop():
                emit("Остановлено оператором.", 0.0)
                return True
            return False

        # === 0. Проверка готовности дорожек (база + текст/счетчик) ===
        # ДО Si: карта не тратится. Конец базы - ЧИСТОЕ завершение серии
        # (DB_END, как нормальный конец работы). Пустая ячейка середины
        # или незагруженная база - авария (DB_EMPTY, красным). При паре
        # «счетчик + база» счетчик не уезжает на пустую карту.
        # V6 (правка 2.3 ANALIZ): проверяем не только базы, но и
        # источники остальных типов (Текст, Счетчик). Раньше пустой
        # StaticSource("") или счетчик с пустым значением проходили
        # шаг 0 молча - карта захватывалась (Si), потом _get_data
        # возвращал пустой data_list -> NO_DATA -> выброс. Одна карта
        # потрачена впустую. Теперь такой случай ловится ДО Si и
        # возвращается DB_EMPTY (та же ветка, что у пустой базы:
        # красная строка, серия останавливается, карта не тратится).
        for t in enabled_tracks:
            src = self.track_sources.get(t)
            if src is None:
                # Дорожка включена, а источника нет - аномалия
                emit("Дорожка %d: нет источника данных." % t, 0.0, "ERROR")
                return {"success": False, "reason": "DB_EMPTY"}
            if hasattr(src, "check_ready"):
                # База: у нее своя логика (end / empty / ok)
                status, msg = src.check_ready()
                if status == "end":
                    emit(msg, 1.0)
                    return {"success": False, "reason": "DB_END"}
                if status == "empty":
                    emit(msg, 0.0, "ERROR")
                    return {"success": False, "reason": "DB_EMPTY"}
            else:
                # Не база (Текст/Счетчик): проверяем get_value().
                # Пустое значение - карту тратить незачем.
                try:
                    val = src.get_value()
                except Exception as e:
                    emit("Дорожка %d: ошибка получения значения (%s)."
                         % (t, e), 0.0, "ERROR")
                    return {"success": False, "reason": "DB_EMPTY"}
                if not val or val.strip() == "":
                    emit("Дорожка %d: пустое значение - карта не "
                         "захватывается." % t, 0.0, "ERROR")
                    return {"success": False, "reason": "DB_EMPTY"}

        # === 1-2. Захват карты ===
        ok, token = self._capture_card(emit, ask_decision, stopped)
        if not ok:
            return {"success": False, "reason": token}

        # === Подготовка данных ===
        data_list = self._get_data_for_tracks(enabled_tracks)
        if not data_list:
            emit("Ошибка: нет данных для кодирования!", 0.0, "ERROR")
            self.driver.cmd_eject()
            return {"success": False, "reason": "NO_DATA"}

        # === 3-6. Запись (цикл ТИПА 2 при ошибке) ===
        ok, err = self._write_and_verify(data_list, hico, max_retries,
                                         emit, ask_decision, stopped)
        if ok:
            # === 7. Успех: выброс и инкремент ===
            # V4 (правка 2.1 ANALIZ): проверяем результат выброса.
            # Раньше cmd_eject() звался без проверки, а _increment_sources
            # сдвигал счетчик/базу ВСЕГДА - даже если карта застряла и не
            # вышла. Следующая карта получала следующий номер, хотя
            # текущая оставалась в принтере: карт в лотке меньше, чем
            # записей в логе. Теперь при неудачном Se счетчики НЕ
            # сдвигаются, в лог идет красная строка, а серия
            # останавливается (reason EJECT_FAIL): карта внутри, дальше
            # работать нельзя - оператор разберется вручную (кнопка
            # панели / вытащить карту), затем запустит серию снова.
            emit("Выброс карты (Se)...", 0.9)
            eok, eres, eel = self.driver.cmd_eject()
            if not eok:
                emit("Карта записана, но выброс не прошел (%s, %.2f сек): "
                     "счетчик НЕ сдвинут. Уберите карту вручную (кнопка "
                     "панели принтера) и запустите серию снова."
                     % (eres, eel), 1.0, "ERROR")
                return {"success": False, "reason": "EJECT_FAIL"}
            self._increment_sources(enabled_tracks)
            return {"success": True, "reason": "OK"}

        if err == "STOPPED":
            # СТОП: карта внутри - осознанное решение оператора,
            # выбрасываем как брак
            emit("Карта в брак (Sr).", 1.0, "ERROR")
            self.driver.cmd_reject()
        return {"success": False, "reason": err}

# === EOF: card_encoder.py | V6 ===