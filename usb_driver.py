# -*- coding: utf-8 -*-
# usb_driver.py - драйвер Matica Chica (Evolis Pebble4, прошивка 0439).
# V14 (новая логика оператора 21.11, подтверждена стендом 17:10-17:12):
#  - Rst ИЗ РАБОЧИХ ВЕТОК УДАЛЕН. cmd_write при ошибке НЕ вызывает
#    cmd_clear_error: ошибку снимает КНОПКА НА ПАНЕЛИ принтера,
#    энкодер показывает диалог ТИП 2 с ручными действиями оператора.
#    Стенд показал: Smr проходит и дает данные даже при фоне
#    'ERROR MAGN' (17:12:26) - Rst не нужен.
#  - cmd_clear_error оставлен КАК РЕЗЕРВ (рабочим кодом не зовется).
# V13.8 (урок прогона 21.11 12:37 - фантомный успех записи):
#  - КОНТРОЛЬ БЫСТРОГО УСПЕХА: после Rst поток долго молчит. Если
#    "успех" записи приходит быстрее 1.5 сек (12:37:11 - 'OK' за
#    0.01 сек) - это НЕ ответ на Smw, а возобновление вещания после
#    Rst: механическая запись физически занимает от ~2.9 сек. Такой
#    успех мог означать НЕЗАПИСАННУЮ карту. Теперь при успехе
#    быстрее 1.5 сек делаем контрольное чтение дорожки: записанные
#    данные там есть - успех реальный (такое бывало: 10:51, 0.00 сек,
#    сверка подтвердила); нет - считаем записью ошибку, энкодер
#    покажет диалог типа 2 и перезапишет тем же номером.
#  - Wall записи 12.5 сек - как в V13.7: окно при ошибке приходит
#    на ~14-й секунде.
# История: V13.9 - стенка тишины 7 сек (QUIET_SMW_S), возврат ровно
# "TIMEOUT"; V13.8 - контроль быстрого успеха; V13.7 - стенка 15->12.5,
# Rst сразу после ошибки (ОТМЕНЕНО в V14); V13.6 - пульс ожидания
# каждые 3 сек, flush 10 мс, порог фона 0.3; V13.5 - cmd_read без
# фильтра по '=' (символ данных, ставит принтер), сверка по вхождению;
# V13.3 - отменена пауза устоявшегося токена.
import usb.core
import usb.util
import time
import libusb_package
from logger import logger
import config

# Интервал пульса ожидания (сек)
HEARTBEAT_S = 3.0
# Стенка тишины записи (сек) - V13.9. Успешные записи возобновляют
# поток за 2.9-4.8 сек (22 замера из логов). Молчание дольше
# QUIET_SMW_S = тихая ошибка: лампочки через USB не читаются,
# поток молчит все 12.5 сек (уроки 11:36 и 13:41). Окно ошибки
# придет на ~7-й секунде вместо ~14-й. Цена: редкая медленная
# успешная запись (в логе две - 11.39 и 11.94 сек) получит диалог
# типа 2 и перезапись ТЕМ ЖЕ номером - корректность держат контроль
# быстрого успеха и сверка (V13.8), счетчик не растет до успеха.
QUIET_SMW_S = 7.0
# Успех записи быстрее этого порога - подозрителен (возобновление
# потока после Rst, а не ответ на Smw) - требует контрольного чтения.
FAST_SUCCESS_S = 1.5
# V10 (правка U7 ANALIZ, найдено живьём 15:52): сколько РАЗОВЫХ
# Pipe error (EPIPE, Errno 32) считаем «временным глюком USB»,
# прежде чем признать реальный обрыв. Pipe error - сбой ОДНОГО
# пакета, следующая команда может пройти (так работала старая
# версия: молча терпела). 3 подряд - уже не глюк, а мёртвый канал.
# Счётчик сбрасывается при ЛЮБОЙ успешной операции.
PIPE_ERROR_LIMIT = 3


class ChicaDriver(object):
    def __init__(self):
        self.dev = None
        self.ep_out = None
        self.ep_in = None
        self.connected = False
        # V10 (правка U7 ANALIZ): счётчик РАЗОВЫХ Pipe error ПОДРЯД.
        # Сбрасывается при успешной записи/чтении. При достижении
        # PIPE_ERROR_LIMIT - считаем реальным обрывом (connected=False).
        self.pipe_errors = 0

    def connect(self):
        try:
            backend = libusb_package.get_libusb1_backend()
            self.dev = usb.core.find(idVendor=config.VID, idProduct=config.PID, backend=backend)
            if not self.dev:
                logger.log("Принтер не найден (VID=0x%04X, PID=0x%04X)" % (config.VID, config.PID), "ERROR")
                return False
            self.dev.set_configuration()
            cfg = self.dev.get_active_configuration()
            intf = cfg[(0, 0)]
            self.ep_out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT).bEndpointAddress
            self.ep_in = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN).bEndpointAddress
            logger.log("Устройство подключено. EP: OUT=0x%02X IN=0x%02X" % (self.ep_out, self.ep_in))
            self.connected = True
            return True
        except Exception as e:
            logger.log("Ошибка подключения: %s" % str(e), "ERROR")
            self.connected = False
            return False

    def disconnect(self):
        # V8 (правка U6 ANALIZ, выстрелила живьем 00:38): перед
        # обнулением ссылки ОСВОБОЖДАЕМ USB-ресурсы. Раньше просто
        # ставили dev=None - устройство оставалось захваченным ядром,
        # и следующее connect() получало Access denied (Errno 13,
        # insufficient permissions): Windows не давала открыть
        # устройство, т.к. предыдущий handle не освобожден. На XP с
        # libusb это особенно больно - иногда помогает только
        # перезагрузка. Теперь dispose_resources явно отпускает.
        try:
            if self.dev is not None:
                usb.util.dispose_resources(self.dev)
        except Exception as e:
            logger.log("disconnect: dispose_resources: %s" % e, "DEBUG")
        self.connected = False
        self.dev = None
        self.ep_out = None
        self.ep_in = None
        logger.log("Устройство отключено")

    # === Низкий уровень ===

    def flush_buffer(self):
        """Очистка буфера от потока статуса (фон '0439', 'OK' xN и т.д.).
        Вызывается ПЕРЕД каждой командой. V13.6: 10 мс на попытку, до
        60 пакетов - когда поток молчит, тратим 10 мс вместо 400 мс;
        когда вещает - вычитываем накопленный хвост."""
        if not self.connected: return
        for _ in range(60):
            try:
                data = self.dev.read(self.ep_in, 64, timeout=10)
                if not data:
                    break
            except usb.core.USBError:
                break

    def send_cmd(self, cmd_str):
        """Отправляет ESC + cmd + CR.
        V4 (правка 1.1 ANALIZ): кодирование команды в latin-1 вынесено
        в try. Если в данных дорожки окажется не-ASCII символ (кириллица,
        длинное тире из Word, «умная» кавычка), encode бросает
        UnicodeEncodeError. Раньше он вылетал наружу и убивал рабочий
        поток: серия шла, СТОП не работал, окно висело. Теперь ловим
        здесь и возвращаем False - наверх уйдет SEND_FAIL, энкодер
        покажет ошибку штатно, программа продолжит работу."""
        if not self.connected: return False
        try:
            # Кодируем команду. Не-ASCII символ -> UnicodeEncodeError,
            # который раньше не перехватывался и ронял рабочий поток.
            data = b'\x1b' + cmd_str.encode('latin-1') + b'\r'
        except UnicodeEncodeError:
            # В команде недопустимый символ: кириллица или «умный» знак.
            # Показываем первые 40 символов - по ним видно, это Dm;N;DATA
            # (данные дорожки) или Pmc (плотность).
            logger.log(" -> НЕДОПУСТИМЫЙ СИМВОЛ в команде (не latin-1): %r"
                       % (cmd_str[:40],), "ERROR")
            return False
        try:
            self.dev.write(self.ep_out, data, timeout=config.TIMEOUT_WRITE_MS)
            # V10 (правка U7 ANALIZ): успешная запись сбрасывает
            # счётчик разовых Pipe error.
            self.pipe_errors = 0
            return True
        except Exception as e:
            logger.log(" -> ОШИБКА ОТПРАВКИ: %s" % str(e), "ERROR")
            # V10 (правка U7 ANALIZ): различаем разовый Pipe error
            # (EPIPE, Errno 32) и реальный обрыв. Pipe error - это сбой
            # одного пакета, следующая запись может пройти; старая
            # версия так и работала. Ставить connected=False на Pipe
            # error - «сдаваться» раньше времени. Реальный обрыв -
            # No such device (19) / Access denied (13).
            errno_val = getattr(e, "errno", None)
            err_str = str(e).lower()
            is_pipe_break = (
                errno_val == 32
                or "pipe" in err_str
                or "broken pipe" in err_str
            )
            if is_pipe_break:
                # V10 (правка U7 ANALIZ): счётчик ПОДРЯД. До лимита -
                # разовый сбой, соединение ЖИВОЕ. При достижении -
                # реальный обрыв, серия встанет.
                self.pipe_errors += 1
                if self.pipe_errors >= PIPE_ERROR_LIMIT:
                    logger.log(" -> USB pipe error x%d подряд - "
                               "считаем обрывом" % self.pipe_errors,
                               "ERROR")
                    self.connected = False
                    self.pipe_errors = 0
                else:
                    logger.log(" -> USB pipe error (разовый сбой %d/%d, "
                               "соединение живое)"
                               % (self.pipe_errors, PIPE_ERROR_LIMIT),
                               "ERROR")
            else:
                # Реальный обрыв - устройство ушло, серия встанет.
                self.connected = False
                self.pipe_errors = 0
            return False

    def _is_usb_timeout(self, err):
        """V6 (правка 1.4 ANALIZ): является ли ошибка USB штатным
        таймаутом (нет данных) или реальным сбоем устройства.
        Timeout -> True (тихо, «нет данных»), иначе False (сбой)."""
        # pyusb обычно кладет код libusb в backend_error_code:
        # -7 = LIBUSB_ERROR_TIMEOUT - это нормальный «нет данных»;
        # -4 = LIBUSB_ERROR_NO_DEVICE, -5 = LIBUSB_ERROR_NOT_FOUND,
        # -1 = LIBUSB_ERROR_IO - это сбои (обрыв кабеля, выключение).
        bec = getattr(err, "backend_error_code", None)
        if bec == -7:
            return True
        errno_val = getattr(err, "errno", None)
        # EAGAIN (11) / ETIMEDOUT (110) - тоже таймаут
        if errno_val in (11, 110):
            return True
        # Fallback по тексту (старые версии pyusb могут не иметь кодов)
        s = str(err).lower()
        if "timeout" in s or "timed out" in s:
            return True
        return False

    def read_clean(self, timeout=None):
        """Читает данные, игнорируя пустые пакеты (правило 10060:
        застрявший старый ответ результатом операции не считается).
        V6 (правка 1.4 ANALIZ): отличаем «нет данных» (timeout) от
        «USB разорван». Раньше ЛЮБАЯ USBError глушилась как пустая
        строка - обрыв кабеля или выключение принтера выглядели как
        «принтер молчит»: снаружи TIMEOUT / тихая ошибка записи,
        оператор ищет проблему в принтере, а она в кабеле. Теперь
        при явном disconnect пишем красным и помечаем connected=False -
        следующая команда вернет NO CONNECTION / SEND_FAIL, диагноз
        будет честным. Timeout по-прежнему тихий (возвращаем '')."""
        if not self.connected: return ""
        if timeout is None: timeout = config.TIMEOUT_READ_MS
        try:
            resp = self.dev.read(self.ep_in, 64, timeout=timeout)
            # V10 (правка U7 ANALIZ): успешное чтение сбрасывает
            # счётчик разовых Pipe error - если до этого были сбои,
            # канал ожил, начинаем счёт заново.
            self.pipe_errors = 0
            text = "".join([chr(x) for x in resp if x != 0]).strip()
            return text
        except usb.core.USBError as e:
            if not self._is_usb_timeout(e):
                # V10 (правка U7 ANALIZ, найдено живьём): разовый
                # Pipe error (EPIPE, Errno 32) - это сбой ОДНОГО пакета,
                # а не обрыв канала. Старая версия его молча
                # проглатывала, следующая запись проходила. Новая
                # ставила connected=False и СДАВАЛАСЬ. Теперь различаем:
                #   Pipe error / EPIPE (32) - НЕ обрыв, только лог;
                #   No such device (19) / Access denied (13) - обрыв,
                #   ставим connected=False.
                errno_val = getattr(e, "errno", None)
                err_str = str(e).lower()
                is_pipe_break = (
                    errno_val == 32
                    or "pipe" in err_str
                    or "broken pipe" in err_str
                )
                if is_pipe_break:
                    # V10 (правка U7 ANALIZ): счётчик ПОДРЯД идущих
                    # Pipe error. До PIPE_ERROR_LIMIT - разовый сбой,
                    # соединение ЖИВОЕ (старая версия так и работала).
                    # При достижении лимита - реальный обрыв.
                    self.pipe_errors += 1
                    if self.pipe_errors >= PIPE_ERROR_LIMIT:
                        logger.log(" -> USB pipe error x%d подряд - "
                                   "считаем обрывом: %s"
                                   % (self.pipe_errors, str(e)), "ERROR")
                        self.connected = False
                        self.pipe_errors = 0
                    else:
                        logger.log(" -> USB pipe error (разовый сбой "
                                   "%d/%d, соединение живое): %s"
                                   % (self.pipe_errors, PIPE_ERROR_LIMIT,
                                      str(e)), "ERROR")
                else:
                    # Реальный обрыв - устройство ушло.
                    logger.log(" -> USB disconnect: %s" % str(e), "ERROR")
                    self.connected = False
                    self.pipe_errors = 0
            return ""

    # === Чтение по правилу смены потока ===

    def peek_stream(self, timeout=0.3):
        """ОДИН токен текущего потока (фон ДО команды). V13.6: порог
        0.5 -> 0.3 сек: когда поток вещает, токен приходит мгновенно,
        порог нужен только в тишине."""
        start_t = time.time()
        while time.time() - start_t < timeout:
            r = self.read_clean(timeout=50)
            if r:
                return r
        return ""

    def _heartbeat(self, start_t, last_hb_t, text):
        """Пульс ожидания (V13.6): строка в журнал каждые HEARTBEAT_S,
        чтобы оператор видел живую работу во время механики принтера."""
        now = time.time()
        if now - last_hb_t >= HEARTBEAT_S:
            # Пульс - служебная строка: только в файл лога (п.11.5)
            logger.log("  ...%s: %d сек" % (text, int(now - start_t)), "DEBUG")
            last_hb_t = now
        return last_hb_t

    def wait_for_new(self, prev_token, timeout, error_tokens=None):
        """ГЛАВНОЕ ПРАВИЛО: настоящий ответ = момент СМЕНЫ потока.
        Совпадение с prev_token - эхо прошлого, не ответ.
        Защита от паузы вещания: тишина дольше STREAM_PAUSE_S ->
        любой токен считается возобновлением потока (пометка
        "(после тишины)" в журнале - V13.7).
        Аварии: 'FEEDER EMPTY' и 'T' - по полному совпадению; слово
        ERROR - по вхождению, поэтому ОБРЫВКИ статуса ('R2 A2 R2
        ERROR' без хвоста MAGN) ловятся и без доп. паузы.
        FEEDER ловим по ВХОЖДЕНИУ: при смене потока пакет может
        прийти СКЛЕЙКОЙ статусов ('FEEDER EMPTROR MAGN', урок 10:51) -
        возвращаем нормализованный 'FEEDER EMPTY'.
        ПУЛЬС ОЖИДАНИЯ (V13.6): каждые 3 сек строка в журнал.
        Возвращает (ok, token, elapsed)."""
        if error_tokens is None:
            error_tokens = ("FEEDER EMPTY", "T")
        start_t = time.time()
        last_rx_t = start_t
        last_hb_t = start_t
        silence = False
        while time.time() - start_t < timeout:
            r = self.read_clean(timeout=100)
            last_hb_t = self._heartbeat(start_t, last_hb_t, "ожидание смены потока")
            if r:
                gap = time.time() - last_rx_t
                last_rx_t = time.time()
                if gap > config.STREAM_PAUSE_S:
                    silence = True
                if r != prev_token or silence:
                    mark = " (после тишины)" if silence and r == prev_token else ""
                    # Смена потока - служебная строка: только в файл (п.11.5)
                    logger.log(" <- Смена потока: %r (за %.2f сек)%s" % (r, time.time() - start_t, mark), "DEBUG")
                    if "FEEDER" in r:
                        return False, "FEEDER EMPTY", time.time() - start_t
                    if r in error_tokens or "ERROR" in r:
                        return False, r, time.time() - start_t
                    return True, r, time.time() - start_t
            else:
                if time.time() - last_rx_t > config.STREAM_PAUSE_S:
                    silence = True
        return False, "TIMEOUT", time.time() - start_t

    # === Высокоуровневые команды ===

    def cmd_rfv(self):
        if not self.connected:
            return False, "NO CONNECTION", 0.0
        self.flush_buffer()
        prev = self.peek_stream()
        return ("0439" in prev), prev, 0.0

    def cmd_capture(self):
        """ЗАХВАТ = Si. FEEDER EMPTY -> пустой лоток (авария типа 1).
        После 'успеха' - контрольная дочитка потока 0.3 сек: если в нем
        есть FEEDER, настоящий статус принтера - FEEDER EMPTY (склейка
        на границе смены потока, урок прогона 10:51)."""
        self.flush_buffer()
        prev = self.peek_stream()
        if not self.send_cmd("Si"):
            return False, "SEND_FAIL", 0.0
        ok, resp, elapsed = self.wait_for_new(prev, config.TIMEOUT_SI_S)
        if ok:
            extra = self.peek_stream(timeout=0.3)
            if extra and "FEEDER" in extra:
                logger.log("Контроль захвата: поток вещает %r - карты НЕТ" % extra, "ERROR")
                return False, "FEEDER EMPTY", elapsed
            # V7 (правка 1.3 ANALIZ): в контрольном окне после успеха
            # ловим не только FEEDER, но и ERROR (диагностика). Решение
            # об успехе НЕ меняем: по мастеру захват мог физически
            # состояться, а ERROR в хвосте - эхо прошлой аварии или
            # обрывок ('ORROR CDE' 10:26, захват прошел, запись тоже).
            # Просто пишем в лог, чтобы мастер видел хвост.
            if extra and "ERROR" in extra:
                logger.log("Контроль захвата: в хвосте потока %r (ERROR) - "
                           "захват считаем успешным, проверьте визуально"
                           % extra, "ERROR")
        return ok, resp, elapsed

    def cmd_write(self, track_data_list, hico=True):
        """Pmc;h -> Dm;N;DATA -> Smw. Smw только после Si (без него
        принтер сразу лезет писать и дает ERROR MAGN).
        Стенка тишины QUIET_SMW_S = 7 сек (V13.9). При ошибке Rst НЕ
        отправляется (V14, новая логика оператора): лампы гаснет
        кнопка панели, принтер сам перекодирует карту.
        КОНТРОЛЬ БЫСТРОГО УСПЕХА (V13.8, урок 12:37): успех быстрее
        FAST_SUCCESS_S - это возобновление потока после Rst/тишины,
        а не ответ на Smw (механическая запись занимает от ~2.9 сек).
        Делаем контрольное чтение первой дорожки: записанные данные
        там есть - успех настоящий (случай 10:51, данные легли с
        первой попытки, ошибка объявилась позже); нет - возвращаем
        ошибку, энкодер покажет диалог типа 2 и перезапишет тем же
        номером (счетчик не растет до успеха)."""
        self.flush_buffer()
        # V5 (правка 1.2 ANALIZ): проверяем отправку КАЖДОЙ команды.
        # Раньше результат send_cmd("Pmc;...") и send_cmd("Dm;...")
        # игнорировался: при сбое USB или недопустимом символе в данных
        # (кириллица, «умный» знак) эти команды не уходили, но Smw
        # отправлялся все равно - принтер получал старт записи без
        # данных и выдавал ERROR MAGN / тихую ошибку. В логе это
        # выглядело как «ошибка записи», хотя настоящая причина -
        # неотправленная команда. Теперь при любом отказе возвращаем
        # SEND_FAIL сразу, с указанием, какая именно команда не ушла,
        # и НЕ отправляем Smw.
        pmc_cmd = "Pmc;h" if hico else "Pmc;l"
        if not self.send_cmd(pmc_cmd):
            logger.log("Ошибка записи: команда %s не отправлена" % pmc_cmd,
                       "ERROR")
            return False, "SEND_FAIL", 0.0
        for track_num, data in track_data_list:
            dm_cmd = "Dm;%d;%s" % (track_num, data)
            if not self.send_cmd(dm_cmd):
                logger.log("Ошибка записи: команда Dm;%d не отправлена"
                           % track_num, "ERROR")
                return False, "SEND_FAIL", 0.0
        self.flush_buffer()
        prev = self.peek_stream()
        if not self.send_cmd("Smw"):
            return False, "SEND_FAIL", 0.0
        # V13.9: короткая стенка тишины. Любой ответ (успех, ERROR,
        # FEEDER, T) ловится как раньше - по смене потока. TIMEOUT
        # здесь = тихая ошибка записи, ждем только QUIET_SMW_S.
        ok, resp, elapsed = self.wait_for_new(prev, QUIET_SMW_S)
        if not ok and resp == "TIMEOUT":
            logger.log("Тихая запись: поток молчит %.1f сек - фиксируем ошибку"
                       % elapsed)
            # Rst НЕ отправляем (V14, новая логика оператора): ошибку
            # снимет кнопка панели, принтер сам перекодирует карту
            # Возвращаем ровно "TIMEOUT": энкодер по нему показывает диалог
            # типа 2 СРАЗУ. Раньше возвращали "QUIET TIMEOUT" - энкодер
            # не узнавал в нем ошибку записи, шёл авто-повтор в залипший
            # принтер (10060 x6, 10 красных строк и ~13 сек лишнего
            # ожидания, урок прогона 14:04).
            return False, "TIMEOUT", elapsed
        if ok and elapsed < FAST_SUCCESS_S and track_data_list:
            track_num, data = track_data_list[0]
            logger.log("Контроль быстрого успеха (%.2f сек): чтение дорожки %d" % (elapsed, track_num))
            rok, rdata, _ = self.cmd_read(track_num)
            if rok and data in rdata:
                logger.log("Быстрый успех подтвержден чтением: %r" % rdata)
            else:
                logger.log("Быстрый успех НЕ подтвержден (прочитано %r) - считаем записью ошибкой" % rdata, "ERROR")
                # Rst НЕ отправляем (V14, новая логика оператора)
                return False, "ERROR READ %r" % rdata, elapsed
        # Ошибку записи (ERROR MAGN / T / TIMEOUT) программно НЕ сбрасываем
        # (V14, новая логика оператора): лампы гаснет кнопка панели,
        # принтер сам перекодирует карту. Энкодер покажет ТИП 2
        # с обязательными ручными действиями оператора.
        return ok, resp, elapsed

    def cmd_read(self, track_num):
        """Чтение дорожки N: Smr;N.
        ПРАВИЛО (V13.5): фильтра по '=' НЕТ - '=' это часть данных,
        его ставит сам принтер как ограничитель дорожки. Настоящий
        ответ = ЛЮБОЙ токен, ОТЛИЧНЫЙ от фона (правило смены потока).
        Слово ERROR в токене - авария, прочее - данные. Сверка с
        записью - по вхождению (card_encoder).
        ПУЛЬС ОЖИДАНИЯ (V13.6): каждые 3 сек строка в журнал.
        Возвращает (ok, токен, elapsed)."""
        if not self.connected:
            return False, "NO CONNECTION", 0.0
        self.flush_buffer()
        prev = self.peek_stream()
        logger.log("Smr;%d: фон потока перед командой: %r" % (track_num, prev), "DEBUG")
        if not self.send_cmd("Smr;%d" % track_num):
            return False, "SEND_FAIL", 0.0
        start_t = time.time()
        last_hb_t = start_t
        last_token = ""
        while time.time() - start_t < config.TIMEOUT_SMR_S:
            r = self.read_clean(timeout=100)
            last_hb_t = self._heartbeat(start_t, last_hb_t,
                                        "ожидание данных дорожки %d" % track_num)
            if r and r != prev:
                last_token = r
                if "ERROR" in r:
                    logger.log(" <- Смена потока: %r (за %.2f сек) - авария"
                               % (r, time.time() - start_t), "ERROR")
                    return False, r, time.time() - start_t
                # Данные чтения - служебная строка: в GUI итог дает
                # "Сверка дорожки N пройдена" (энкодер)
                logger.log(" <- Данные Smr;%d: %r (за %.2f сек)"
                           % (track_num, r, time.time() - start_t), "DEBUG")
                return True, r, time.time() - start_t
            time.sleep(0.05)
        logger.log("Smr;%d: TIMEOUT. Последний токен потока: %r (фон был %r)"
                   % (track_num, last_token, prev), "ERROR")
        return False, "TIMEOUT", time.time() - start_t

    def cmd_eject(self):
        self.flush_buffer()
        prev = self.peek_stream()
        if not self.send_cmd("Se"):
            return False, "SEND_FAIL", 0.0
        return self.wait_for_new(prev, config.TIMEOUT_EJECT_S)

    def cmd_reject(self):
        self.flush_buffer()
        prev = self.peek_stream()
        if not self.send_cmd("Sr"):
            return False, "SEND_FAIL", 0.0
        return self.wait_for_new(prev, config.TIMEOUT_EJECT_S)

    def cmd_clear_error(self):
        """Rst: снимает блокировку команд при ошибке. НЕ чистит статус
        потока - после сброса поток продолжает вещать прежний статус
        (или молчит - урок 12:37: на 32-й секунде после Rst фон был
        пуст, потому и нужен контроль быстрого успеха).
        V14: РАБОЧИМ КОДОМ НЕ ВЫЗЫВАЕТСЯ. Ошибки снимает кнопка на
        панели принтера, повтор - через диалог оператора (card_encoder).
        Стенд 17:12 показал: Smr проходит и дает данные даже при фоне
        'ERROR MAGN' - Rst не нужен. Метод оставлен как резерв."""
        self.flush_buffer()
        # Честный лог: send_cmd может не пройти (10060/Errno 5), тогда
        # заявлять "ошибка снята" нельзя - статус неизвестен (урок 21.11).
        sent = self.send_cmd("Rst")
        time.sleep(1.5)
        self.flush_buffer()
        if sent:
            logger.log("Ошибка принтера снята (Rst).")
        else:
            logger.log("Rst НЕ отправлен (ошибка USB) - ошибку снять не удалось.", "ERROR")

# === EOF: usb_driver.py | V10 ===