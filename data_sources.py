# -*- coding: utf-8 -*-
# data_sources.py — источники данных дорожек.
# Базовый класс: get_value() / increment() / to_dict() / from_dict().
# Контейнер (ConcatSource) содержит source1/source2 - энкодер обходит
# его рекурсивно и инкрементирует только конечные источники.
#
# V2 (задача «кодировка из базы данных», адаптация модуля ИМПОРТ из
# Генератора v22.0; структура утверждена оператором 22.11):
#  - ОДНА БАЗА НА ПРОЕКТ. DatabaseStore хранит файл, строки, разделитель,
#    признак заголовков и ТЕКУЩУЮ СТРОКУ. DatabaseSource дорожки -
#    ссылка на колонку этой базы + префикс/суффикс. Две дорожки на
#    разных колонках одной базы всегда читают одну и ту же строку -
#    расползание позиций невозможно.
#  - Разделитель - по первой строке (как RecognitionModule): ';' ->
#    таб -> запятая. Без разделителя - вся строка = один столбец.
#  - Кодировки: utf-8-sig (Блокнот с BOM) -> cp1251 (Excel/старые).
#  - Пустые строки отрезаются при загрузке: пустая строка в конце базы
#    - это КОНЕЦ базы, а не ошибка (решение оператора 22.11).
#  - Пустая ячейка назначенной колонки В СЕРЕДИНЕ базы - ошибка:
#    check_ready() вернет "empty", серия остановится красной строкой.
#  - Инкремент = следующая строка ПОСЛЕ успешной карты (Se). Энкодер
#    дедуплицирует по store - одна база сдвигается ОДИН раз за карту.
#  - Позиция строки (current_row) сохраняется в проекте - серия
#    продолжается с той же строки после перезапуска.
import os
from logger import logger


class BaseSource(object):
    """Базовый класс для всех источников данных"""
    def __init__(self):
        self.name = "None"
        # Флаг контейнера: True у источников, которые содержат другие
        # источники (ConcatSource). Инкремент им напрямую НЕ вызываем -
        # вместо этого энкодер спускается внутрь к вложенным счетчикам.
        self.is_container = False

    def get_value(self):
        """Возвращает строку для кодирования"""
        return ""

    def to_dict(self):
        """Для сохранения в JSON"""
        return {"type": self.__class__.__name__}

    @staticmethod
    def from_dict(data):
        """Для загрузки из JSON"""
        t = data.get("type")
        if t == "GlobalCounterSource":
            return GlobalCounterSource.from_dict(data)
        elif t == "ConcatSource":
            return ConcatSource.from_dict(data)
        elif t == "StaticSource":
            return StaticSource.from_dict(data)
        elif t == "DatabaseSource":
            return DatabaseSource.from_dict(data)
        return BaseSource()


class StaticSource(BaseSource):
    """Просто статичный текст (ввод вручную)"""
    def __init__(self, text=""):
        self.name = "Static Text"
        self.text = text

    def get_value(self):
        return self.text

    def to_dict(self):
        d = BaseSource.to_dict(self)
        d["text"] = self.text
        return d

    @staticmethod
    def from_dict(data):
        return StaticSource(text=data.get("text", ""))


class GlobalCounterSource(BaseSource):
    """Глобальный счетчик (как на 2-м скрине CardFive)"""
    def __init__(self, start=1, step=1, digits=9, prefix="", suffix=""):
        self.name = "Global Counter"
        self.current = start
        self.step = step
        self.digits = digits
        self.prefix = prefix
        self.suffix = suffix

    def get_value(self):
        # Форматируем число с ведущими нулями
        num_str = str(self.current).zfill(self.digits)
        return "%s%s%s" % (self.prefix, num_str, self.suffix)

    def increment(self):
        self.current += self.step

    def to_dict(self):
        d = BaseSource.to_dict(self)
        d.update({
            "current": self.current, "step": self.step, "digits": self.digits,
            "prefix": self.prefix, "suffix": self.suffix
        })
        return d

    @staticmethod
    def from_dict(data):
        obj = GlobalCounterSource(
            start=data.get("current", 1),
            step=data.get("step", 1),
            digits=data.get("digits", 9),
            prefix=data.get("prefix", ""),
            suffix=data.get("suffix", "")
        )
        return obj


class DatabaseStore(object):
    """ОБЩАЯ база проекта: файл, строки, позиция. Одна на проект -
    все дорожки-«базы» читают один и тот же объект, позиция строки
    синхронна по определению. Позиция (current_row) сохраняется в
    проекте и сдвигается ТОЛЬКО после успешной карты (Se)."""

    def __init__(self, filepath="", has_header=False):
        self.name = "База данных"
        self.filepath = filepath or ""
        self.has_header = bool(has_header)
        self.rows = []          # строки данных: каждая - список полей
        self.separator = ";"
        self.current_row = 1    # позиция (строки данных, с 1)
        self.load_error = ""    # текст ошибки загрузки (для GUI)
        self._load_file()

    def _load_file(self):
        """Чтение базы в память. Файл читается ОДИН раз - во время
        серии не перечитывается (подмена файла на лету незаметно
        изменила бы данные). Пустые строки отрезаются: пустая строка
        в конце файла - конец базы, а не ошибка."""
        self.rows = []
        self.load_error = ""
        if not self.filepath:
            return
        if not os.path.exists(self.filepath):
            self.load_error = "файл не найден"
            logger.log("База данных: файл не найден: %s" % self.filepath, "ERROR")
            return
        text = None
        for enc in ("utf-8-sig", "cp1251"):
            try:
                with open(self.filepath, "r", encoding=enc) as f:
                    text = f.read()
                break
            except Exception:
                continue
        if text is None:
            self.load_error = "не читается (кодировка)"
            logger.log("База данных: файл не читается ни в utf-8, ни в cp1251: %s"
                       % self.filepath, "ERROR")
            return
        lines = []
        for ln in text.splitlines():
            ln = ln.strip()
            if ln:
                lines.append(ln)
        if not lines:
            self.load_error = "файл пуст"
            logger.log("База данных: файл пуст: %s" % self.filepath, "ERROR")
            return
        # Разделитель - по первой строке (RecognitionModule): ';' ->
        # таб -> запятая -> ';' (один столбец: вся строка = значение)
        first = lines[0]
        if ";" in first:
            self.separator = ";"
        elif "\t" in first:
            self.separator = "\t"
        elif "," in first:
            self.separator = ","
        else:
            self.separator = ";"
        if self.has_header:
            lines = lines[1:]
        for ln in lines:
            # Урезанная строка (меньше колонок, чем в заголовках)
            # молча дополняется пустыми (решение оператора 22.11):
            # если до такой ячейки дойдет дело, пустая ячейка
            # остановит серию по правилу «колонка пустая»
            cells = [c.strip() for c in ln.split(self.separator)]
            self.rows.append(cells)
        logger.log("База данных: %s - %d строк, разделитель %r"
                   % (os.path.basename(self.filepath), len(self.rows), self.separator))

    @property
    def rows_total(self):
        """Количество строк данных (без заголовка)"""
        return len(self.rows)

    @property
    def exhausted(self):
        """База кончилась: строк больше нет"""
        return self.current_row > len(self.rows)

    def get_cell(self, column_index):
        """Ячейка текущей строки (с пустотой, без префикса/суффикса)"""
        if self.exhausted or self.current_row < 1:
            return ""
        row = self.rows[self.current_row - 1]
        if column_index >= len(row):
            return ""
        return row[column_index]

    def advance(self):
        """Следующая строка. Когда база кончилась - НЕ сдвигаем."""
        if not self.exhausted:
            self.current_row += 1

    def describe(self):
        """Короткая строка о позиции в базе - для GUI и журнала"""
        if self.load_error:
            return "База: ОШИБКА (%s)" % self.load_error
        if not self.rows:
            return "База: строк нет"
        return "База: строка %d из %d" % (self.current_row, self.rows_total)

    def to_dict(self):
        return {
            "type": "DatabaseStore",
            "filepath": self.filepath,
            "has_header": self.has_header,
            "current_row": self.current_row,
        }

    @staticmethod
    def from_dict(data):
        obj = DatabaseStore(
            filepath=data.get("filepath", ""),
            has_header=data.get("has_header", False),
        )
        saved = data.get("current_row", 1)
        try:
            obj.current_row = int(saved)
        except (TypeError, ValueError):
            obj.current_row = 1
        if obj.current_row < 1:
            obj.current_row = 1
        return obj


class DatabaseSource(BaseSource):
    """Дорожка с типом «База»: ссылка на колонку ОБЩЕЙ базы проекта
    (DatabaseStore) + префикс/суффикс.
    Примеры (решение оператора 22.11):
      полная база: колонка 'ISO track 2' уже содержит готовую строку
      дорожки '790=51022=1836801=3511267=158' - префикс/суффикс пустые;
      урезанная база: в ячейке только '45612', а кодировать надо
      '778=45612=0000' - префикс '778=', суффикс '=0000'."""

    def __init__(self, store=None, column_index=0, prefix="", suffix=""):
        self.name = "База данных"
        self.store = store          # общий DatabaseStore проекта
        try:
            self.column_index = int(column_index)
        except (TypeError, ValueError):
            self.column_index = 0
        if self.column_index < 0:
            self.column_index = 0
        self.prefix = prefix or ""
        self.suffix = suffix or ""

    def get_value(self):
        """Итоговая строка дорожки: префикс + ячейка текущей строки +
        суффикс. Пустая ячейка (конец базы / пустая колонка) -> '' -
        префикс/суффикс на пустоте не склеиваются."""
        if self.store is None:
            return ""
        cell = self.store.get_cell(self.column_index)
        if cell == "":
            return ""
        return "%s%s%s" % (self.prefix, cell, self.suffix)

    def check_ready(self):
        """Проверка перед захватом карты (энкодер, шаг 0).
        Возвращает (status, сообщение):
          ok    - можно кодировать;
          end   - база кончилась: серия завершается ЧИСТО (не авария);
          empty - авария: база не загружена / пустая ячейка середины.
        Проверка ДО Si: карта не тратится."""
        if self.store is None or self.store.load_error:
            return ("empty", "База не загружена%s - задайте базу в настройках дорожки %s"
                    % ((" (%s)" % self.store.load_error) if self.store else "",
                       self.column_index + 1))
        if self.store.exhausted:
            return ("end", "База кончилась (%d строк обработано). Серия завершена."
                    % self.store.rows_total)
        cell = self.store.get_cell(self.column_index)
        if cell == "":
            return ("empty", "Строка %d: колонка %d пустая - серия остановлена."
                    % (self.store.current_row, self.column_index + 1))
        return ("ok", self.describe())

    def increment(self):
        """Следующая строка (энкодер вызывает только после Se)"""
        if self.store:
            self.store.advance()

    def describe(self):
        if self.store is None:
            return "База: не загружена"
        return "%s, колонка %d" % (self.store.describe(), self.column_index + 1)

    def to_dict(self):
        d = BaseSource.to_dict(self)
        d.update({
            "column_index": self.column_index,
            "prefix": self.prefix,
            "suffix": self.suffix,
        })
        return d

    @staticmethod
    def from_dict(data):
        # store привязывается позже: state.load() восстанавливает общую
        # базу и вызывает bind_database_store() для всех дорожек
        return DatabaseSource(
            store=None,
            column_index=data.get("column_index", 0),
            prefix=data.get("prefix", ""),
            suffix=data.get("suffix", ""),
        )


def bind_database_store(src, store):
    """Привязать общий DatabaseStore ко ВСЕМ DatabaseSource внутри
    дерева источников (включая вложенные в ConcatSource). Вызывается
    state.load() после восстановления дорожек."""
    if src is None:
        return
    if isinstance(src, DatabaseSource):
        src.store = store
    elif getattr(src, "is_container", False):
        bind_database_store(getattr(src, "source1", None), store)
        bind_database_store(getattr(src, "source2", None), store)


class ConcatSource(BaseSource):
    """Склейка двух источников: префикс + значение1 + разделитель + значение2"""
    def __init__(self):
        self.name = "Concat"
        # Контейнер: содержит source1/source2, инкремент проксируется
        # внутрь. Энкодер обходит его рекурсивно (см. card_encoder).
        self.is_container = True
        self.source1 = None      # Первый источник (например, счетчик)
        self.source2 = None      # Второй источник (например, статичный текст)
        self.prefix = ""         # Префикс перед всей строкой
        self.separator = ""      # Разделитель между источниками

    def get_value(self):
        val1 = self.source1.get_value() if self.source1 else ""
        val2 = self.source2.get_value() if self.source2 else ""
        return self.prefix + val1 + self.separator + val2

    def increment(self):
        # Проксируем инкремент в счетчик (если он внутри)
        if self.source1 and hasattr(self.source1, "increment"):
            self.source1.increment()
        if self.source2 and hasattr(self.source2, "increment"):
            self.source2.increment()

    def to_dict(self):
        d = BaseSource.to_dict(self)
        d.update({
            "prefix": self.prefix,
            "separator": self.separator,
            "source1": self.source1.to_dict() if self.source1 else None,
            "source2": self.source2.to_dict() if self.source2 else None,
        })
        return d

    @staticmethod
    def from_dict(data):
        obj = ConcatSource()
        obj.prefix = data.get("prefix", "")
        obj.separator = data.get("separator", "")
        s1 = data.get("source1")
        s2 = data.get("source2")
        if s1:
            obj.source1 = BaseSource.from_dict(s1)
        if s2:
            obj.source2 = BaseSource.from_dict(s2)
        return obj

# === EOF: data_sources.py | V2 ===