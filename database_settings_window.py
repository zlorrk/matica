# -*- coding: utf-8 -*-
# ============================================================
# database_settings_window.py — окно «База данных».
# Вынесено из gui_app.py (рефакторинг V22, день 9).
# Адаптация RecognitionModule из Генератора v22.0:
#  - источник: файл или вставленный список;
#  - разделитель по первой строке (';' -> таб -> запятая);
#  - заголовки, предпросмотр (Treeview), Ctrl+C;
#  - окно настраивает ТОЛЬКО дорожку, из которой открыто;
#  - «Готово» на том же файле НЕ сбрасывает позицию строки;
#  - после «Готово» новый store привязывается ко ВСЕМ дорожкам.
# ============================================================
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from data_sources import DatabaseStore, DatabaseSource, bind_database_store


class DatabaseSettingsWindow(object):
    """Окно «База данных» (адаптация RecognitionModule из Генератора
    v22.0). Источник: файл (окно выбора открывается в папке проекта)
    или вставленный список (сохраняется как файл рядом с проектом).
    Разделитель определяется сам по первой строке. Предпросмотр -
    Treeview: выделение строк мышью, Ctrl+C копирует в буфер.
    Окно настраивает ТОЛЬКО дорожку, из которой открыто (track_num):
    одна строка «Дорожка N» с колонкой и префиксом/суффиксом.
    Повторное «Готово» на том же файле НЕ сбрасывает позицию строки."""

    def __init__(self, app, track_num):
        self.app = app
        self.track_num = track_num   # окно настраивает ТОЛЬКО эту дорожку
        C = app.colors
        self.win = tk.Toplevel(app.root)
        self.win.title("База данных")
        self.win.configure(bg=C.get("Фон окна"))
        self.win.transient(app.root)
        self.win.geometry("900x780")

        self.asg_vars = {}
        self.asg_combos = {}
        self.asg_previews = {}

        store = app.project.db_store
        self.mode_var = tk.StringVar(value="file")
        self.file_var = tk.StringVar(value=(store.filepath if store else ""))
        self.header_var = tk.BooleanVar(value=(store.has_header if store else False))
        self.info_var = tk.StringVar(value=(store.describe() if store
                                            else "база не загружена"))
        self.col_names = []

        # --- Источник данных ---
        src_frame = tk.LabelFrame(self.win, text="Источник данных",
                                  font=("Segoe UI", 14, "bold"),
                                  bg=C.get("Фон окна"), fg=C.get("Текст в полях"))
        src_frame.pack(fill=tk.X, padx=12, pady=(10, 5))
        row1 = tk.Frame(src_frame, bg=C.get("Фон окна"))
        row1.pack(fill=tk.X, pady=2)
        tk.Radiobutton(row1, text="Из файла", variable=self.mode_var, value="file",
                       font=("Segoe UI", 13), bg=C.get("Фон окна"),
                       command=self._on_mode).pack(side=tk.LEFT)
        self.file_entry = tk.Entry(row1, textvariable=self.file_var,
                                   font=("Segoe UI", 12), bg="white")
        self.file_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        tk.Button(row1, text="Выбрать", command=self._pick_file,
                  font=("Segoe UI", 12, "bold"), bg=C.get("Кнопка Выбрать"),
                  fg="white", padx=12, pady=3, cursor="hand2").pack(side=tk.LEFT)
        row2 = tk.Frame(src_frame, bg=C.get("Фон окна"))
        row2.pack(fill=tk.X, pady=2)
        tk.Radiobutton(row2, text="Вставить список", variable=self.mode_var, value="paste",
                       font=("Segoe UI", 13), bg=C.get("Фон окна"),
                       command=self._on_mode).pack(side=tk.LEFT)
        self.paste_frame = tk.Frame(src_frame, bg=C.get("Фон окна"))
        self.paste_text = tk.Text(self.paste_frame, height=4,
                                  font=("Consolas", 12), bg="white", wrap=tk.NONE)
        self.paste_text.pack(fill=tk.X)
        # Text не имеет textvariable-трейса: обновляем предпросмотр
        # по вводу/вставке с клавиатуры
        self.paste_text.bind("<KeyRelease>", self._refresh_preview)
        tk.Label(src_frame, textvariable=self.info_var, font=("Segoe UI", 12),
                 bg=C.get("Фон окна"), fg=C.get("Предпросмотр")).pack(fill=tk.X, pady=2)
        tk.Checkbutton(src_frame, text="Первая строка - заголовки",
                       variable=self.header_var, font=("Segoe UI", 13),
                       bg=C.get("Фон окна"),
                       command=self._refresh_preview).pack(anchor="w")

        # --- Предпросмотр (первые 10 строк) ---
        prev_frame = tk.LabelFrame(self.win,
                                   text="Предпросмотр (первые 10 строк, выделите и Ctrl+C)",
                                   font=("Segoe UI", 14, "bold"),
                                   bg=C.get("Фон окна"), fg=C.get("Текст в полях"))
        prev_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=5)
        tree_wrap = tk.Frame(prev_frame, bg="white")
        tree_wrap.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(tree_wrap, show="headings", height=6)
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)
        self.tree.bind("<Control-c>", self._copy_selection)

        # --- Назначение дорожки (ТОЛЬКО эта дорожка) ---
        asg_frame = tk.LabelFrame(self.win, text="Назначение дорожек",
                                  font=("Segoe UI", 14, "bold"),
                                  bg=C.get("Фон окна"), fg=C.get("Текст в полях"))
        asg_frame.pack(fill=tk.X, padx=12, pady=5)
        for t in (self.track_num,):
            row = tk.Frame(asg_frame, bg=C.get("Фон окна"))
            row.pack(fill=tk.X, pady=2)
            tv = app.track_vars[t]
            tk.Label(row, text="Дорожка %d:" % t, font=("Segoe UI", 13),
                     bg=C.get("Фон окна")).pack(side=tk.LEFT)
            col_var = tk.StringVar(value="0")
            combo = ttk.Combobox(row, textvariable=col_var, state="readonly",
                                 width=26, font=("Segoe UI", 12))
            combo["values"] = ["0"]
            combo.pack(side=tk.LEFT, padx=(8, 10))
            combo.bind("<<ComboboxSelected>>",
                       lambda e, tn=t: self._update_asg_preview(tn))
            self.asg_vars[t] = col_var
            self.asg_combos[t] = combo
            tk.Label(row, text="Префикс:", font=("Segoe UI", 12),
                     bg=C.get("Фон окна")).pack(side=tk.LEFT)
            pre_e = tk.Entry(row, textvariable=tv["prefix"], font=("Segoe UI", 12),
                             bg="white", width=10)
            pre_e.pack(side=tk.LEFT, padx=(4, 10))
            tk.Label(row, text="Суффикс:", font=("Segoe UI", 12),
                     bg=C.get("Фон окна")).pack(side=tk.LEFT)
            suf_e = tk.Entry(row, textvariable=tv["suffix"], font=("Segoe UI", 12),
                             bg="white", width=10)
            suf_e.pack(side=tk.LEFT)
            prev = tk.Label(row, text="—", font=("Consolas", 12, "bold"),
                            bg=C.get("Фон окна"), fg=C.get("Предпросмотр"))
            prev.pack(side=tk.LEFT, padx=(10, 0))
            self.asg_previews[t] = prev
            # KeyRelease вместо trace: трейсы накапливались при каждом
            # открытии окна и жили после его закрытия
            pre_e.bind("<KeyRelease>", self._refresh_preview)
            suf_e.bind("<KeyRelease>", self._refresh_preview)

        # --- Кнопки ---
        btn_row = tk.Frame(self.win, bg=C.get("Фон окна"))
        btn_row.pack(fill=tk.X, padx=12, pady=10)
        tk.Button(btn_row, text="Готово", command=self._on_ready,
                  font=("Segoe UI", 16, "bold"), bg=C.get("Кнопка ОК"), fg="white",
                  padx=24, pady=6, cursor="hand2").pack(side=tk.RIGHT, padx=(8, 0))
        tk.Button(btn_row, text="Отмена", command=self.win.destroy,
                  font=("Segoe UI", 16, "bold"), bg=C.get("Кнопка Отмена"), fg="white",
                  padx=24, pady=6, cursor="hand2").pack(side=tk.RIGHT)
        self._refresh_preview()

    def _on_mode(self):
        if self.mode_var.get() == "file":
            self.file_entry.config(state=tk.NORMAL)
            self.paste_frame.pack_forget()
        else:
            self.file_entry.config(state=tk.DISABLED)
            self.paste_frame.pack(fill=tk.X, pady=4)
        self._refresh_preview()

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Выберите файл базы",
            initialdir=(os.path.dirname(self.app.project.filepath) or "."),
            filetypes=[("Текстовые файлы", ("*.txt", "*.csv")),
                       ("Все файлы", "*.*")])
        if path:
            # Чистим путь: кавычки/пробелы по краям ломают os.path.exists
            self.file_var.set(path.strip().strip('"'))
            self._refresh_preview()

    def _copy_selection(self, event=None):
        """Ctrl+C в предпросмотре: выделенные строки - в буфер обмена"""
        items = self.tree.selection()
        if items:
            lines = ["\t".join(str(v) for v in self.tree.item(it, "values"))
                     for it in items]
            self.win.clipboard_clear()
            self.win.clipboard_append("\n".join(lines))

    def _parse_current(self):
        """Разбор текущего источника. Возвращает (rows, header) или
        (None, None) при ошибке. Разделитель - по первой строке:
        ';' -> таб -> запятая (как RecognitionModule)."""
        if self.mode_var.get() == "file":
            path = self.file_var.get().strip().strip('"')
            if not path or not os.path.exists(path):
                self.info_var.set("файл не найден: %r" % path)
                return None, None
            text = None
            for enc in ("utf-8-sig", "cp1251"):
                try:
                    with open(path, "r", encoding=enc) as f:
                        text = f.read()
                    break
                except Exception:
                    continue
            if text is None:
                self.info_var.set("файл не читается (кодировка)")
                return None, None
        else:
            text = self.paste_text.get("1.0", tk.END)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            self.info_var.set("данных нет")
            return None, None
        if ";" in lines[0]:
            sep, sname = ";", "точка с запятой"
        elif "\t" in lines[0]:
            sep, sname = "\t", "табуляция"
        elif "," in lines[0]:
            sep, sname = ",", "запятая"
        else:
            sep, sname = ";", "точка с запятой (один столбец)"
        header = None
        if self.header_var.get():
            header = [c.strip() for c in lines[0].split(sep)]
            lines = lines[1:]
        if not lines:
            self.info_var.set("кроме заголовков данных нет")
            return None, None
        self.info_var.set("Распознан: %s, строк: %d" % (sname, len(lines)))
        rows = [[c.strip() for c in ln.split(sep)] for ln in lines]
        return rows, header

    def _refresh_preview(self, *args):
        # Окно еще не достроено (tree/asg_* создаются позже): трейсы
        # и вызовы режима стреляют раньше - ждем финальный вызов в __init__
        if not hasattr(self, "tree") or not hasattr(self, "asg_vars"):
            return
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return  # окно закрыто - привязки пережили окно
        try:
            rows, header = self._parse_current()
            self.tree.delete(*self.tree.get_children())
            if rows is None:
                self.col_names = []
                for t in (self.track_num,):
                    self.asg_vars[t].set("0")
                    self.asg_combos[t]["values"] = ["0"]
                    self.asg_previews[t].config(text="—")
                return
            col_count = max([len(r) for r in rows])
            if header:
                self.col_names = [(header[i] if i < len(header)
                                   else "Колонка %d" % (i + 1))
                                  for i in range(col_count)]
            else:
                self.col_names = ["Колонка %d" % (i + 1)
                                  for i in range(col_count)]
            self.tree["columns"] = list(range(col_count))
            for i, name in enumerate(self.col_names):
                self.tree.heading(i, text=name)
                self.tree.column(i, width=130, stretch=True)
            for r in rows[:10]:
                vals = list(r) + [""] * (col_count - len(r))
                self.tree.insert("", tk.END, values=vals)
            # V16 (правка 1.3 ANALIZ, решение В): «не выбрано» - это
            # «—», а не «0». Раньше «0» значил одновременно «не выбрано»
            # в окошке И первую колонку в коде: оператор видел «0»,
            # думал «колонка не задана», выбирал другую - данные
            # съезжали. Теперь «1 — имя» = первая колонка (в коде 0),
            # «—» = не выбрано (в коде -1, сюда не доходит).
            choices = ["—"] + ["%d — %s" % (i + 1, name)
                               for i, name in enumerate(self.col_names)]
            for t in (self.track_num,):
                cur = self._asg_col(t)
                if cur > col_count:
                    cur = 0
                self.asg_combos[t]["values"] = choices
                # cur=0 -> «—», иначе «cur — имя»
                self.asg_vars[t].set(choices[cur] if cur > 0 else "—")
                self._update_asg_preview(t)
        except Exception as e:
            # Ошибки НЕ молчим: строка статуса показывает суть,
            # полный стек - в консоли
            import traceback
            traceback.print_exc()
            self.info_var.set("ОШИБКА разбора: %s" % e)

    def _asg_col(self, t):
        """Номер колонки (1-based) из выбора дорожки: '2 — ISO track 2' -> 2.
        V16 (правка 1.3 ANALIZ, решение В): «—» = не выбрано -> 0.
        Раньше «0» одновременно значил «не выбрано» и первую колонку,
        что путало оператора."""
        s = self.asg_vars[t].get()
        if s == "—" or s == "":
            return 0
        if " — " in s:
            return self.app._to_int(s.split(" — ")[0], 0)
        return self.app._to_int(s, 0)

    def _update_asg_preview(self, t):
        """Живой предпросмотр дорожки: префикс + ячейка первой строки
        + суффикс (как поля CardFive)"""
        rows, _header = self._parse_current()
        col = self._asg_col(t)
        tv = self.app.track_vars[t]
        if rows is None or col < 1:
            self.asg_previews[t].config(text="—")
            return
        r0 = rows[0]
        cell = r0[col - 1] if (col - 1) < len(r0) else ""
        if cell == "":
            self.asg_previews[t].config(text="(пусто)")
        else:
            self.asg_previews[t].config(
                text="%s%s%s" % (tv["prefix"].get(), cell, tv["suffix"].get()))

    def _on_ready(self):
        rows, _header = self._parse_current()
        if rows is None:
            messagebox.showerror("База данных", "Данные не разобраны:\n%s"
                                 % self.info_var.get(), parent=self.win)
            return
        filepath = self.file_var.get().strip().strip('"')
        if self.mode_var.get() == "paste":
            # Вставленный список -> файл рядом с проектом (utf-8, без BOM)
            proj_dir = os.path.dirname(self.app.project.filepath or ".")
            base_name = "база_%s.txt" % (self.app.project.project_name or "проект")
            filepath = os.path.join(proj_dir, base_name)
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write("\n".join(
                        r[0] if len(r) == 1 else ";".join(r) for r in rows))
            except Exception as e:
                messagebox.showerror("База данных",
                                     "Не удалось сохранить файл списка:\n%s" % e,
                                     parent=self.win)
                return
        old_store = self.app.project.db_store
        new_store = DatabaseStore(filepath=filepath, has_header=self.header_var.get())
        # Тот же файл - ПОЗИЦИЯ СТРОКИ СОХРАНЯЕТСЯ: повторное «Готово»
        # не сбрасывает серию на строку 1
        if (old_store is not None and not old_store.load_error
                and os.path.normcase(os.path.abspath(old_store.filepath or ""))
                == os.path.normcase(os.path.abspath(filepath or ""))):
            new_store.current_row = old_store.current_row
        if new_store.load_error:
            messagebox.showerror("База данных",
                                 "Ошибка загрузки базы:\n%s" % new_store.load_error,
                                 parent=self.win)
            return
        self.app.project.db_store = new_store
        # ТОЛЬКО дорожка, из которой открыто окно: колонка + новый store
        # V16 (правка 1.3 ANALIZ, решение В): _asg_col возвращает
        # 1-based (1 = первая колонка) или 0 = «не выбрано». В код
        # источника пишем 0-based: (1-based - 1). «Не выбрано» (0)
        # тоже даст -1 -> max(0, ...) = 0, но такой случай отсекается
        # ниже: без колонки сохранять нельзя.
        t = self.track_num
        tv = self.app.track_vars[t]
        col_1based = self._asg_col(t)
        if col_1based < 1:
            messagebox.showerror("База данных",
                                 "Не выбрана колонка для дорожки %d." % t,
                                 parent=self.win)
            return
        col = max(0, col_1based - 1)
        tv["column"].set(str(col))
        self.app.project.tracks[t]["source"] = DatabaseSource(
            store=new_store, column_index=col,
            prefix=tv["prefix"].get(), suffix=tv["suffix"].get())
        # V12 (правка 6.4 ANALIZ): перепривязываем НОВЫЙ store ко ВСЕМ
        # DatabaseSource всех дорожек. Раньше обновлялась только та
        # дорожка, из которой открыто окно: у соседних базовых дорожек
        # источник оставался с прежним store - предпросмотр уже читал
        # НОВУЮ базу (из self.project.db_store), а запись шла бы из
        # СТАРОЙ (source.store). Теперь «одна база на проект» соблюдается
        # сразу, без ожидания СТАРТ.
        for tt in (1, 2, 3):
            bind_database_store(self.app.project.tracks[tt]["source"], new_store)
        self.app._autosave()
        self.app._update_preview()
        self.app.put_message(("event", new_store.describe(), 0.0))
        self.win.destroy()

# === EOF: database_settings_window.py | V1 ===