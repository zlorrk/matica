# -*- coding: utf-8 -*-
# state.py — состояние проекта (одного заказчика).
# Проект = один файл .json. Лог живет рядом с проектом (привязка
# выполняется в start_window.py / gui_app.py, здесь - только данные).
# ВАЖНО: в tracks хранятся ОБЪЕКТЫ источников (StaticSource /
# GlobalCounterSource / ConcatSource / DatabaseSource), а не словари.
# Сериализация - to_dict(), восстановление - BaseSource.from_dict().
# Кодировка чтения utf-8-sig: терпит BOM от Блокнота.
#
# V2: ошибки load()/save() пишутся в ЖУРНАЛ (logger, ERROR - красным);
# флаг load_ok: False, если файл проекта не прочитался.
#
# V3 (задача «кодировка из базы данных»):
#  - ОБЩАЯ база проекта: self.db_store (DatabaseStore) - файл, строки,
#    позиция. Хранится в JSON отдельным блоком "database".
#  - Дорожки с типом DatabaseSource хранят только колонку и
#    префикс/суффикс; после загрузки всем им привязывается общий
#    store (bind_database_store) - позиция строки синхронна.
#  - Позиция строки (current_row) автосохраняется - серия
#    продолжается с той же строки после перезапуска.
import os
import json
from logger import logger
from data_sources import (BaseSource, GlobalCounterSource, ConcatSource,
                          StaticSource, DatabaseSource, DatabaseStore,
                          bind_database_store)


class ProjectState(object):
    """Хранит настройки одного проекта (одного заказчика)"""

    def __init__(self, filepath=None):
        self.filepath = filepath
        # False, если существующий файл проекта не прочитался
        self.load_ok = True
        # ОБЩАЯ база проекта (V3). None - база не загружена.
        self.db_store = None

        # Настройки по умолчанию. Источники - ОБЪЕКТЫ, не словари:
        # GUI и энкодер работают с src.prefix, src.get_value() и т.д.
        self.project_name = "Новый проект"
        self.tracks = {
            1: {"enabled": False, "source": StaticSource("")},
            2: {"enabled": True, "source": GlobalCounterSource(start=1, digits=9)},
            3: {"enabled": False, "source": StaticSource("")}
        }
        self.hico = True
        self.max_retries = 3
        self.verify_after_write = False
        self.debug_log = False  # V4 (день 9): подробный лог (по умолч. выкл.)

        # Если путь задан и файл есть - загружаем. Файл мог быть только
        # что создан (новый проект) - os.path.exists отсеет этот случай.
        if filepath and os.path.exists(filepath):
            self.load_ok = self.load()

    def save(self):
        if not self.filepath:
            return False

        data = {
            "project_name": self.project_name,
            "hico": self.hico,
            "max_retries": self.max_retries,
            "verify_after_write": self.verify_after_write,
            "debug_log": self.debug_log,
            "database": self.db_store.to_dict() if self.db_store else None,
            "tracks": {}
        }

        # Сериализуем каждую дорожку (источники знают, как себя записать)
        for t_num, t_data in self.tracks.items():
            data["tracks"][str(t_num)] = {
                "enabled": t_data["enabled"],
                "source": t_data["source"].to_dict()
            }

        try:
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            return True
        except Exception as e:
            # Ошибка сохранения - в журнал красным (V2)
            logger.log("Ошибка сохранения проекта: %s" % e, "ERROR")
            return False

    def load(self):
        try:
            # utf-8-sig: читает файл И с BOM, И без него. BOM раньше
            # ронял json.load - проект молча грузился дефолтным.
            with open(self.filepath, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)

            self.project_name = data.get("project_name", "Без имени")
            self.hico = data.get("hico", True)
            self.max_retries = data.get("max_retries", 3)
            self.verify_after_write = data.get("verify_after_write", False)
            self.debug_log = data.get("debug_log", False)

            # ОБЩАЯ база (V3): сначала восстанавливаем её - дорожкам
            # нужен готовый store для привязки
            db_data = data.get("database")
            if db_data:
                self.db_store = DatabaseStore.from_dict(db_data)
                # Ошибка загрузки файла базы - не авария проекта: дорожки
                # с базой скажут «База не загружена» при проверке СТАРТ
                if self.db_store.load_error:
                    logger.log("База проекта: %s (%s)" % (self.db_store.load_error,
                               self.db_store.filepath), "ERROR")

            for t_num in (1, 2, 3):
                t_str = str(t_num)
                if t_str in data.get("tracks", {}):
                    t_data = data["tracks"][t_str]
                    self.tracks[t_num]["enabled"] = t_data.get("enabled", False)

                    # Восстанавливаем источник КАК ОБЪЕКТ - структуре
                    # {"type": ..., ...} внутри ключа "source"
                    src_dict = t_data.get("source", {})
                    self.tracks[t_num]["source"] = BaseSource.from_dict(src_dict)

            # Привязываем общий store ко всем базам дорожек (V3),
            # включая вложенные в ConcatSource
            if self.db_store:
                for t_num in (1, 2, 3):
                    bind_database_store(self.tracks[t_num]["source"], self.db_store)
            return True
        except Exception as e:
            # Ошибка загрузки - в ЖУРНАЛ красным (V2): на этот момент лог
            # уже привязан (start_window привязывает его ДО создания
            # ProjectState), так что строка гарантированно дойдет и до
            # файла, и до окна.
            logger.log("Ошибка загрузки проекта: %s" % e, "ERROR")
            return False

# === EOF: state.py | V4 ===