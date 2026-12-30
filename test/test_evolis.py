# -*- coding: utf-8 -*-
# Тест прямого общения с Evolis Pebble (Chica) по документации A5013
import usb.core
import usb.util
import sys
import time

VID, PID = 0x0F43, 0x0100

dev = usb.core.find(idVendor=VID, idProduct=PID)
if dev is None:
    sys.exit("Evolis Pebble не найден (VID=0F43, PID=0100)")

try:
    dev.detach_kernel_driver(0)   # если что-то держит интерфейс — отпускаем
except Exception:
    pass

dev.set_configuration()

cfg = dev.get_active_configuration()
intf = cfg[(0, 0)]

ep_out = usb.util.find_descriptor(
    intf,
    custom_match=lambda e:
        usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
ep_in = usb.util.find_descriptor(
    intf,
    custom_match=lambda e:
        usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)

def send(cmd_name, quiet_s=0.3):
    """ESC + команда + CR, затем читаем ответ в цикле до тишины."""
    dev.write(ep_out.bEndpointAddress,
              b'\x1b' + cmd_name.encode('ascii') + b'\r', timeout=1000)
    time.sleep(quiet_s)
    chunks = []
    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            data = dev.read(ep_in.bEndpointAddress,
                            ep_in.wMaxPacketSize, timeout=300)
            chunks.append(bytes(data))
            deadline = time.time() + 0.3   # после первой порции ждём ещё немного
        except usb.core.USBError:
            break                          # таймаут — данных больше нет
    return b''.join(chunks).decode('ascii', errors='replace').strip()

for c in ('Rtp', 'Rsn', 'Rmbs'):
    print(c, '->', repr(send(c)))
