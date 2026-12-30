# -*- coding: utf-8 -*-
import libusb_package

print("--- Все устройства, видимые libusb ---")
found = False
for d in libusb_package.find(find_all=True):
    found = True
    print("VID=%04x PID=%04x  bus=%d addr=%d" % (
        d.idVendor, d.idProduct, d.bus, d.address))

print("--- Устройства Evolis (VID 0F43) ---")
for d in libusb_package.find(find_all=True, idVendor=0x0F43):
    print("Evolis: PID=%04x" % d.idProduct)

if not found:
    print("libusb не видит НИ ОДНОГО устройства")
