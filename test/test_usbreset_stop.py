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

log("=== Тест остановки мотора через USB-сброс (лоток ПУСТОЙ) ===")

dev = libusb_package.find(idVendor=VID, idProduct=PID)
if dev is None:
    log("Evolis Pebble не найден")
    sys.exit(1)
dev.set_configuration()
cfg = dev.get_active_configuration()
intf = cfg[(0, 0)]
ep_out = usb.util.find_descriptor(intf, custom_match=lambda e:
    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)

def open_device():
    d = libusb_package.find(idVendor=VID, idProduct=PID)
    if d is None:
        return None, None, None
    d.set_configuration()
    cfg = d.get_active_configuration()
    intf = cfg[(0, 0)]
    ep_in = usb.util.find_descriptor(intf, custom_match=lambda e:
        usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
    return d, ep_in, intf

log(">>> Отправляю Si (СТАРТ вращения)...")
t0 = time.time()
dev.write(ep_out, b'\x1bSi\r', 1500)

# Ждём 0,75 с (просто спим — слушать всё равно нечего, фон мы уже знаем)
time.sleep(0.75 - (time.time() - t0))
log(">>> [%.2f] Отправляю dev.reset()..." % (time.time() - t0))
try:
    dev.reset()
    log(">>> [%.2f] USB-сброс прошёл без ошибки" % (time.time() - t0))
except Exception as e:
    log(">>> [%.2f] ОШИБКА USB-сброса: %s" % (time.time() - t0, e))

# Даём шине переинициализироваться и заново открываем устройство
time.sleep(1.5)
dev2, ep_in2, intf2 = open_device()
if dev2 is None:
    log("!!! Устройство не нашлось после сброса — ждём до 15 сек...")
    for i in range(15):
        time.sleep(1)
        dev2, ep_in2, intf2 = open_device()
        if dev2 is not None:
            break
if dev2 is None:
    log("!!! Переподключение не удалось. Проверьте диспетчер устройств.")
    log("=== Конец теста ===")
    logf.close()
    sys.exit(1)

log("Переподключились, слушаю мотор 15 сек (крутит/не крутит - по звуку)...")
t1 = time.time()
counts = {}
while time.time() - t1 < 15:
    try:
        data = dev2.read(ep_in2, 64, timeout=100)
        tok = "".join(chr(x) for x in data if x != 0).strip()
        if tok:
            counts[tok] = counts.get(tok, 0) + 1
    except usb.core.USBError:
        pass
log("Поток за 15 сек после сброса: %s" % counts)
log("=== Конец теста ===")
logf.close()
