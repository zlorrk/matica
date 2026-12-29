# -*- coding: utf-8 -*-
# ============================================================
# СТЕНД: новая логика оператора (решение 21.11 вечер, схема 01.png)
# Проверка двух типов ошибок и реакции принтера. Основные файлы
# НЕ трогаются - стенд перекрывает Rst наследованием:
#   class StandDriver(ChicaDriver): cmd_clear_error = пусто.
# cmd_write внутри драйвера зовет self.cmd_clear_error() - вызовется
# перекрытый метод, Rst физически не уйдет (usb_driver.py остается V1).
#
# ЧТО ПРОВЕРЯЕМ:
#   ТИП 1 (ошибка захвата, Л2): FEEDER EMPTY / TIMEOUT при Si ->
#     инструкция -> кнопка панели -> «Да» -> повтор Si ТОЙ ЖЕ карты.
#     Вопрос стенда: принимает ли принтер команды ПОСЛЕ нажатия кнопки.
#   ТИП 2 (ошибка кодирования, Л1+Л2): ERROR MAGN / T / тихая TIMEOUT
#     -> инструкция (переложить прошлую карту + кнопка панели) ->
#     принтер сам перекодирует -> «Да» -> Smr всех записываемых дорожек
#     -> совпало: Se + инкремент (успех той же карты); НЕ совпало:
#     снова ТИП 2 (цикл до совпадения, брака нет).
#   SEND_FAIL / сверка после успешной записи: авто-повтор до 3, исчерпан
#     -> вопрос оператору (Да - писать снова, Нет - Se и конец).
#
# ПРАВИЛА НОВОЙ ЛОГИКИ В СТЕНДЕ:
#   - Rst нигде не отправляется (ошибку снимает кнопка панели);
#   - счетчик растет ТОЛЬКО после Se успешной карты;
#   - карта не выбрасывается без решения оператора (лотка брака нет);
#   - СТОП = Ctrl+C: если карта внутри - Se, конец серии.
#
# СЦЕНАРИЙ ПРОГОНА:
#   1. Карты в лотке, запуск: python stand_operator_logic.py
#   2. ТИП 1: вынуть все карты -> FEEDER EMPTY -> кнопка панели ->
#      Enter -> повтор захвата.
#   3. ТИП 2: ждать спонтанную ошибку записи (в логе 20.11 их было
#      две за вечер). По инструкции: переложить прошлую карту из
#      выходного лотка в приемный, нажать кнопку панели, ДОЖДАТЬСЯ
#      окончания перекодировки (механика, лампы погасли) -> Enter ->
#      стенд читает и сверяет.
#   4. Лог пишется в стенд_лог.txt - прислать ИИ после прогона.
# ============================================================
import time
from logger import logger
from usb_driver import ChicaDriver

LOG_FILE = "стенд_лог.txt"


class StandDriver(ChicaDriver):
    """Драйвер стенда: перекрытие cmd_clear_error - Rst НЕ отправляется
    (новая логика оператора). Все остальное - как в V13.9, файл не тронут."""

    def cmd_clear_error(self):
        # ПУСТО: ошибку снимает кнопка на панели принтера, программный
        # Rst отменен решением 21.11. Логируем, чтобы видеть все точки,
        # где старый код хотел слать Rst.
        logger.log("[СТЕНД] Rst заблокирован (новая логика: кнопка панели)")


class StandCounter(object):
    """Простейший счетчик стенда: '10001=' - как в проекте 20.11.
    get_value() / increment() - тот же интерфейс, что у GlobalCounterSource."""

    def __init__(self, start):
        self.name = "Стендовый счетчик"
        self.current = start

    def get_value(self):
        return "%05d=" % self.current

    def increment(self):
        self.current += 1


def ask_decision(qtype):
    """Диалог оператора в консоли. Возвращает 'retry' или 'cancel'.
    Enter = «Да», n = «Нет». Таймаута нет (в GUI будет 5 минут)."""
    if qtype == "feeder":
        print("=" * 60)
        print("ТИП 1 - ОШИБКА ЗАХВАТА (Л2)")
        print("ОБЯЗАТЕЛЬНО: нажмите кнопку на панели принтера -")
        print("ошибка снимется, принтер готов к работе.")
        print("=" * 60)
    elif qtype == "magn":
        print("=" * 60)
        print("ТИП 2 - ОШИБКА КОДИРОВАНИЯ (Л1+Л2)")
        print("ОБЯЗАТЕЛЬНО:")
        print("1. Переложите карту из выходного лотка в приемный.")
        print("2. Нажмите кнопку на панели принтера - принтер сам")
        print("   заберет карту внутрь и заново ее закодирует.")
        print("3. ДОЖДИТЕСЬ окончания перекодировки (лампы погасли).")
        print("=" * 60)
    elif qtype == "exhausted":
        print("=" * 60)
        print("ПОВТОРЫ ИСЧЕРПАНЫ (3 попытки). Писать ту же карту снова?")
        print("Enter = писать снова (сброс попыток)")
        print("n     = выбросить карту (Se) и закончить серию")
        print("=" * 60)
    ans = input("Enter = Да / n = Нет > ").strip().lower()
    return "retry" if ans != "n" else "cancel"


def verify_tracks(driver, data_list):
    """Smr всех записываемых дорожек, сверка ПО ВХОЖДЕНИЮ.
    Возвращает True, если ВСЕ дорожки сверились."""
    for t, d in data_list:
        logger.log("Проверка чтением (Smr;%d)..." % t)
        rok, rdata, rel = driver.cmd_read(t)
        if rok and d.strip() in rdata:
            logger.log("Сверка дорожки %d пройдена: прочитано %r" % (t, rdata.strip()))
        else:
            bad = rdata if rdata else "VERIFY_FAIL"
            logger.log("Сверка дорожки %d НЕ пройдена: прочитано %r" % (t, bad), "ERROR")
            return False
    return True


def eject_safely(driver, inside):
    """Выброс только если карта внутри. Если принтер в ошибке игнорирует
    Se (10060) - подсказка оператору."""
    if not inside:
        return
    logger.log("Выброс карты (Se)...")
    eok, eres, eel = driver.cmd_eject()
    if not eok:
        logger.log("Выброс не прошел (%s): нажмите кнопку панели и "
                   "уберите карту вручную." % eres, "ERROR")


def main():
    logger.attach(LOG_FILE, "СТЕНД новой логики оператора (22.11)")
    driver = StandDriver()
    if not driver.connect():
        return

    print("СТЕНД новой логики оператора (Ctrl+C = СТОП)")
    raw = input("Стартовый номер (Enter = 10001) > ").strip()
    start = int(raw) if raw.isdigit() else 10001
    counter = StandCounter(start)
    max_retries = 3
    stats = {"ok": 0, "capture_retry": 0, "magn_loop": 0, "exhausted_retry": 0}

    try:
        while True:
            inside = False  # карта внутри принтера?
            input("Готовы. Enter = следующая карта (Ctrl+C = выход) > ")

            # === ТИП 1: захват с диалогом ===
            while True:
                logger.log("Захват карты (Si)...")
                ok, resp, elapsed = driver.cmd_capture()
                if ok:
                    logger.log("Карта в позиции синхронизации (%.2f сек)." % elapsed)
                    inside = True
                    break
                if resp == "FEEDER EMPTY":
                    logger.log("Карта не захвачена (FEEDER EMPTY, %.2f сек)." % elapsed, "ERROR")
                else:
                    logger.log("Захват не удался: %s (%.2f сек)." % (resp, elapsed), "ERROR")
                stats["capture_retry"] += 1
                if ask_decision("feeder") == "cancel":
                    logger.log("Серия остановлена оператором (ТИП 1, отказ).")
                    eject_safely(driver, inside)
                    raise SystemExit

            # === Данные ===
            data_list = [(2, counter.get_value())]
            logger.log("Дорожка 2: подготовлены данные '%s'" % data_list[0][1])

            # === ТИП 2: запись с перекодировкой кнопкой оператора ===
            success = False
            attempt = 1
            while True:
                logger.log("Попытка записи %d..." % attempt)
                ok, resp, elapsed = driver.cmd_write(data_list, True)

                if not ok:
                    if resp == "SEND_FAIL":
                        # Сбой ОТПРАВКИ (USB): кнопка панели ни при чем.
                        logger.log("Ошибка записи: SEND_FAIL (%.2f сек)." % elapsed, "ERROR")
                        attempt += 1
                        if attempt > max_retries:
                            if ask_decision("exhausted") == "retry":
                                stats["exhausted_retry"] += 1
                                attempt = 1
                                continue
                            logger.log("Серия остановлена оператором (SEND_FAIL, отказ).")
                            eject_safely(driver, inside)
                            raise SystemExit
                        time.sleep(0.5)
                        continue
                    # ЛЮБАЯ ошибка записи -> ТИП 2
                    logger.log("Ошибка записи: %s (%.2f сек)." % (resp, elapsed), "ERROR")
                    if ask_decision("magn") == "cancel":
                        logger.log("Серия остановлена оператором (ТИП 2, отказ).")
                        eject_safely(driver, inside)  # карта внутри
                        raise SystemExit
                    # «Да»: принтер сам перекодировал - проверяем ЧТЕНИЕМ
                    if verify_tracks(driver, data_list):
                        logger.log("Перекодировка подтверждена чтением.")
                        stats["magn_loop"] += 1
                        success = True
                        break
                    # НЕ совпало - возврат в начало ТИПА 2 (цикл)
                    logger.log("Перекодировка НЕ подтвердилась чтением - ТИП 2 заново.", "ERROR")
                    stats["magn_loop"] += 1
                    continue

                logger.log("Запись завершена (%.2f сек)." % elapsed)
                logger.log("Проверка записи (Smr): ВКЛ (дорожки: 2)")

                # Сверка после УСПЕШНОЙ записи (в стенде всегда ВКЛ)
                if verify_tracks(driver, data_list):
                    success = True
                    break
                logger.log("Сверка НЕ пройдена - повтор записи.", "ERROR")
                attempt += 1
                if attempt > max_retries:
                    if ask_decision("exhausted") == "retry":
                        stats["exhausted_retry"] += 1
                        attempt = 1
                        continue
                    logger.log("Серия остановлена оператором (сверка, отказ).")
                    eject_safely(driver, inside)
                    raise SystemExit

            # === Успех: выброс и инкремент ===
            if success:
                eject_safely(driver, inside)
                inside = False
                counter.increment()
                stats["ok"] += 1
                logger.log("Карта ОК. Счетчик -> %s" % counter.get_value())

    except KeyboardInterrupt:
        logger.log("СТОП (Ctrl+C).")
        eject_safely(driver, inside if 'inside' in dir() else False)
    except SystemExit:
        pass
    finally:
        logger.log("ИТОГ: успехов=%d, повторов захвата=%d, циклов ТИП 2=%d, "
                   "сбросов попыток=%d" % (stats["ok"], stats["capture_retry"],
                   stats["magn_loop"], stats["exhausted_retry"]))
        driver.disconnect()


if __name__ == "__main__":
    main()

# === EOF: stand_operator_logic.py | V2 ===

