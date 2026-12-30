# -*- coding: utf-8 -*-
import usb.util
import usb.core
import libusb_package
import threading  # (импорт наверх не обязателен, но держим порядок)

VID, PID = 0x0F49, 0x0100

print("1. Поиск устройства...")
dev = libusb_package.find(idVendor=VID, idProduct=PID)
if dev is None:
    raise SystemExit("Evolis Pebble не найден")
print("   найден: bus=%d addr=%d" % (dev.bus, dev.address))

print("2. Открытие...")
dev.set_configuration()
cfg = dev.get_active_configuration()
intf = cfg[(0, 0)]

ep_out = usb.util.find_descriptor(
    intf, custom_match=lambda e:
        usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
ep_in = usb.util.find_descriptor(
    intf, custom_match=lambda e:
        usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
print("   ep_out=%s  ep_in=%s" % (ep_out.bEndpointAddress, ep_in.bEndpointAddress))

def call_with_watchdog(func, args, tmo, label):
    """Запускает func в отдельном потоке; зависание не блокирует скрипт."""
    box = {}
    def worker():
        try:
            box['val'] = func(*args)
        except Exception as e:
            box['err'] = e
    th = threading.Thread(target=worker, daemon=True)
    print("   [%s] старт..." % label)
    th.start()
    th.join(tmo)
    if th.is_alive():
        print("   [%s] ЗАВИС (>%.0f с) — продолжаем без него" % (label, tmo))
        return None
    if 'err' in box:
        print("   [%s] ошибка: %s" % (label, box['err']))
        return None
    return box['val']

def send(cmd):
    payload = b'\x1b' + cmd.encode('ascii') + b'\r'
    n = call_with_watchdog(dev.write, (ep_out.bEndpointAddress, payload, 1500), 4,
                           "write " + cmd)
    if n is None:
        return
    print("   записано %d байт, читаю ответ..." % n)
    chunks = []
    for i in range(6):
        data = call_with_watchdog(dev.read, (ep_in.bEndpointAddress, ep_in.wMaxPacketSize, 500), 2,
                                  "read %s #%d" % (cmd, i))
        if not data:
            break
        chunks.append(data)
    print("   ответ %s: %r" % (cmd, b''.join(chunks)))

for c in ('Rtp', 'Rsn', 'Rmbs'):
    send(c)

print("Готово.")
