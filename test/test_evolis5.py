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

log("=== Старт теста 5 (сырые байты) ===")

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

def read_raw(timeout=100):
    try:
        data = dev.read(ep_in, ep_in.wMaxPacketSize, timeout=timeout)
        return bytes(data)
    except usb.core.USBError:
        return None

def listen(seconds, note):
    counts = {}
    samples = {}
    start = time.time()
    while time.time() - start < seconds:
        d = read_raw(100)
        if d is None:
            continue
        counts[d] = counts.get(d, 0) + 1
        samples.setdefault(d, len(samples))
    log("%s: %d уникальных видов пакетов" % (note, len(counts)))
    for d, n in sorted(counts.items(), key=lambda kv: -kv[1])[:6]:
        log("   %5d x %r" % (n, d))
    return counts

bg = listen(3, "Фон")
main = b'\x1bOK' if b'\x1bOK' in bg else max(bg, key=bg.get)
log("Основной фоновый пакет: %r" % main)

log("Отправка Si...")
dev.write(ep_out, b'\x1bSi\r', 1500)
log("жду смену потока до 20 с...")
start = time.time()
answer = None
while time.time() - start < 20:
    d = read_raw(100)
    if d is not None and d != main:
        answer = d
        break
if answer is None:
    log("смены не было")
else:
    log("=== ПЕРВЫЙ ОТЛИЧНЫЙ ПАКЕТ: %r ===" % answer)
    # слушаем дальше, пока поток снова не вернётся к фону
    listen(3, "После ответа")
log("=== Конец теста ===")
logf.close()
