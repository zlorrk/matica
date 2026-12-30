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

log("=== Тест остановки фидера через Mf;! (лоток ПУСТОЙ) ===")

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

mf_sent = False
mf_time = None
last_tok = None
while True:
    elapsed = time.time() - t0
    if not mf_sent and elapsed >= 0.75:
        dev.write(ep_out, b'\x1bMf;!\r', 1500)
        log(">>> [%.2f] Отправлен Mf;!" % elapsed)
        mf_sent = True
        mf_time = time.time()
    tok = read_token(50)
    if tok and tok != last_tok:
        log("   [%.2f] токен: %r" % (time.time() - t0, tok))
        last_tok = tok
    if mf_sent:
        if tok and tok != bg and tok != last_tok:
            pass
        if "FEEDER" in (tok or ""):
            log("   Принтер доработал цикл и выдал FEEDER EMPTY после Mf;! - не остановил")
            break
        if time.time() - mf_time > 12:
            log("   12 сек после Mf;! - FEEDER EMPTY не пришёл, мотор остановлен (судя по тишине)")
            break

counts = {}
t1 = time.time()
while time.time() - t1 < 5:
    tok = read_token(100)
    if tok:
        counts[tok] = counts.get(tok, 0) + 1
log("Поток после теста за 5 с: %s" % counts)
log("=== Конец теста ===")
logf.close()
