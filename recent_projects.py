# -*- coding: utf-8 -*-
# ============================================================
# recent_projects.py — список последних открытых проектов.
# Хранится рядом с gui_app.py в recent_projects.json (UTF-8).
# Логика LRU: свежие сверху, максимум MAX_RECENT, дубликатов нет.
# Используется стартовым окном (start_window.py) и gui_app.py
# (при открытии / новом / сохранении как).
# ============================================================
import os
import json
from logger import logger
import config

MAX_RECENT = 20
RECENT_FILE = os.path.join(config.BASE_DIR, "recent_projects.json")


def _name_from_path(path):
    """Имя проекта по умолчанию — имя файла без расширения."""
    try:
        return os.path.splitext(os.path.basename(path))[0]
    except Exception:
        return path


def load_recent():
    """Читает список последних проектов.
    Возвращает list словарей [{"path": ..., "name": ...}, ...].
    При любой ошибке — пустой список (не падает)."""
    if not os.path.exists(RECENT_FILE):
        return []
    try:
        with open(RECENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        result = []
        for item in data:
            if isinstance(item, dict):
                p = item.get("path")
                if p:
                    result.append({"path": p,
                                   "name": item.get("name") or _name_from_path(p)})
            elif isinstance(item, str) and item:
                # старый формат — просто строка пути
                result.append({"path": item, "name": _name_from_path(item)})
        return result[:MAX_RECENT]
    except Exception as e:
        logger.log("recent_projects: load error: %s" % e, "DEBUG")
        return []


def _save_recent(items):
    """Пишет список на диск. Ошибки тихие (DEBUG) — список всё равно
    останется в памяти на сессию."""
    try:
        with open(RECENT_FILE, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.log("recent_projects: save error: %s" % e, "DEBUG")


def add_recent(path, name=None):
    """Добавляет/поднимает проект в начало списка.
    Дубликатов нет (сравнение по normcase + abspath). Лимит MAX_RECENT."""
    if not path:
        return
    path = os.path.abspath(path)
    items = load_recent()
    nc = os.path.normcase(path)
    new_items = [it for it in items
                 if os.path.normcase(it.get("path", "")) != nc]
    new_items.insert(0, {"path": path, "name": name or _name_from_path(path)})
    if len(new_items) > MAX_RECENT:
        new_items = new_items[:MAX_RECENT]
    _save_recent(new_items)


def remove_recent(path):
    """Удаляет запись из списка (например, файл не найден)."""
    if not path:
        return
    path = os.path.abspath(path)
    nc = os.path.normcase(path)
    items = load_recent()
    new_items = [it for it in items
                 if os.path.normcase(it.get("path", "")) != nc]
    if len(new_items) != len(items):
        _save_recent(new_items)

# === EOF: recent_projects.py | V1 ===