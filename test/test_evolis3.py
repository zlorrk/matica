# -*- coding: utf-8 -*-
import time
import sys
import libusb_package
import usb.util
import usb.core

VID, PID = 0x0F49, 0x0100
LOG = r"D:\!PythonProjects\matica\test\evolis_test.txt"

logf = open(LOG, "a", encoding="utf-8")

def log(msg):
    stamp = time.strftime("%H:%M:%S")
    line = "[%s] %s" % (stamp, msg)
    print(line)          # на экран
    logf.write(line + "\n")
    logf.flush()         # в файл пишем сразу, чтобы не потерять при зависании

log("=== Старт теста ===")

dev = libusb_package.find(idVendor=VID, idProduct=PID)
if dev is None:
    log("Evolis Pebble не найден")
    sys.exit(1)
log("найден: bus=%d addr=%d" % (dev.bus, dev.address))
dev.set_configuration()
cfg = dev.get_active_configuration()
intf = cfg[(0, 0)]
ep_out = usb.util.find_descriptor(intf, custom_match=lambda e:
    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
ep_in = usb.util.find_descriptor(intf, custom_match=lambda e:
    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
log("ep_out=0x%02X  ep_in=0x%02X" % (ep_out.bEndpointAddress, ep_in.bEndpointAddress))

def read_clean(timeout=100):
    try:
        resp = dev.read(ep_in, 64, timeout=timeout)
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

log("Слушаю фон потока 5 сек...")
prev = ""
start = time.time()
while time.time() - start < 5:
    r = read_clean(50)
    if r:
        log("[%.2f] фон: %r" % (time.time() - start, r))
        prev = r
if not prev:
    log("фон пуст - принтер сейчас не вещает")

log("Отправка Si (захват; без карты должен прийти FEEDER EMPTY)")
dev.write(ep_out, b'\x1bSi\r', 1500)
log("отправлено, жду смену потока до 15 сек...")
start = time.time()
while time.time() - start < 15:
    r = read_clean(100)
    if r:
        log("[%.2f] токен: %r" % (time.time() - start, r))
        if r != prev:
            log("=== СМЕНА ПОТОКА - ОТВЕТ: %r ===" % r)
            break
log("=== Конец теста ===")
logf.close()
