# -*- coding: utf-8 -*-
import time
import sys
import libusb_package
import usb.util

VID, PID = 0x0F49, 0x0100
LOG = r"D:\!PythonProjects\matica\test\evolis_test.txt"

logf = open(LOG, "w", encoding="utf-8")

def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    print(line)
    logf.write(line + "\n")
    logf.flush()

log("=== Тест остановки мотора через Rst (лоток ПУСТОЙ) ===")

dev = libusb_package.find(idVendor=VID, idProduct=PID)
if dev is None:
    log("Evolis Pebble не найден")
    sys.exit(1)
dev.set_configuration()
cfg = dev.get_active_configuration()
intf = cfg[(0, 0)]
ep_out = usb.util.find_descriptor(intf, custom_match=lambda e:
    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
ep_in = usb.util.find_descriptor(intf, custom_match=lambda e:
    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)

def read_token(timeout_ms):
    try:
        resp = dev.read(ep_in, 64, timeout=timeout_ms)
        return "".join(chr(x) for x in resp if x != 0).strip()
    except usb.core.USBError:
        return ""

def flush_buffer():
    for _ in range(60):
        try:
            data = dev.read(ep_in, 64, timeout=10)
            if not data:
                break
        except usb.core.USBError:
            break

flush_buffer()
bg = read_token(200)
log("Фон: %r" % bg)

log(">>> Отправляю Si (СТАРТ вращения)...")
t0 = time.time()
dev.write(ep_out, b'\x1bSi\r', 1500)

# Слушаем поток и ловим момент 0,75 с
rst_sent = False
while time.time() - t0 < 20:
    tok = read_token(50)
    elapsed = time.time() - t0
    if not rst_sent and elapsed >= 0.75:
        dev.write(ep_out, b'\x1bRst\r', 1500)
        log(">>> [%.2f] Отправлен Rst!" % elapsed)
        rst_sent = True
        continue
    if tok and tok != bg:
        log("   [%.2f] токен: %r" % (elapsed, tok))
        if rst_sent and "FEEDER" in tok:
            log("   Принтер выдал FEEDER EMPTY уже ПОСЛЕ Rst")
            break
    # после Rst слушаем ещё 5 сек — вернулся ли фон
    if rst_sent and elapsed > 6.0:
        log(">>> [%.2f] Рст отправлен 5+ сек назад, слушаю дальше" % elapsed)
        break

# Финальная фаза: что делает поток после Rst
log("Финальное прослушивание 10 сек...")
t1 = time.time()
counts = {}
while time.time() - t1 < 10:
    tok = read_token(100)
    if tok:
        counts[tok] = counts.get(tok, 0) + 1
log("Поток после Rst: %s" % counts)
log("=== Конец теста ===")
logf.close()
