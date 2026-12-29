# -*- coding: utf-8 -*-
# ============================================================
# gui_colors.py — палитра GUI Кодировщика Matica Chica.
# Вынесено из gui_app.py (рефакторинг V19, день 9).
# DEFAULT_COLORS — значения по умолчанию, если файла цвета.txt нет.
# load_colors() — читает цвета.txt, если он есть, поверх дефолтов.
# ============================================================
import os
import json
import config


DEFAULT_COLORS = {
    "Заголовок": "#004000",
    "Фон окна": "#f0f0f0",
    "Кнопка ОК": "#4CAF50",
    "Кнопка Отмена": "#971309",
    "Кнопка Выбрать": "#006a35",
    "Кнопка Настройка поля": "#6e6e6e",
    "Фон поля": "#e0e0e0",
    "Статусная строка": "#535353",
    "Текст в полях": "#333",
    "Предпросмотр": "#004000",
    "Фон кнопок": "#006a35",
}


def load_colors():
    """Цвета из файла 'цвета.txt' (как в Генераторе v22.0).
    Если файла нет или он битый — берутся DEFAULT_COLORS."""
    colors = dict(DEFAULT_COLORS)
    file_path = os.path.join(config.BASE_DIR, "цвета.txt")
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                colors.update(json.load(f))
        except Exception:
            pass
    return colors

# === EOF: gui_colors.py | V1 ===