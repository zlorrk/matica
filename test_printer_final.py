# -*- coding: utf-8 -*-
# ============================================================
# test_printer_final.py - НАСТОЯЩИЙ тестовый скрипт (замена).
# Прежний файл с этим именем оказался копией СТАРОГО драйвера без
# тестов: при запуске он молча импортировал модули и выходил - потому
# и выглядел как "не загружается". Тестов в нем не было вообще.
# Этот скрипт проверяет: связь (поток), захват Si, чтение Smr;2
# (главный тест - новый разбор обрывков данных), выброс Se.
# ВАЖНО: gui_app.py во время теста НЕ открывать (USB-порт один).
# Запуск: python test_printer_final.py
# ============================================================
import sys
from logger import logger
from usb_driver import ChicaDriver


def main():
    print("=== ТЕСТ ПРИНТЕРА ===")
    d = ChicaDriver()
    if not d.connect():
        print("Подключение не удалось - подробности выше в журнале.")
        return 1

    # 1. Связь: поток должен нести версию прошивки 0439
    ok, prev, _ = d.cmd_rfv()
    print("1. Связь: поток=%r, версия 0439: %s" % (prev, ok))

    # 2. Захват карты
    input("Положите ОДНУ КАРТУ в лоток и нажмите Enter... ")
    print("2. Захват (Si)...")
    ok, resp, el = d.cmd_capture()
    print("   Захват: %s, токен %r, %.2f сек" % ("OK" if ok else "СБОЙ", resp, el))
    if not ok:
        print("   Захват не удался - снимаю ошибку (Rst), тест прерван.")
        d.cmd_clear_error()
        d.disconnect()
        return 1

    # 3. Чтение дорожки 2 - ГЛАВНЫЙ тест
    print("3. Чтение дорожки 2 (Smr;2)...")
    read_ok, read_val, el = d.cmd_read(2)
    if read_ok:
        print("   ПРОЧИТАНО: '%s' (за %.2f сек)" % (read_val, el))
    else:
        print("   ЧТЕНИЕ НЕ УДАЛОСЬ: %s (подробности в журнале выше)" % read_val)

    # 4. Выброс
    print("4. Выброс (Se)...")
    ok, resp, el = d.cmd_eject()
    print("   Выброс: %s" % ("OK" if ok else repr(resp)))

    d.disconnect()
    print("=== ВЕРДИКТ: %s ==="
          % ("чтение работает" if read_ok else "чтение НЕ прошло - пришлите журнал"))
    input("Нажмите Enter для выхода...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
