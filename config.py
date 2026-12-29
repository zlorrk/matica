# -*- coding: utf-8 -*-
import os

# === USB ===
VID = 0x0F49
PID = 0x0100
EP_OUT = 0x02
EP_IN  = 0x81

# === Тайминги (в секундах/миллисекундах) ===
TIMEOUT_WRITE_MS  = 2000    # Ожидание записи в USB
TIMEOUT_READ_MS   = 200     # Ожидание чтения из USB (для flush)
# Пауза вещания принтера: если тишина дольше этого времени, токен после
# паузы считается возобновлением потока (настоящим ответом)
STREAM_PAUSE_S    = 0.5
# Si (захват): FEEDER EMPTY приходит через ~9 сек, слушаем до 10 сек (T2)
TIMEOUT_SI_S      = 10.0
# Smw (запись): механика ~6 сек, смену потока ждать с допуском до 15 сек
TIMEOUT_SMW_S     = 15.0
# Smr;N (чтение): механика ~4.8 сек
TIMEOUT_SMR_S     = 10.0
# Se/Sr (выброс): механика ~1.7 сек, допуск 5 сек
TIMEOUT_EJECT_S   = 5.0

# === Пути ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, "chica_gui.log")
STATE_FILE = os.path.join(BASE_DIR, "chica_state.json")

# === EOF: config.py | V1 ===