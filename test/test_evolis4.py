# -*- coding: utf-8 -*-
import time
import sys
import libusb_package
import usb.util

VID, PID = 0x0F49, 0x0100
LOG = r"D:\!PythonProjects\matica\test\evolis_test.txt"

logf = open(LOG, "a", encoding="utf-8")

def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    print(line)
    logf.write(line + "\n")
    logf.flush()

log("=== Старт теста 4 (сжатый лог) ===")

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

def read_token(timeout=100):
    try:
        resp = dev.read(ep_in, 64, timeout=timeout)
        return "".join(chr(x) for x in resp if x != 0).strip()
    except usb.core.USBError:
        return None

def listen(seconds):
    """Слушает поток seconds секунд; возвращает (последний_токен, словарь_токенов)."""
    counts = {}
    last = None
    start = time.time()
    while time.time() - start < seconds:
        r = read_token(100)
        if r is None:
            continue
        counts[r] = counts.get(r, 0) + 1
        last = r
    return last, counts

def wait_change(prev, seconds):
    """Ждёт токен, отличный от prev; возвращает его или None."""
    start = time.time()
    while time.time() - start < seconds:
        r = read_token(100)
        if r is not None and r != prev:
            return r
    return None

last, counts = listen(3)
log("Фон за 3 с: %s" % counts)

log("Отправка Si...")
dev.write(ep_out, b'\x1bSi\r', 1500)
log("жду смену потока до 20 с...")
for attempt in range(3):
    tok = wait_change(last if last else "OK", 20)
    if tok is None:
        log("смены не было (попытка %d)" % (attempt + 1))
        continue
    log("=== ОТВЕТ: %r ===" % tok)
    # слушаем продолжение — что будет дальше
    last2, counts2 = listen(2)
    log("После ответа за 2 с: %s" % counts2)
    break
log("=== Конец теста ===")
logf.close()
