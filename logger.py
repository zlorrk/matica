# -*- coding: utf-8 -*-
# logger.py - логгер проекта.
# Формат файла: .txt (его читает ИИ напрямую, .log не проходит).
# Один лог на заказчика: лог_<имя проекта>.txt рядом с файлом проекта.
# Привязка к проекту - attach(), файл создается СРАЗУ при привязке.
#
# V2 (заход СТОП/журнал/ротация, п.11.5-11.6):
#  - РОТАЦИЯ ЛОГА: файл вырос сверх ROTATE_BYTES - переименовывается
#    в <имя>_N.txt, текущий лог начинается заново; старых частей не
#    больше ROTATE_KEEP. Пока ROTATION_ENABLED = False: на отладке
#    лог полный и главный свидетель (п.11.6). Включить после отладки.
#  - Уровень DEBUG: служебные строки (смена потока, пульсы, фон) -
#    в файл попадают всегда, GUI их фильтрует (gui_app._append_log).
import datetime
import os

# Ротация лога (п.11.6): ~1.2 КБ на карту, ~25 карт = ~30 КБ
ROTATION_ENABLED = False   # ВКЛЮЧИТЬ после отладки СТОП
ROTATE_BYTES = 30 * 1024
ROTATE_KEEP = 20           # старых частей храним не больше


class Logger(object):
    def __init__(self):
        self.filename = None       # операторский лог (INFO/WARN/ERROR)
        self.debug_filename = None # отладочный лог (всё подряд)
        self.debug_enabled = False # V4: флаг «подробный лог» (по умолч. выкл)
        self.callbacks = []        # подписчики GUI

    def add_callback(self, func):
        """GUI подписывается на сообщения лога"""
        self.callbacks.append(func)

    def set_file(self, path):
        """Привязать лог к проекту (без создания файла)"""
        self.filename = path

    def set_debug_enabled(self, flag):
        """V4 (день 9): включение/выключение подробного лога.
        Когда включён — DEBUG-строки (пульсы, смены потока, фон USB)
        пишутся в отдельный файл <лог>_отладка.txt рядом с операторским."""
        self.debug_enabled = bool(flag)

    def attach(self, path, title):
        """ПРИВЯЗКА ЛОГА К ПРОЕКТУ с гарантией: файл создается сразу,
        с заголовком сессии. Вызывается при старте, новом проекте и
        пересохранении под другим именем."""
        self.filename = path
        # V4 (день 9): путь к отладочному логу рядом с операторским
        base, ext = os.path.splitext(path)
        self.debug_filename = base + "_отладка" + ext
        try:
            existed = os.path.exists(path)
            with open(path, "a", encoding="utf-8") as f:
                if not existed:
                    f.write("=== ЛОГ ПРОЕКТА ===\n")
                ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                f.write("[%s] [INFO] === Сессия: %s ===\n" % (ts, title))
        except Exception:
            pass

    def clear_file(self, path=None):
        """V4 (день 9): чистит и операторский, и отладочный лог.
        Если path=None — используется self.filename. Отладочный лог
        чистится, только если self.debug_filename установлен."""
        target = path if path else self.filename
        if not target:
            return False
        try:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(target, "w", encoding="utf-8") as f:
                f.write("[%s] [INFO] Лог очищен оператором.\n" % ts)
            if self.debug_filename and os.path.exists(self.debug_filename):
                with open(self.debug_filename, "w", encoding="utf-8") as f:
                    f.write("[%s] [INFO] Отладочный лог очищен оператором.\n" % ts)
            return True
        except Exception:
            return False

    def _rotate_if_needed(self):
        """Ротация операторского лога (V4: только self.filename).
        Механизм тот же: файл > ROTATE_BYTES — переименовать, старые части
        удалить. Для отладочного лога пока не делаем (включается редко)."""
        if not ROTATION_ENABLED or not self.filename:
            return
        try:
            if not os.path.exists(self.filename):
                return
            if os.path.getsize(self.filename) < ROTATE_BYTES:
                return
            base, ext = os.path.splitext(self.filename)
            n = 1
            while os.path.exists(base + "_%d%s" % (n, ext)):
                n += 1
            os.rename(self.filename, base + "_%d%s" % (n, ext))
            parts = []
            for m in range(1, n + 1):
                p = base + "_%d%s" % (m, ext)
                if os.path.exists(p):
                    parts.append((m, p))
            parts.sort()
            while len(parts) > ROTATE_KEEP:
                _, old = parts.pop(0)
                try:
                    os.remove(old)
                except Exception:
                    pass
        except Exception:
            pass

    def log(self, msg, level="INFO"):
        """level: INFO, WARN, ERROR, DEBUG.
        V4 (день 9): операторский лог — только INFO/WARN/ERROR.
        DEBUG (пульсы, смены потока, фон USB) идёт ТОЛЬКО в отладочный
        лог (если включён галочкой в GUI). GUI фильтрует DEBUG сам
        (в окне журнала оператор видит только суть)."""
        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = "[%s] [%s] %s" % (ts, level, msg)
        # 1. Консоль (отладка)
        print(line)
        # 2. Операторский лог — БЕЗ DEBUG-строк
        if self.filename and level != "DEBUG":
            try:
                self._rotate_if_needed()
                with open(self.filename, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass
        # 3. Отладочный лог — всё подряд, если включён
        if self.debug_enabled and self.debug_filename:
            try:
                with open(self.debug_filename, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass
        # 4. GUI — всё, GUI сам отфильтрует DEBUG
        for cb in self.callbacks:
            try:
                cb(line, level)
            except Exception:
                pass

# Глобальный экземпляр для удобства
logger = Logger()

# === EOF: logger.py | V4 ===