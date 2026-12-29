# -*- coding: utf-8 -*-
# ============================================================
# КОДИРОВЩИК MATICA CHICA — GUI (переписан целиком, V7)
# Компоновка и стиль — по образцу "Генератор v22.0":
# шапка + левая панель (модуль) + правая панель (журнал) + статус-строка.
# Цвета загружаются из файла "цвета.txt".
#
# ГЛАВНОЕ ПРАВИЛО V7 (косяк зависания 21.11): Tk-виджеты трогает
# ТОЛЬКО главный поток. Рабочий поток сообщает через ОЧЕРЕДЬ
# (put_message), главный поток разбирает очередь в process_queue.
# Прямые вызовы Tk из рабочего потока (был _update_stats) подвешивали
# главный цикл: кодировка шла, а интерфейс замирал - журнал пуст,
# плашка на старом номере, счетчики на нуле.
#
# V7 (сводка накопленного):
#  - Третий тип источника «База» + кнопки «Настройка…»/«Строка…»
#    В СТРОКЕ «Источник» (не отдельной строкой полей).
#  - Окно «База данных» (RecognitionModule): файл / вставка списка,
#    разделитель сам (';' -> таб -> запятая), заголовки, предпросмотр
#    с выделением и Ctrl+C. Окно настраивает ТОЛЬКО дорожку, из
#    которой открыто. Путь чистится от кавычек/пробелов, ошибки
#    разбора ВИДНЫ в строке статуса окна.
#  - База ОДНА НА ПРОЕКТ: дорожки выбирают КОЛОНКИ общей базы.
#    Префикс/суффикс - для урезанных баз ('45612' -> '778=45612=0000').
#  - Повторное «Готово» на том же файле НЕ сбрасывает строку.
#  - Окно «Строка…» - ручной выбор строки базы (как Find in Field):
#    «Первый совпавший» / «Вперед >>» / «<< Назад».
#  - Позиция строки сохраняется в проекте; инкремент - ТОЛЬКО после Se.
#  - Проверка базы перед СТАРТ и в энкодере (шаг 0, card_encoder V3):
#    конец базы - чистое завершение; пустая ячейка - авария.
#  - Диалоги оператора - собственные окна TK (шрифт крупнее системного).
#  - Облегченный журнал: DEBUG - только в файл, окно фильтрует.
#  - Журнал ОЧИЩАЕТСЯ при смене проекта; имя проекта берется из имени
#    файла, если в проекте стандартное «Новый проект».
#  - Трейсы prefix/suffix в окне настроек заменены на KeyRelease:
#    трейсы накапливались при каждом открытии окна.
# ============================================================
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from tkinter import font as tkfont
import os
import json
import threading
import queue
import time

from state import ProjectState
from data_sources import (GlobalCounterSource, StaticSource,
                          DatabaseSource, DatabaseStore,
                          bind_database_store)
from card_encoder import CardEncoder
from logger import logger
from start_window import choose_project, bind_log_to_project
from recent_projects import add_recent
# V21 (рефакторинг): окно «Позиция строки» вынесено в отдельный файл
from database_position_window import DatabasePositionWindow
# V22 (рефакторинг): окно «База данных» вынесено в отдельный файл
from database_settings_window import DatabaseSettingsWindow
import config

# USB-драйвер может отсутствовать (нет pyusb) — GUI всё равно должен открыться
try:
    from usb_driver import ChicaDriver
    USB_OK = True
except ImportError:
    USB_OK = False


# V19 (рефакторинг): палитра вынесена в gui_colors.py
from gui_colors import DEFAULT_COLORS, load_colors


# V20 (рефакторинг): DialogBridge вынесен в dialog_bridge.py
from dialog_bridge import DialogBridge

class ChicaApp(object):
    def __init__(self, root, project):
        self.root = root
        # Проект создан/открыт в стартовом окне (start_window.choose_project),
        # лог уже привязан к проекту и очищен по ответу оператора
        self.project = project
        self.root.title("Кодировщик Matica Chica")
        try:
            self.root.state("zoomed")
        except Exception:
            self.root.geometry("1250x800")
        self.colors = load_colors()
        self.root.configure(bg=self.colors.get("Фон окна", "#f0f0f0"))

        # === ШРИФТЫ (крупные, как в Генераторе) ===
        self.title_font = tkfont.Font(family="Segoe UI", size=24, weight="bold")
        self.label_font = tkfont.Font(family="Segoe UI", size=18)
        self.entry_font = tkfont.Font(family="Segoe UI", size=16)
        self.button_font = tkfont.Font(family="Segoe UI", size=18, weight="bold")
        self.section_font = tkfont.Font(family="Segoe UI", size=16, weight="bold")
        self.num_font = tkfont.Font(family="Consolas", size=30, weight="bold")
        self.log_font = tkfont.Font(family="Consolas", size=12)

        # === Состояние ===
        # self.project уже присвоен ВЫШЕ из аргумента (проект стартового
        # окна). Строки self.project = None здесь быть НЕ должно.
        self.driver = ChicaDriver() if USB_OK else None
        self.encoder = CardEncoder(self.driver) if self.driver else None
        self.queue = queue.Queue()
        self.worker = None
        self.stop_flag = threading.Event()
        # V10 (правка 6.2 ANALIZ): флаг «идет чтение дорожки». Пока
        # стоит - СТАРТ, повторное чтение и подключение/отключение
        # заблокированы (правило V7: один USB - одна операция). Иначе
        # два потока лезут в принтер одновременно, ответы путаются,
        # ложные аварии.
        self.read_busy = threading.Event()
        self.bridge = DialogBridge(self)
        self.connected = False

        # Счетчики сессии
        self.ok_count = 0
        self.err_count = 0

        # Переменные интерфейса
        self.status_var = tk.StringVar(value="Готов к работе")
        self.count_var = tk.StringVar(value="1")
        self.retries_var = tk.StringVar(value="3")
        self.hico_var = tk.BooleanVar(value=True)
        # Чекбокс проверки записи чтением (Smr всех дорожек)
        self.verify_var = tk.BooleanVar(value=True)
        # V23 (день 9): чекбокс «Отладка (подробный лог)».
        # По умолчанию выключен. Включает запись DEBUG-строк (пульсы,
        # смены потока, фон USB) в отдельный файл <лог>_отладка.txt.
        # Операторский лог при этом остаётся чистым.
        self.debug_log_var = tk.BooleanVar(value=False)
        self.track_vars = {}
        self.track_frames = {}

        # Лог: подписка через очередь (потокобезопасно)
        logger.add_callback(lambda line, level: self.put_message(("log", line, level)))

        self.setup_menu()
        self.setup_ui()
        # Название берем из ИМЕНИ ФАЙЛА, если в проекте стандартное
        # «Новый проект» (косяк прогона: при создании через стартовое
        # окно имя файла есть, а project_name оставался дефолтным)
        if self.project.project_name in ("", "Новый проект", "Без имени"):
            self._sync_name_from_path()
        self._fill_gui_from_project()
        self.update_title()
        self.process_queue()

        # Закрытие окна: сохраняем последний номер счетчика / строку базы
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ========================================================
    # МЕНЮ
    # ========================================================
    def setup_menu(self):
        menubar = tk.Menu(self.root, font=("Segoe UI", 12))
        file_menu = tk.Menu(menubar, tearoff=0, font=("Segoe UI", 12))
        # V15 (правка 1.5 ANALIZ, решение Б): сохраняем ССЫЛКИ на пункты
        # меню, чтобы гасить их во время серии. Раньше они оставались
        # активными: «Открыть»/«Новый» подменяли проект посреди серии,
        # воркер писал в старые источники, а плашка/автосохранение уже
        # работали с новым проектом - прогресс серии терялся.
        self.menu_new = file_menu
        file_menu.add_command(label="Новый проект...", command=lambda: self.new_project(True))
        file_menu.add_command(label="Открыть проект...", command=self.open_project)
        file_menu.add_command(label="Сохранить проект", command=self.save_project)
        # «Сохранить как» — всегда спрашивает путь и имя файла
        file_menu.add_command(label="Сохранить проект как...", command=self.save_project_as)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.on_close)
        menubar.add_cascade(label="Файл", menu=file_menu)
        # Сохраняем ссылку на всё меню «Файл» - гасить будем индексы
        self.file_menu = file_menu
        help_menu = tk.Menu(menubar, tearoff=0, font=("Segoe UI", 12))
        help_menu.add_command(label="О программе", command=lambda: messagebox.showinfo(
            "О программе", "Кодировщик Matica Chica", parent=self.root))
        menubar.add_cascade(label="Помощь", menu=help_menu)
        self.root.config(menu=menubar)

    # ========================================================
    # ИНТЕРФЕЙС (компоновка как в Генераторе v22.0)
    # ========================================================
    def setup_ui(self):
        C = self.colors

        # [1] Шапка — темно-зеленая, как в Генераторе
        header_frame = tk.Frame(self.root, bg=C.get("Заголовок"), height=70)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)
        self.header_label = tk.Label(header_frame, text="ПРОЕКТ: Новый проект",
                                     font=self.title_font, bg=C.get("Заголовок"), fg="white")
        self.header_label.pack(pady=12)

        # [2] Основная область: слева модуль кодирования, справа журнал
        main_frame = tk.Frame(self.root, bg=C.get("Фон окна"))
        main_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        # --- ЛЕВАЯ ПАНЕЛЬ: модуль кодирования ---
        left_frame = tk.Frame(main_frame, bg=C.get("Фон окна"))
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

        # Статус крупно
        self.status_label = tk.Label(left_frame, textvariable=self.status_var,
                                     font=("Segoe UI", 20, "bold"),
                                     bg=C.get("Фон окна"), fg=C.get("Предпросмотр"))
        self.status_label.pack(fill=tk.X, pady=(5, 5))

        # Прогресс
        self.progress = ttk.Progressbar(left_frame, maximum=100)
        self.progress.pack(fill=tk.X, pady=5)

        # НОМЕР КАРТЫ — крупно, всегда видно, что кодируется
        num_frame = tk.Frame(left_frame, bg="white", bd=2, relief=tk.GROOVE)
        num_frame.pack(fill=tk.X, pady=8)
        tk.Label(num_frame, text="Кодируется:", font=("Segoe UI", 14),
                 bg="white", fg=C.get("Текст в полях")).pack(pady=(6, 0))
        self.card_label = tk.Label(num_frame, text="—", font=self.num_font,
                                   bg="white", fg=C.get("Предпросмотр"))
        self.card_label.pack(pady=(0, 6))

        # Счетчики сессии
        stats_frame = tk.Frame(left_frame, bg=C.get("Фон окна"))
        stats_frame.pack(fill=tk.X, pady=5)
        self.lbl_total = self._stat(stats_frame, "Всего:", 0)
        self.lbl_ok = self._stat(stats_frame, "Успешно:", 0)
        self.lbl_err = self._stat(stats_frame, "Ошибок:", 0)

        # Параметры запуска
        params_frame = tk.Frame(left_frame, bg=C.get("Фон окна"))
        params_frame.pack(fill=tk.X, pady=5)
        tk.Label(params_frame, text="Количество карт:", font=self.label_font,
                 bg=C.get("Фон окна")).pack(side=tk.LEFT, padx=(0, 5))
        tk.Spinbox(params_frame, from_=1, to=10000, textvariable=self.count_var,
                   font=self.entry_font, bg="white", width=7).pack(side=tk.LEFT, padx=(0, 20))
        tk.Checkbutton(params_frame, text="HICO", variable=self.hico_var,
                       font=self.label_font, bg=C.get("Фон окна")).pack(side=tk.LEFT, padx=(0, 20))
        tk.Label(params_frame, text="Попыток:", font=self.label_font,
                 bg=C.get("Фон окна")).pack(side=tk.LEFT, padx=(0, 5))
        tk.Spinbox(params_frame, from_=1, to=9, textvariable=self.retries_var,
                   font=self.entry_font, bg="white", width=4).pack(side=tk.LEFT, padx=(0, 20))
        tk.Checkbutton(params_frame, text="Проверка (Smr)", variable=self.verify_var,
                       font=self.label_font, bg=C.get("Фон окна")).pack(side=tk.LEFT)
        # V23 (день 9): чекбокс подробного лога (по умолчанию ВЫКЛ).
        # Шрифт 14 — чтобы влезло в строку, не ломая компоновку.
        tk.Checkbutton(params_frame, text="Отладка (подробный лог)",
                       variable=self.debug_log_var, command=self._on_debug_toggle,
                       font=("Segoe UI", 14), bg=C.get("Фон окна")
                       ).pack(side=tk.LEFT, padx=(20, 0))

        # --- НАСТРОЙКИ ДОРОЖЕК (на главной, без отдельной вкладки) ---
        for t in (1, 2, 3):
            self._build_track_panel(left_frame, t)

        # Кнопки управления
        btn_frame = tk.Frame(left_frame, bg=C.get("Фон окна"))
        btn_frame.pack(fill=tk.X, pady=10)
        self.btn_connect = tk.Button(btn_frame, text="ПОДКЛЮЧИТЬ", command=self.toggle_connect,
                                     font=self.button_font, bg=C.get("Кнопка Выбрать"), fg="white",
                                     padx=15, pady=10, relief=tk.RAISED, bd=0, cursor="hand2")
        self.btn_connect.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.btn_start = tk.Button(btn_frame, text="СТАРТ", command=self.start_batch,
                                   font=self.button_font, bg=C.get("Кнопка ОК"), fg="white",
                                   padx=15, pady=10, relief=tk.RAISED, bd=0, cursor="hand2",
                                   state=tk.DISABLED)
        self.btn_start.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.btn_stop = tk.Button(btn_frame, text="СТОП", command=self.stop_batch,
                                  font=self.button_font, bg=C.get("Кнопка Отмена"), fg="white",
                                  padx=15, pady=10, relief=tk.RAISED, bd=0, cursor="hand2",
                                  state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.btn_read = tk.Button(btn_frame, text="ЧТЕНИЕ ДОРОЖКИ", command=self.read_track_dialog,
                                  font=self.button_font, bg=C.get("Кнопка Настройка поля"), fg="white",
                                  padx=15, pady=10, relief=tk.RAISED, bd=0, cursor="hand2",
                                  state=tk.DISABLED)
        self.btn_read.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # --- ПРАВАЯ ПАНЕЛЬ: ЖУРНАЛ (всегда виден) ---
        right_frame = tk.LabelFrame(main_frame, text="Журнал", font=self.section_font,
                                    bg=C.get("Фон окна"), fg=C.get("Текст в полях"),
                                    padx=8, pady=8, width=430)
        right_frame.pack(side=tk.RIGHT, fill=tk.Y)
        right_frame.pack_propagate(False)
        log_wrap = tk.Frame(right_frame, bg="white")
        log_wrap.pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(log_wrap, font=self.log_font, bg="white",
                                fg=C.get("Текст в полях"), wrap=tk.WORD,
                                state=tk.DISABLED, width=45)
        log_scroll = ttk.Scrollbar(log_wrap, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        log_wrap.grid_rowconfigure(0, weight=1)
        log_wrap.grid_columnconfigure(0, weight=1)
        # Цвета уровней в журнале
        self.log_text.tag_configure("ERROR", foreground="#971309")
        self.log_text.tag_configure("WARN", foreground="#B8860B")
        self.log_text.tag_configure("INFO", foreground=C.get("Текст в полях"))
        # Кнопки журнала
        log_btns = tk.Frame(right_frame, bg=C.get("Фон окна"))
        log_btns.pack(fill=tk.X, pady=(6, 0))
        tk.Button(log_btns, text="Очистить журнал", command=self.clear_log,
                  font=("Segoe UI", 12, "bold"), bg=C.get("Кнопка Настройка поля"),
                  fg="white", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
        tk.Button(log_btns, text="Открыть лог", command=self.open_log,
                  font=("Segoe UI", 12, "bold"), bg=C.get("Кнопка Настройка поля"),
                  fg="white", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, expand=True, fill=tk.X)

        # Статусная строка внизу (как в Генераторе)
        self.status_bar = tk.Label(self.root, text="Готов к работе",
                                   font=("Segoe UI", 13),
                                   bg=C.get("Статусная строка"), fg="white",
                                   anchor="w", padx=10, pady=6)
        self.status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        self._sync_button_states()

    def _stat(self, parent, title, value):
        box = tk.Frame(parent, bg="white", bd=1, relief=tk.GROOVE, padx=12, pady=4)
        box.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=4)
        tk.Label(box, text=title, font=("Segoe UI", 13),
                 bg="white", fg=self.colors.get("Текст в полях")).pack()
        lbl = tk.Label(box, text=str(value), font=("Segoe UI", 20, "bold"),
                       bg="white", fg=self.colors.get("Предпросмотр"))
        lbl.pack()
        return lbl

    def _build_track_panel(self, parent, track_num):
        """Панель дорожки: чекбокс «Кодировать», тип источника, поля,
        живой предпросмотр. Типы: Счетчик / Текст / База."""
        C = self.colors
        frame = tk.LabelFrame(parent, text="Дорожка %d" % track_num,
                              font=self.section_font,
                              bg=C.get("Фон окна"), fg=C.get("Текст в полях"),
                              padx=8, pady=6)
        frame.pack(fill=tk.X, pady=4)
        self.track_frames[track_num] = frame

        row0 = tk.Frame(frame, bg=C.get("Фон окна"))
        row0.pack(fill=tk.X)
        enabled_var = tk.BooleanVar(value=(track_num == 2))
        tk.Checkbutton(row0, text="Кодировать", variable=enabled_var,
                       font=("Segoe UI", 14), bg=C.get("Фон окна"),
                       command=self._update_preview).pack(side=tk.LEFT)
        type_var = tk.StringVar(value="Счетчик")
        tk.Label(row0, text="Источник:", font=("Segoe UI", 14),
                 bg=C.get("Фон окна")).pack(side=tk.LEFT, padx=(15, 5))
        # ОБЯЗАТЕЛЬНО pack() И command= - без них список не виден
        # и не переключает типы (косяки прогона 21.11)
        om = tk.OptionMenu(row0, type_var, "Счетчик", "Текст", "База",
                           command=lambda v, tn=track_num: self._on_track_type_changed(tn))
        om.config(font=("Segoe UI", 13), bg="white")
        om.pack(side=tk.LEFT)

        fields = tk.Frame(frame, bg=C.get("Фон окна"))
        fields.pack(fill=tk.X, pady=(4, 0))

        tv = {"enabled": enabled_var, "type": type_var, "fields": fields,
              "prefix": tk.StringVar(), "start": tk.StringVar(value="1"),
              "digits": tk.StringVar(value="9"), "suffix": tk.StringVar(),
              "text": tk.StringVar(),
              "column": tk.StringVar(value="0"),  # колонка базы (с 0; 0 - не выбрана)
              "row0": row0,       # строка «Кодировать/Источник» - для кнопок базы
              "db_area": None,    # контейнер кнопок базы (создается в ветке «База»)
              "db_info": None}
        self.track_vars[track_num] = tv
        for key in ("prefix", "start", "digits", "suffix", "text", "column"):
            tv[key].trace("w", self._update_preview)

        # Живой предпросмотр
        prev_row = tk.Frame(frame, bg=C.get("Фон окна"))
        prev_row.pack(fill=tk.X)
        tk.Label(prev_row, text="Пример:", font=("Segoe UI", 12),
                 bg=C.get("Фон окна")).pack(side=tk.LEFT)
        prev_lbl = tk.Label(prev_row, text="—", font=("Consolas", 16, "bold"),
                            bg=C.get("Фон окна"), fg=C.get("Предпросмотр"))
        prev_lbl.pack(side=tk.LEFT, padx=8)
        tv["preview"] = prev_lbl
        self._on_track_type_changed(track_num)

    def _on_track_type_changed(self, track_num):
        """Перестраивает поля дорожки под выбранный тип"""
        C = self.colors
        tv = self.track_vars[track_num]
        for w in tv["fields"].winfo_children():
            w.destroy()
        # Кнопки/подпись базы живут в строке «Источник» - при смене
        # типа убираем и их
        if tv.get("db_area") is not None:
            tv["db_area"].destroy()
            tv["db_area"] = None
        if tv["type"].get() == "Счетчик":
            # После ветки «Текст» колонка 1 осталась растянутой
            # (weight=1) - поле «Префикс» расползалось. Сбрасываем.
            tv["fields"].grid_columnconfigure(1, weight=0)
            tk.Label(tv["fields"], text="Префикс:", font=("Segoe UI", 14),
                     bg=C.get("Фон окна")).grid(row=0, column=0, sticky="w", padx=(0, 5))
            tk.Entry(tv["fields"], textvariable=tv["prefix"], font=self.entry_font,
                     bg="white", width=14).grid(row=0, column=1, padx=(0, 15))
            tk.Label(tv["fields"], text="Старт:", font=("Segoe UI", 14),
                     bg=C.get("Фон окна")).grid(row=0, column=2, padx=(0, 5))
            tk.Entry(tv["fields"], textvariable=tv["start"], font=self.entry_font,
                     bg="white", width=8).grid(row=0, column=3, padx=(0, 15))
            tk.Label(tv["fields"], text="Цифр:", font=("Segoe UI", 14),
                     bg=C.get("Фон окна")).grid(row=0, column=4, padx=(0, 5))
            tk.Spinbox(tv["fields"], from_=1, to=20, textvariable=tv["digits"],
                       font=self.entry_font, bg="white", width=4).grid(row=0, column=5, padx=(0, 15))
            tk.Label(tv["fields"], text="Суффикс:", font=("Segoe UI", 14),
                     bg=C.get("Фон окна")).grid(row=0, column=6, padx=(0, 5))
            tk.Entry(tv["fields"], textvariable=tv["suffix"], font=self.entry_font,
                     bg="white", width=10).grid(row=0, column=7)
        elif tv["type"].get() == "База":
            # Кнопки «Настройка…»/«Строка…» и состояние базы - В ТОЙ ЖЕ
            # строке, что и «Источник» (решение оператора): отдельная
            # строка полей не нужна, кнопки внизу не поджимаются
            db_area = tk.Frame(tv["row0"], bg=C.get("Фон окна"))
            db_area.pack(side=tk.LEFT, padx=(10, 0))
            tv["db_area"] = db_area
            tk.Button(db_area, text="Настройка...",
                      command=lambda: DatabaseSettingsWindow(self, track_num),
                      font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Настройка поля"),
                      fg="white", padx=14, pady=4, cursor="hand2").pack(side=tk.LEFT)
            # Ручной выбор строки базы (как Find in Field в CardFive):
            # пропустить вперед / вернуться назад к нужным номерам
            tk.Button(db_area, text="Строка...",
                      command=lambda: DatabasePositionWindow(self),
                      font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Настройка поля"),
                      fg="white", padx=14, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(8, 0))
            db_info = tk.Label(db_area, text="", font=("Segoe UI", 13),
                               bg=C.get("Фон окна"), fg=C.get("Текст в полях"))
            db_info.pack(side=tk.LEFT, padx=(15, 0))
            tv["db_info"] = db_info
        else:
            tk.Label(tv["fields"], text="Текст:", font=("Segoe UI", 14),
                     bg=C.get("Фон окна")).grid(row=0, column=0, sticky="w", padx=(0, 5))
            tk.Entry(tv["fields"], textvariable=tv["text"], font=self.entry_font,
                     bg="white").grid(row=0, column=1, sticky="ew")
            tv["fields"].grid_columnconfigure(1, weight=1)
        self._update_preview()

    def _to_int(self, text, default):
        """Строка -> int, ошибка -> default"""
        try:
            return int(str(text).strip())
        except (TypeError, ValueError):
            return default

    def _update_preview(self, *args):
        """Живой предпросмотр значений всех дорожек"""
        for t in (1, 2, 3):
            tv = self.track_vars.get(t)
            if not tv or "preview" not in tv:
                continue
            if not tv["enabled"].get():
                tv["preview"].config(text="(выкл)")
                continue
            if tv["type"].get() == "Счетчик":
                start = self._to_int(tv["start"].get(), 1)
                digits = self._to_int(tv["digits"].get(), 9)
                txt = "%s%s%s" % (tv["prefix"].get(), str(start).zfill(digits), tv["suffix"].get())
            elif tv["type"].get() == "База":
                # Ячейка ТЕКУЩЕЙ строки общей базы + префикс/суффикс
                store = self.project.db_store if self.project else None
                if store is None or store.load_error:
                    txt = "(база не загружена)"
                elif store.exhausted:
                    txt = "(база кончилась)"
                else:
                    cell = store.get_cell(self._to_int(tv["column"].get(), 0))
                    if cell == "":
                        txt = "(колонка пустая)"
                    else:
                        txt = "%s%s%s" % (tv["prefix"].get(), cell, tv["suffix"].get())
                # Подпись у кнопок базы
                if tv.get("db_info") is not None:
                    if store is None:
                        tv["db_info"].config(text="база не загружена")
                    elif store.load_error:
                        tv["db_info"].config(text="ошибка: %s" % store.load_error)
                    else:
                        tv["db_info"].config(text=store.describe())
            else:
                txt = tv["text"].get()
            tv["preview"].config(text=txt if txt else "(пусто)")

    # ========================================================
    # ПРОЕКТЫ
    # ========================================================
    def _sync_name_from_path(self):
        """Название проекта = имя файла без расширения (шапка всегда совпадает с файлом)"""
        base = os.path.splitext(os.path.basename(self.project.filepath))[0]
        self.project.project_name = base

    def new_project(self, show_info=True):
        """Новый проект: сначала спрашиваем, ГДЕ создать файл (как при
        типовом сохранении). Лог нового проекта - в папке проекта,
        создается сразу; существующий лог можно очистить."""
        path = filedialog.asksaveasfilename(
            title="Куда сохранить новый проект",
            defaultextension=".json",
            initialfile="проект.json",
            filetypes=[("Проект кодировщика", "*.json")],
            parent=self.root)
        if not path:
            return  # Отменили - старый проект остается в работе
        # V9 (правка 6.1 ANALIZ): создаем ПУСТОЙ проект, не подхватывая
        # старое содержимое файла. Раньше ProjectState(filepath=path)
        # грузил существующий файл, если он есть, и save() записывал
        # СТАРОЕ содержимое обратно - «Новый проект» над существующим
        # .json был фактически переоткрытием старого (старые счетчики,
        # дорожки, база). Оператор думал, что начал с чистого листа,
        # а карты уходили не с того номера. Теперь - чистые дефолты,
        # filepath присваивается ПОСЛЕ создания объекта, save() пишет
        # дефолты в выбранный файл.
        self.project = ProjectState(filepath=None)
        self.project.filepath = path
        self._sync_name_from_path()
        self.project.save()  # сразу создаем файл на диске
        # Лог следует за файлом проекта (вопрос об очистке - если лог уже есть)
        bind_log_to_project(path, ask_clear=True)
        # Запоминаем в истории последних проектов
        add_recent(path)
        # Окно журнала ЧИСТИМ при смене проекта: строки чужого проекта
        # не должны висеть над новым
        self.clear_log()
        self._fill_gui_from_project()
        self.update_title()
        if show_info:
            messagebox.showinfo("Новый проект", "Проект создан и сохранен:\n%s" % path, parent=self.root)

    def open_project(self):
        path = filedialog.askopenfilename(title="Открыть проект",
                                          filetypes=[("Проект", "*.json"), ("Все файлы", "*.*")])
        if not path:
            return
        # V11 (правка 6.3 ANALIZ): предупреждаем о битом проекте ДО
        # заполнения GUI. Раньше открытие из меню молчало: оператор
        # открывал битый .json, работал на дефолтах, следующий Save
        # затирал файл на диске. В start_window такое предупреждение
        # было, а тут - нет. Теперь - как в start_window.
        self.project = ProjectState(filepath=path)
        if not self.project.load_ok:
            messagebox.showwarning(
                "Проект",
                u"Файл проекта не прочитался:\n%s\n\n"
                u"Открыт проект с настройками ПО УМОЛЧАНИЮ.\n\n"
                u"НЕ сохраняйте проект, пока файл не разобран:\n"
                u"сохранение перезапишет его на диске." % path,
                parent=self.root)
        # Если в файле название стандартное — берем из имени файла
        if self.project.project_name in ("", "Новый проект", "Без имени"):
            self._sync_name_from_path()
        # Лог следует за файлом проекта: привязываем (файл лога создается
        # сразу), существующий лог можно очистить по вопросу оператора
        bind_log_to_project(path, ask_clear=True)
        # Запоминаем в истории последних проектов
        add_recent(path)
        # Окно журнала чистим при смене проекта
        self.clear_log()
        self._fill_gui_from_project()
        self.update_title()
        logger.log("Проект открыт: %s" % path)

    def save_project(self):
        """Сохраняет проект в текущий файл; если файла нет — действует как «Сохранить как»"""
        if not self.project:
            return
        # V14 (правка 1.4 ANALIZ, решение Б): если файл проекта не
        # прочитался (битый JSON), сохранять в него НЕЛЬЗЯ - затрём
        # оригинал дефолтами. Показываем то же предупреждение, что и
        # при открытии, и выходим без сохранения. Кто хочет сохранить
        # текущее состояние - пусть разберется с файлом вручную.
        if not self.project.load_ok:
            messagebox.showerror(
                "Проект",
                u"Файл проекта не прочитался при открытии.\n\n"
                u"Сохранение ЗАБЛОКИРОВАНО, чтобы не затереть\n"
                u"оригинал на диске дефолтными настройками.\n\n"
                u"Файл: %s" % (self.project.filepath or "—"),
                parent=self.root)
            return
        self.apply_settings_to_project()
        if not self.project.filepath:
            return self.save_project_as()
        self._sync_name_from_path()
        if self.project.save():
            self.update_title()
            logger.log("Проект сохранен: %s" % self.project.filepath)
        else:
            messagebox.showerror("Ошибка", "Не удалось сохранить проект.", parent=self.root)

    def save_project_as(self):
        """«Сохранить как» — всегда запрашивает новый путь и имя файла"""
        if not self.project:
            return
        # V14 (правка 1.4 ANALIZ, решение Б): при битом проекте
        # блокируем и «Сохранить как». Иначе оператор может выбрать
        # ТОТ ЖЕ битый файл и затереть его дефолтами. Если нужно
        # сохранить в НОВЫЙ файл - пусть сначала разберется со старым
        # (откроет другой проект или починит файл вручную).
        if not self.project.load_ok:
            messagebox.showerror(
                "Проект",
                u"Файл проекта не прочитался при открытии.\n\n"
                u"Сохранение ЗАБЛОКИРОВАНО.\n\n"
                u"Файл: %s" % (self.project.filepath or "—"),
                parent=self.root)
            return
        self.apply_settings_to_project()
        path = filedialog.asksaveasfilename(
            title="Сохранить проект как",
            defaultextension=".json",
            filetypes=[("Проект", "*.json")])
        if not path:
            return
        old_path = self.project.filepath
        self.project.filepath = path
        self._sync_name_from_path()
        if self.project.save():
            # «Сохранить как» в НОВУЮ папку: лог переезжает за файлом
            # проекта (без вопроса об очистке - тот же заказчик).
            if old_path != path:
                bind_log_to_project(path, ask_clear=False)
            # Запоминаем в истории последних проектов (новый путь)
            add_recent(path)
            self.update_title()
            logger.log("Проект сохранен: %s" % self.project.filepath)
        else:
            messagebox.showerror("Ошибка", "Не удалось сохранить проект.", parent=self.root)

    def _fill_gui_from_project(self):
        """Заполняет GUI из проекта (при открытии/создании)"""
        self.verify_var.set(bool(self.project.verify_after_write))
        # V23 (день 9): восстановить чекбокс подробного лога из проекта
        # и применить к логгеру сразу при загрузке.
        self.debug_log_var.set(bool(getattr(self.project, "debug_log", False)))
        logger.set_debug_enabled(self.debug_log_var.get())
        for t in (1, 2, 3):
            tv = self.track_vars[t]
            tdata = self.project.tracks[t]
            tv["enabled"].set(tdata["enabled"])
            src = tdata["source"]
            if isinstance(src, GlobalCounterSource):
                tv["type"].set("Счетчик")
                tv["prefix"].set(src.prefix)
                tv["start"].set(str(src.current))
                tv["digits"].set(str(src.digits))
                tv["suffix"].set(src.suffix)
            elif isinstance(src, DatabaseSource):
                # Тип «База»: колонка и префикс/суффикс дорожки
                tv["type"].set("База")
                tv["column"].set(str(src.column_index))
                tv["prefix"].set(src.prefix)
                tv["suffix"].set(src.suffix)
            else:
                tv["type"].set("Текст")
                tv["text"].set(src.text if isinstance(src, StaticSource) else "")
            self._on_track_type_changed(t)
        self._update_preview()

    def apply_settings_to_project(self):
        """Собирает проект из полей GUI (перед СТАРТ и сохранением)"""
        for t in (1, 2, 3):
            tv = self.track_vars[t]
            self.project.tracks[t]["enabled"] = bool(tv["enabled"].get())
            if tv["type"].get() == "Счетчик":
                start = self._to_int(tv["start"].get(), 1)
                digits = self._to_int(tv["digits"].get(), 9)
                old = self.project.tracks[t]["source"]
                if isinstance(old, GlobalCounterSource):
                    # Обновляем существующий счетчик: current не теряется
                    old.prefix = tv["prefix"].get()
                    old.suffix = tv["suffix"].get()
                    old.digits = digits
                    field_val = self._to_int(tv["start"].get(), old.current)
                    if field_val != old.current:
                        old.current = field_val
                else:
                    self.project.tracks[t]["source"] = GlobalCounterSource(
                        start=start, digits=digits,
                        prefix=tv["prefix"].get(), suffix=tv["suffix"].get())
            elif tv["type"].get() == "База":
                # Дорожка-база: общий store проекта + колонка дорожки
                col = self._to_int(tv["column"].get(), 0)
                self.project.tracks[t]["source"] = DatabaseSource(
                    store=self.project.db_store, column_index=col,
                    prefix=tv["prefix"].get(), suffix=tv["suffix"].get())
            else:
                self.project.tracks[t]["source"] = StaticSource(text=tv["text"].get())
        self.project.hico = bool(self.hico_var.get())
        self.project.max_retries = self._to_int(self.retries_var.get(), 3)
        self.project.verify_after_write = bool(self.verify_var.get())
        # V23 (день 9): сохранить флаг подробного лога в проект (JSON)
        self.project.debug_log = bool(self.debug_log_var.get())

    def update_title(self):
        name = self.project.project_name if self.project else "Новый проект"
        self.header_label.config(text="ПРОЕКТ: %s" % name)

    # ========================================================
    # ПОДКЛЮЧЕНИЕ / ЗАПУСК / СТОП
    # ========================================================
    def toggle_connect(self):
        if self.driver is None:
            messagebox.showerror("Ошибка", "Библиотека pyusb не установлена.\nУстановите: pip install pyusb libusb_package", parent=self.root)
            return
        if self.connected:
            self.driver.disconnect()
            self.connected = False
            logger.log("Отключено из GUI")
        else:
            self.connected = self.driver.connect()
        self._sync_button_states()

    def start_batch(self):
        if not self.connected:
            messagebox.showwarning("Нет подключения", "Сначала подключите принтер.", parent=self.root)
            return
        # V10 (правка 6.2 ANALIZ): пока идет чтение дорожки - серию
        # не запускаем. Иначе два потока полезут в один USB.
        if self.read_busy.is_set():
            messagebox.showwarning("Идёт чтение",
                                   "Дождитесь окончания чтения дорожки.",
                                   parent=self.root)
            return
        self.apply_settings_to_project()
        # Проверка базы ДО запуска серии. Конец базы - СТАРТ не
        # выполняется с сообщением; авария (не загружена/пустая ячейка) -
        # сообщение об ошибке.
        for t in (1, 2, 3):
            src = self.project.tracks[t]["source"]
            if isinstance(src, DatabaseSource) and self.project.tracks[t]["enabled"]:
                status, msg = src.check_ready()
                if status == "end":
                    messagebox.showinfo("База кончилась", msg, parent=self.root)
                    return
                if status == "empty":
                    messagebox.showerror("Ошибка базы", msg, parent=self.root)
                    return
        # ВАЖНО: передаем источники дорожек в энкодер.
        # Без этого у CardEncoder.track_sources пусто - он пишет «нет данных»
        for t in (1, 2, 3):
            self.encoder.set_track_source(t, self.project.tracks[t]["source"])
        # Сверка Smr: значение чекбокса -> проект (сохраняется с проектом)
        self.encoder.set_verify(self.project.verify_after_write)
        count = self._to_int(self.count_var.get(), 1)
        self.ok_count = 0
        self.err_count = 0
        self._update_stats()
        self.stop_flag.clear()
        self.worker = threading.Thread(target=self._worker_run, args=(count,))
        self.worker.daemon = True
        self.worker.start()
        # СТОП: включаем сразу после запуска серии (и гасим СТАРТ -
        # второй рабочий поток поверх первого невозможен)
        self._sync_button_states()

    def stop_batch(self):
        self.stop_flag.set()
        self.put_message(("event", "Останавливаем после текущей карты...", 0.0))

    def read_track_dialog(self):
        if not self.connected:
            return
        # V10 (правка 6.2 ANALIZ): защита от USB-гонок. Пока идет
        # чтение - не пускаем ни второе чтение, ни запуск серии
        # (start_batch проверяет read_busy сам). СТАРТ тоже погашен
        # через _sync_button_states ниже.
        if self.read_busy.is_set():
            return
        if self.worker is not None and self.worker.is_alive():
            return
        track = simpledialog.askinteger("Чтение дорожки", "Номер дорожки (1-3):",
                                        parent=self.root, minvalue=1, maxvalue=3)
        if track:
            # Флаг выставляем ДО запуска потока - чтобы кнопки успели
            # погаснуть раньше, чем поток начнет работу
            self.read_busy.set()
            self._sync_button_states()
            threading.Thread(target=self._worker_read, args=(track,), daemon=True).start()

    # --------------------------------------------------------
    # Рабочие потоки.
    # ПРАВИЛО V7: из рабочего потока НЕЛЬЗЯ трогать Tk-виджеты.
    # Любое обновление интерфейса - ТОЛЬКО через put_message.
    # --------------------------------------------------------
    def _current_card_num(self):
        """Значение, которое пойдет на карту (первый включенный источник).
        НЕ трогает Tk - безопасно вызывать из рабочего потока."""
        for t in (1, 2, 3):
            if self.project.tracks[t]["enabled"]:
                src = self.project.tracks[t]["source"]
                if isinstance(src, GlobalCounterSource):
                    return src.get_value()
                if isinstance(src, DatabaseSource):
                    # Плашка показывает итоговую строку базы
                    # (префикс + ячейка текущей строки + суффикс)
                    val = src.get_value()
                    if val:
                        return val
                    if src.store is not None and not src.store.load_error and src.store.exhausted:
                        return "(база кончилась)"
                    return "(колонка пустая)" if src.store is not None else "(база не загружена)"
        return ""

    def _worker_run(self, count):
        try:
            for i in range(count):
                if self.stop_flag.is_set():
                    break
                # Показываем значение ПЕРЕД записью
                self.put_message(("card", self._current_card_num()))
                enabled = [t for t in (1, 2, 3) if self.project.tracks[t]["enabled"]]
                if not enabled:
                    self.put_message(("event", "Ошибка: не включена ни одна дорожка!", 0.0))
                    break
                res = self.encoder.encode_card(
                    enabled_tracks=enabled,
                    hico=self.project.hico,
                    max_retries=self.project.max_retries,
                    on_event=self.on_encoder_event,
                    ask_decision=self.bridge.ask,
                    should_stop=lambda: self.stop_flag.is_set())
                if res.get("success"):
                    self.ok_count += 1
                    # Обновляем поля «Старт» и предпросмотр из актуального
                    # счетчика/строки базы
                    self.put_message(("refresh_counters", None))
                    # Автосохранение: последний номер/строка не теряются
                    self.put_message(("autosave", None))
                elif res.get("reason") == "DB_END":
                    # База кончилась - ЧИСТОЕ завершение серии,
                    # не авария и не отказ оператора
                    self.put_message(("event", "База кончилась. Серия завершена.", 1.0))
                    break
                elif res.get("reason") == "DB_EMPTY":
                    # Авария базы (не загружена / пустая ячейка) - серия
                    # останавливается; в «Ошибки» не считаем: карта не
                    # тратилась (проверка ДО захвата)
                    break
                elif res.get("reason") in ("STOPPED", "CANCELLED"):
                    # Отказ оператора («Нет» в диалоге или нет ответа за
                    # 5 минут) и кнопка СТОП завершают серию целиком.
                    # В «Ошибки» не считаем - это не сбой карты.
                    if res.get("reason") == "CANCELLED":
                        self.put_message(("event", "Задание отменено оператором.", 0.0))
                    break
                elif res.get("reason") == "EJECT_FAIL":
                    # V8 (правка 2.1 ANALIZ): карта записана, но не вышла -
                    # счетчик НЕ сдвинут (энкодер не инкрементировал).
                    # Карта внутри принтера, продолжать нельзя: серия
                    # останавливается, ошибка засчитывается. Оператор
                    # разберется вручную и запустит серию снова - счетчик
                    # продолжит с того же номера (не потерян).
                    self.err_count += 1
                    self.put_message(("event",
                                      "Карта не выброшена. Серия остановлена.",
                                      0.0))
                    break
                else:
                    self.err_count += 1
                # V7: статистику обновляет ТОЛЬКО главный поток.
                # Прямой вызов Tk-виджетов из рабочего потока подвешивал
                # главный цикл (косяк 21.11: зависание после карты,
                # журнал замирал вместе с ним)
                self.put_message(("stats", None))
                time.sleep(0.5)
        except Exception as e:
            logger.log("Ошибка рабочего потока: %s" % str(e), "ERROR")
        finally:
            self.put_message(("event", "Готов к работе", 0.0))
            self.put_message(("stats", None))
            self.put_message(("done", None))

    def _worker_read(self, track_num):
        # Чтение дорожки через cmd_read (правило смены потока)
        try:
            ok, resp, elapsed = self.driver.cmd_read(track_num)
            self.put_message(("read", (ok, resp)))
        except Exception as e:
            self.put_message(("read", (False, str(e))))

    def on_encoder_event(self, msg, prog):
        self.put_message(("event", msg, prog))

    def put_message(self, msg):
        self.queue.put(msg)

    # --------------------------------------------------------
    # Обработка очереди (главный поток)
    # --------------------------------------------------------
    def process_queue(self):
        """Разбирает очередь. Каждое сообщение — в своем try/except:
        одна ошибка не убивает обработку остальных сообщений и цикл."""
        try:
            while True:
                msg = self.queue.get_nowait()
                try:
                    self._dispatch_message(msg)
                except Exception:
                    # Не даем одной ошибке убить весь цикл очереди
                    import traceback
                    traceback.print_exc()
        except queue.Empty:
            pass
        # Перепланировка ВСЕГДА — даже после ошибки выше
        self.root.after(100, self.process_queue)

    def _dispatch_message(self, msg):
        """Обрабатывает одно сообщение из очереди"""
        kind = msg[0]
        if kind == "log":
            self._append_log(msg[1], msg[2])
        elif kind == "event":
            self.status_var.set(msg[1])
            self.status_bar.config(text=msg[1])
            self.progress["value"] = float(msg[2]) * 100.0
        elif kind == "card":
            self.card_label.config(text=msg[1] if msg[1] else "—")
        elif kind == "refresh_counters":
            # Актуализируем отображение (поле «Старт» + предпросмотр
            # + плашка «Кодируется» - показываем следующее значение)
            self._sync_counter_display()
        elif kind == "autosave":
            # Тихое сохранение проекта (актуальный счетчик/строка)
            self._autosave()
        elif kind == "stats":
            # Счетчики сессии - только в главном потоке (V7)
            self._update_stats()
        elif kind == "dialog":
            self._handle_dialog(msg[1], msg[2])
        elif kind == "done":
            self._on_worker_done()
        elif kind == "read":
            self._show_read_result(msg[1])

    def _append_log(self, line, level):
        """Добавляет строку в журнал с цветом по уровню.
        Облегченный журнал: DEBUG-строки (смена потока, пульсы, фон
        потока) в окне НЕ показываем - они пишутся только в файл лога.
        В окне остается суть: захват/запись/проверка, счетчики, ошибки."""
        if level == "DEBUG":
            return
        try:
            self.log_text.configure(state=tk.NORMAL)
            self.log_text.insert(tk.END, line + "\n", level if level in ("ERROR", "WARN", "INFO") else "INFO")
            # Ограничение: не более 500 строк (старые удаляем)
            if int(self.log_text.index("end-1c").split(".")[0]) > 500:
                self.log_text.delete("1.0", "2.0")
            self.log_text.see(tk.END)
        finally:
            self.log_text.configure(state=tk.DISABLED)

    def clear_log(self):
        """Очистить журнал на экране (файл лога не трогаем)"""
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def open_log(self):
        """Открыть файл лога ПРОЕКТА (.txt) программой по умолчанию"""
        if logger.filename and os.path.exists(logger.filename):
            os.startfile(logger.filename)
        else:
            messagebox.showinfo("Лог", "Файл лога еще не создан:\n%s"
                                % logger.filename, parent=self.root)

    def _autosave(self):
        """Тихое сохранение проекта - чтобы последний номер счетчика
        и позиция строки базы не терялись. Без диалогов и без сообщений."""
        if self.project and self.project.filepath:
            try:
                self.project.save()
            except Exception:
                pass

    # ========================================================
    # ДИАЛОГИ ОПЕРАТОРА (собственные окна, крупный шрифт)
    # ========================================================
    def _ask_operator(self, title, body):
        """Собственное окно диалога оператора ВМЕСТО messagebox.
        messagebox показывает окно системным шрифтом (~9-10 pt), его
        менять нельзя. Здесь шрифты крупнее: заголовок 22 bold, текст 20,
        кнопки 18 bold. Возвращает True («Да») / False («Нет», включая
        закрытие окна крестом и Escape). Работает ТОЛЬКО в главном потоке."""
        C = self.colors
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=C.get("Фон окна"))
        win.resizable(False, False)
        win.transient(self.root)
        answer = {"val": False}  # закрытие окна/Escape = «Нет»

        def _done(val):
            answer["val"] = val
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()

        def _yes(event=None):
            _done(True)

        def _no(event=None):
            _done(False)

        def _closed():
            _done(False)

        # Шапка окна - красной плашкой (авария = цвет «Кнопка Отмена»)
        tk.Label(win, text=title, font=("Segoe UI", 22, "bold"),
                 bg=C.get("Кнопка Отмена"), fg="white",
                 padx=24, pady=10).pack(fill=tk.X)
        # Текст инструкции - 20 pt: крупнее системного messagebox
        tk.Label(win, text=body, font=("Segoe UI", 20), justify=tk.LEFT,
                 bg=C.get("Фон окна"), fg=C.get("Текст в полях"),
                 padx=28, pady=18).pack(fill=tk.BOTH)
        # Кнопки - 18 bold, крупная зона нажатия
        btn_row = tk.Frame(win, bg=C.get("Фон окна"))
        btn_row.pack(fill=tk.X, padx=24, pady=(0, 20))
        tk.Button(btn_row, text="ДА", command=_yes,
                  font=("Segoe UI", 18, "bold"), bg=C.get("Кнопка ОК"), fg="white",
                  padx=30, pady=12, cursor="hand2").pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 10))
        tk.Button(btn_row, text="НЕТ", command=_no,
                  font=("Segoe UI", 18, "bold"), bg=C.get("Кнопка Отмена"), fg="white",
                  padx=30, pady=12, cursor="hand2").pack(side=tk.LEFT, expand=True, fill=tk.X)
        win.protocol("WM_DELETE_WINDOW", _closed)
        win.bind("<Return>", _yes)   # Enter = Да
        win.bind("<Escape>", _no)    # Esc = Нет
        # По центру главного окна
        win.update_idletasks()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        rw, rh = self.root.winfo_width(), self.root.winfo_height()
        ww, wh = win.winfo_width(), win.winfo_height()
        win.geometry("+%d+%d" % (rx + max(0, (rw - ww) // 2),
                                 ry + max(0, (rh - wh) // 2)))
        win.grab_set()
        win.focus_set()
        self.root.wait_window(win)
        return answer["val"]

    def _handle_dialog(self, qtype, bridge):
        """Диалоги показывает ТОЛЬКО главный поток. Ответ уходит в рабочий поток.
        НОВАЯ ЛОГИКА ОПЕРАТОРА (схема, подтверждена стендом):
        Rst убран, ошибку снимает КНОПКА НА ПАНЕЛИ принтера.
          feeder    (ТИП 1, Л2)    - ошибка захвата/пустой лоток.
          magn      (ТИП 2, Л1+Л2) - ошибка кодирования, принтер сам
                                      перекодирует карту.
          exhausted - авто-повторы исчерпаны (SEND_FAIL/сверка):
                      писать ту же карту снова или выбросить.
        Ответы: "retry" / "cancel" (как ждет card_encoder)."""
        if qtype == "feeder":
            ans = self._ask_operator(
                "ОШИБКА ЗАХВАТА (Л2)",
                "ОБЯЗАТЕЛЬНЫЕ ручные действия:\n\n"
                "1. Нажмите кнопку на панели принтера —\n"
                "ошибка снимется, принтер готов к работе.\n\n"
                "«Да» — повторный захват ТОЙ ЖЕ карты.\n"
                "«Нет» — остановить серию.")
        elif qtype == "magn":
            ans = self._ask_operator(
                "ОШИБКА КОДИРОВАНИЯ (Л1+Л2)",
                "ОБЯЗАТЕЛЬНЫЕ ручные действия:\n\n"
                "1. Переложите карту из выходного лотка в приемный\n"
                "(готовые карты не должны смешаться с перекодируемой).\n"
                "2. Нажмите кнопку на панели принтера — принтер сам\n"
                "заберет карту внутрь и заново ее закодирует.\n"
                "3. Дождитесь окончания перекодировки (лампы погаснут).\n\n"
                "«Да» — продолжить (проверим чтением).\n"
                "«Нет» — остановить серию.")
        elif qtype == "exhausted":
            ans = self._ask_operator(
                "ПОВТОРЫ ИСЧЕРПАНЫ",
                "Запись не удалась несколько раз подряд.\n\n"
                "«Да» — писать ту же карту снова\n"
                "(счетчик попыток сбросится).\n"
                "«Нет» — выбросить карту и остановить серию.")
        else:
            ans = False
        bridge.set_answer("retry" if ans else "cancel")

    def _show_read_result(self, pair):
        ok, resp = pair
        # V10 (правка 6.2 ANALIZ): результат чтения пришел - снимаем
        # флаг «идет чтение» и возвращаем кнопки в рабочее состояние.
        # Делаем это в ГЛАВНОМ потоке (тут и есть главный поток -
        # сообщение пришло через очередь), до показа messagebox.
        self.read_busy.clear()
        self._sync_button_states()
        if ok and resp:
            messagebox.showinfo("Чтение дорожки", "Данные: %s" % resp, parent=self.root)
        else:
            messagebox.showerror("Чтение дорожки", "Не удалось прочитать: %s" % (resp or "нет ответа"), parent=self.root)

    def _on_worker_done(self):
        self.worker = None
        self.stop_flag.clear()
        self._sync_button_states()
        # Финальное сохранение после конца серии
        self._autosave()

    def _sync_button_states(self):
        busy = self.worker is not None and self.worker.is_alive()
        # V13 (правка 2.3 ANALIZ): «идет чтение» учитывается для СТАРТ
        # и ЧТЕНИЯ, но НЕ для кнопки подключения. Решение оператора:
        # если чтение зависло (USB молчит всю стенку 10 сек), он должен
        # иметь возможность нажать «Отключить» и выйти. При отключении
        # посреди нормального чтения оно просто упадет с ошибкой - это
        # осознанное действие оператора.
        read_busy = self.read_busy.is_set()
        self.btn_start.config(state=(tk.DISABLED if (busy or read_busy or not self.connected) else tk.NORMAL))
        self.btn_stop.config(state=(tk.NORMAL if busy else tk.DISABLED))
        self.btn_read.config(state=(tk.NORMAL if (self.connected and not busy and not read_busy) else tk.DISABLED))
        self.btn_connect.config(
            text=("ОТКЛЮЧИТЬ" if self.connected else "ПОДКЛЮЧИТЬ"),
            bg=(self.colors.get("Кнопка Отмена") if self.connected else self.colors.get("Кнопка Выбрать")))
        # V15 (правка 1.5 ANALIZ, решение Б): во время серии гасим
        # пункты меню «Новый/Открыть/Сохранить/Сохранить как». «Выход»
        # (индекс 5, после разделителя) оставляем активным - оператор
        # должен иметь возможность закрыть программу (on_close сам
        # спросит подтверждение, если серия идёт).
        # Индексы: 0=Новый, 1=Открыть, 2=Сохранить, 3=Сохранить как,
        # 4=разделитель, 5=Выход.
        menu_state = tk.DISABLED if busy else tk.NORMAL
        try:
            self.file_menu.entryconfig(0, state=menu_state)
            self.file_menu.entryconfig(1, state=menu_state)
            self.file_menu.entryconfig(2, state=menu_state)
            self.file_menu.entryconfig(3, state=menu_state)
        except Exception:
            pass

    def _update_stats(self):
        self.lbl_total.config(text=str(self.ok_count + self.err_count))
        self.lbl_ok.config(text=str(self.ok_count))
        self.lbl_err.config(text=str(self.err_count))

    def _on_debug_toggle(self):
        """V23 (день 9): включение/выключение подробного лога.
        Если включён — DEBUG-строки пишутся в <лог>_отладка.txt
        рядом с операторским логом. Если выключен — только
        INFO/WARN/ERROR в операторский лог. Применяется сразу."""
        enabled = bool(self.debug_log_var.get())
        logger.set_debug_enabled(enabled)
        if enabled and logger.debug_filename:
            logger.log("Подробный лог ВКЛЮЧЁН: %s" % logger.debug_filename)
        else:
            logger.log("Подробный лог выключен.")

    def _sync_counter_display(self):
        """Показывает актуальное значение счетчика/строки базы в полях GUI.
        Обновляет «Старт», предпросмотр и плашку «Кодируется»."""
        for t in (1, 2, 3):
            src = self.project.tracks[t]["source"]
            tv = self.track_vars.get(t)
            # Обновляем поле «Старт» только там, где дорожка — счетчик
            if isinstance(src, GlobalCounterSource) and tv and tv["type"].get() == "Счетчик":
                tv["start"].set(str(src.current))
        self._update_preview()
        # Плашка «Кодируется»: показываем следующее значение
        self.card_label.config(text=self._current_card_num() or "—")

    def on_close(self):
        """Закрытие окна: сохраняем последний номер счетчика / строку базы."""
        self._autosave()
        self.root.destroy()

# === ЗАПУСК (с полным стеком ошибок для отладки) ===
# Сначала окно «Начало»: Новое / Открыть. Без выбора — выход.
if __name__ == "__main__":
    import traceback
    try:
        root = tk.Tk()
        project = choose_project(root)
        if project is None:
            # Оператор закрыл стартовое окно или нажал Выход
            root.destroy()
        else:
            app = ChicaApp(root, project)
            root.mainloop()
    except Exception as e:
        # Печатаем ПОЛНЫЙ стек: файл, строку, метод — а не одно слово
        traceback.print_exc()
        try:
            input("Нажмите Enter для выхода...")
        except Exception:
            pass

# === EOF: gui_app.py | V23 ===