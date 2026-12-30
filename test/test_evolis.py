# -*- coding: utf-8 -*-
import usb.util
import usb.core
import libusb_package
import time

VID, PID = 0x0F49, 0x0100

print("1. Поиск устройства...")
dev = libusb_package.find(idVendor=VID, idProduct=PID)
if dev is None:
    raise SystemExit("Evolis Pebble не найден (VID=0F49, PID=0100)")
print("   найден: bus=%d addr=%d" % (dev.bus, dev.address))

print("2. Открытие устройства...")
dev.set_configuration()          # может зависнуть здесь — см. Ctrl+C
print("   открыто, конфигурация установлена")

cfg = dev.get_active_configuration()
print("3. Интерфейсов в конфигурации:", cfg.bNumInterfaces)

ep_out = ep_in = None
for i in range(cfg.bNumInterfaces):
    intf = cfg[(i, 0)]
    print("   интерфейс %d: class=%d, endpoints:" % (i, intf.bInterfaceClass),
          [hex(e.bEndpointAddress) for e in intf])
    if ep_out is None:
        ep_out = usb.util.find_descriptor(
            intf, custom_match=lambda e:
                usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
        ep_in = usb.util.find_descriptor(
            intf, custom_match=lambda e:
                usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)

if ep_out is None or ep_in is None:
    raise SystemExit("Не найдены endpoint'ы")

def send(cmd_name):
    print("4. Отправка %s..." % cmd_name)
    dev.write(ep_out.bEndpointAddress,
              b'\x1b' + cmd_name.encode('ascii') + b'\r', timeout=2000)
    print("   отправлено, читаю ответ...")
    chunks = []
    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            data = dev.read(ep_in.bEndpointAddress,
                            ep_in.wMaxPacketSize, timeout=300)
            chunks.append(bytes(data))
            deadline = time.time() + 0.3
        except usb.core.USBError:
            break
    print("   ответ:", repr(b''.join(chunks).decode('ascii', errors='replace').strip()))

for c in ('Rtp', 'Rsn', 'Rmbs'):
    send(c)

print("Готово.")
