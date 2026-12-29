# -*- coding: utf-8 -*-
# start_window.py — стартовое окно «Начало» (Новое / Открыть / Выход)
# + привязка лога к проекту. Лог одного заказчика: лог_<имя файла
# проекта>.txt в той же папке, что и файл проекта. Создается СРАЗУ.
#
# V2 (заход СТОП/журнал/ротация): если открытый файл проекта НЕ
# прочитался (битый JSON, чужой формат) - проект молча работает на
# дефолтах. Раньше оператор об этом не знал: первое сохранение
# перезаписало бы файл на диске дефолтами, настройки потеряны.
# Теперь до возврата в главное окно показываем предупреждение.
import os
import tkinter as tk
from tkinter import messagebox, filedialog, ttk
from state import ProjectState
from logger import logger
# Список последних открытых проектов (окно «Начало»)
from recent_projects import load_recent, add_recent, remove_recent


class StartWindow(object):
    """Окно «Начало»: Новый проект / Открыть / Последние проекты.
    Дизайн — по образцу generate_confirm_dialog.py (Генератор v22.0):
    сетка «лейбл — поле», заголовок тёмной плашкой. Последние проекты
    — прокручиваемый список (Canvas), до 20 записей.
    «Открыть» в строке — открыть проект; «Папка» — показать папку."""

    def __init__(self, root):
        self.choice = None  # None / ("new", path) / ("open", path)
        self.win = tk.Toplevel(root)
        self.win.title("Начало")
        self.win.geometry("760x720")
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self._on_close)

        C = {
            "header": "#004000",
            "bg": "#f0f0f0",
            "new": "#6e6e6e",
            "open": "#006a35",
            "exit": "#971309",
            "text": "#333",
            "name": "#333",
            "path": "#535353",
            "sep": "#d0d0d0",
        }
        self.C = C
        self.win.configure(bg=C["bg"])

        # Шапка
        tk.Label(self.win, text="КОДИРОВЩИК MATICA CHICA",
                 font=("Segoe UI", 14, "bold"),
                 bg=C["header"], fg="white", pady=10).pack(fill=tk.X)

        # Блок «Новый проект»
        new_frame = tk.Frame(self.win, bg=C["bg"])
        new_frame.pack(fill=tk.X, padx=15, pady=(15, 5))
        tk.Button(new_frame, text="Новый проект...", command=self._new,
                  font=("Segoe UI", 14, "bold"), bg=C["new"], fg="white",
                  pady=8, cursor="hand2").pack(fill=tk.X)

        # Блок «Открыть»
        open_frame = tk.LabelFrame(self.win, text="Открыть проект",
                                   font=("Segoe UI", 12, "bold"),
                                   bg=C["bg"], fg=C["text"], padx=8, pady=8)
        open_frame.pack(fill=tk.X, padx=15, pady=5)
        tk.Button(open_frame, text="Открыть проект...", command=self._open,
                  font=("Segoe UI", 14, "bold"), bg=C["open"], fg="white",
                  pady=8, cursor="hand2").pack(fill=tk.X)

        # Блок «Последние проекты» — Canvas со скроллом
        recent_frame = tk.LabelFrame(self.win, text="Последние проекты",
                                     font=("Segoe UI", 12, "bold"),
                                     bg=C["bg"], fg=C["text"], padx=8, pady=8)
        recent_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=5)

        canvas = tk.Canvas(recent_frame, bg="white", highlightthickness=0)
        vsb = ttk.Scrollbar(recent_frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        inner = tk.Frame(canvas, bg="white")
        canvas.create_window((0, 0), window=inner, anchor="nw", width=680)
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        self.inner = inner

        self._refresh_recent_list()

        # Кнопка «Выход»
        exit_frame = tk.Frame(self.win, bg=C["bg"])
        exit_frame.pack(fill=tk.X, padx=15, pady=(5, 15))
        tk.Button(exit_frame, text="Выход", command=self._on_close,
                  font=("Segoe UI", 14, "bold"), bg=C["exit"], fg="white",
                  pady=8, cursor="hand2").pack(fill=tk.X)

        # Модальность + центрирование
        root.withdraw()
        self.win.grab_set()
        self.win.focus_set()
        self.win.update_idletasks()
        w = self.win.winfo_width()
        h = self.win.winfo_height()
        if w < 500:
            w = 760
            self.win.geometry("760x720")
            self.win.update_idletasks()
            h = self.win.winfo_height()
        x = (self.win.winfo_screenwidth() // 2) - (w // 2)
        y = (self.win.winfo_screenheight() // 2) - (h // 2)
        self.win.geometry("+%d+%d" % (x, y))

    def _short_path(self, p, maxlen=60):
        """Путь для показа: длинный обрезаем с «...» в начале."""
        if not p:
            return ""
        if len(p) <= maxlen:
            return p
        return "..." + p[-(maxlen - 3):]

    def _refresh_recent_list(self):
        """Перестраивает список последних (после удаления или старта)."""
        for w in self.inner.winfo_children():
            w.destroy()
        items = load_recent()
        if not items:
            tk.Label(self.inner, text="Нет недавних проектов",
                     font=("Segoe UI", 12), bg="white",
                     fg="#a0a0a0").pack(pady=20)
            return
        for i, it in enumerate(items):
            self._build_recent_row(it["path"], it["name"])
            if i < len(items) - 1:
                tk.Frame(self.inner, bg=self.C["sep"],
                         height=1).pack(fill=tk.X, padx=4)

    def _build_recent_row(self, path, name):
        C = self.C
        row = tk.Frame(self.inner, bg="white")
        row.pack(fill=tk.X, pady=3, padx=4)

        # 0 — имя проекта
        tk.Label(row, text=name, font=("Segoe UI", 11, "bold"),
                 bg="white", fg=C["name"], width=18,
                 anchor="w").pack(side=tk.LEFT, padx=(4, 10))
        # 1 — путь (растянется)
        tk.Label(row, text=self._short_path(path),
                 font=("Segoe UI", 10), bg="white", fg=C["path"],
                 anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True,
                                   padx=(0, 10))
        # 3 — кнопка «Папка»
        tk.Button(row, text="Папка", command=lambda p=path: self._open_folder(p),
                  font=("Segoe UI", 10, "bold"), bg="#6e6e6e", fg="white",
                  padx=8, pady=2, cursor="hand2").pack(side=tk.RIGHT)
        # 2 — кнопка «Открыть»
        tk.Button(row, text="Открыть", command=lambda p=path: self._open_recent(p),
                  font=("Segoe UI", 10, "bold"), bg="#006a35", fg="white",
                  padx=8, pady=2, cursor="hand2").pack(side=tk.RIGHT, padx=(0, 6))

    def _open_recent(self, path):
        if not os.path.exists(path):
            messagebox.showwarning(
                "Проект",
                u"Файл не найден:\n%s\n\nЗапись удалена из списка." % path,
                parent=self.win)
            remove_recent(path)
            self._refresh_recent_list()
            return
        self.choice = ("open", path)
        self.win.destroy()

    def _open_folder(self, path):
        folder = os.path.dirname(path)
        if folder and os.path.isdir(folder):
            try:
                os.startfile(folder)
            except Exception as e:
                messagebox.showinfo("Проект",
                                    u"Не удалось открыть папку:\n%s" % e,
                                    parent=self.win)
        else:
            messagebox.showinfo("Проект",
                                u"Папка не найдена:\n%s" % folder,
                                parent=self.win)

    def _new(self):
        path = filedialog.asksaveasfilename(
            title="Куда сохранить новый проект",
            defaultextension=".json",
            initialfile="проект.json",
            filetypes=[("Проект кодировщика", "*.json")])
        if path:
            self.choice = ("new", path)
            self.win.destroy()

    def _open(self):
        path = filedialog.askopenfilename(
            title="Открыть проект",
            filetypes=[("Проект кодировщика", "*.json")])
        if path:
            self.choice = ("open", path)
            self.win.destroy()

    def _on_close(self):
        self.choice = None
        self.win.destroy()


def make_log_path(project_path):
    """Лог: та же папка, что у файла проекта, имя лог_<имя>.txt.
    Имя берем из ФАЙЛА проекта (01.json -> лог_01.txt), а не из поля
    'Название' - так лог всегда однозначно привязан к файлу."""
    folder = os.path.dirname(project_path)
    base = os.path.splitext(os.path.basename(project_path))[0]
    safe = "".join(c for c in base if c not in '\\/:*?"<>|').strip()
    if not safe:
        safe = "проект"
    return os.path.join(folder, u"лог_%s.txt" % safe)


def make_debug_log_path(project_path):
    """V6 (день 9): путь к отладочному логу. Рядом с операторским:
    лог_2000-B.txt -> лог_2000-B_отладка.txt."""
    p = make_log_path(project_path)
    base, ext = os.path.splitext(p)
    return base + "_отладка" + ext


def bind_log_to_project(project_path, ask_clear=True):
    """Привязать лог к проекту. Файл создается СРАЗУ (заголовок сессии).
    Если файл уже есть и ask_clear - вопрос «Очистить прошлый лог?»:
    «Да» обнуляет ОБА файла (операторский и отладочный), «Нет» -
    дописывает сессию в конец.
    V6 (день 9): чистим и отладочный лог. Временная установка
    logger.debug_filename до clear_file нужна потому, что attach()
    (который устанавливает debug_filename) вызывается ПОСЛЕ."""
    path = make_log_path(project_path)
    debug_path = make_debug_log_path(project_path)
    if ask_clear:
        any_exists = os.path.exists(path) or os.path.exists(debug_path)
        if any_exists:
            if messagebox.askyesno("Лог", u"Очистить прошлый лог?\n\n%s" % path):
                # Подменяем debug_filename, чтобы clear_file почистил и его
                old_debug = logger.debug_filename
                logger.debug_filename = debug_path
                logger.clear_file(path)
                logger.debug_filename = old_debug
    logger.attach(path, os.path.basename(project_path))


def choose_project(root):
    """Показывает окно «Начало». Возвращает готовый ProjectState или None
    (оператор нажал Выход/закрыл окно - программа завершается)."""
    sw = StartWindow(root)
    root.wait_window(sw.win)
    if sw.choice is None:
        return None
    mode, path = sw.choice
    # СНАЧАЛА лог: если загрузка упадет, ошибка попадет в файл лога,
    # а не только в невидимую консоль
    bind_log_to_project(path, ask_clear=True)
    # V3 (правка 8.2 ANALIZ): для режима «new» создаем ПУСТОЙ проект,
    # не подхватывая старое содержимое существующего файла. Раньше
    # ProjectState(filepath=path) грузил файл, если он есть, и save()
    # записывал СТАРОЕ содержимое обратно - «Новое» над существующим
    # .json было фактически переоткрытием старого (старые счетчики,
    # дорожки, база).
    if mode == "new":
        project = ProjectState(filepath=None)
        project.filepath = path
        project.save()  # сразу создаем файл проекта на диске
    else:
        project = ProjectState(filepath=path)
        if not project.load_ok:
            # Файл проекта не прочитался (state.load вернул False и уже
            # написал ошибку в журнал красным). Проект работает на ДЕФОЛТАХ.
            # Предупреждаем ДО возврата в главное окно: если оператор не
            # знает о проблеме и сохранит - файл на диске перезапишется
            # дефолтами, старые настройки потеряются безвозвратно (V2).
            messagebox.showwarning(
                u"Проект",
                u"Файл проекта не прочитался:\n%s\n\n"
                u"Открыт проект с настройками ПО УМОЛЧАНИЮ.\n\n"
                u"НЕ сохраняйте проект, пока файл не разобран:\n"
                u"сохранение перезапишет его на диске." % path)
    # Запоминаем в списке последних (LRU, до 20) — и для open, и для new
    add_recent(path)
    root.deiconify()  # возвращаем главное окно
    return project

# === EOF: start_window.py | V6 ===