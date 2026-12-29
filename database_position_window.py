# -*- coding: utf-8 -*-
# ============================================================
# database_position_window.py — окно «Позиция строки».
# Вынесено из gui_app.py (рефакторинг V21, день 9).
# Ручной выбор строки общей базы (аналог Find in Field в CardFive):
# «Первый совпавший» / «Вперед >>» / «<< Назад».
# Позиция (current_row) общая для всех дорожек-баз проекта и
# сохраняется в проекте. Работает ТОЛЬКО в главном потоке.
# ============================================================
import os
import tkinter as tk
from tkinter import ttk, messagebox


class DatabasePositionWindow(object):
    """Окно «Позиция строки» - ручной выбор строки общей базы
    (аналог Find in Field в CardFive): пропустить строки вперед
    или вернуться назад к нужным номерам. Поиск по колонке:
    «Первый совпавший» - с начала базы, «Вперед»/«Назад» - от текущей
    строки. Пустой запрос = простое перемещение по строкам.
    Позиция (current_row) общая для всех дорожек-баз проекта и
    сохраняется в проекте. Работает ТОЛЬКО в главном потоке."""

    def __init__(self, app):
        self.app = app
        C = app.colors
        store = app.project.db_store
        if store is None or store.load_error or not store.rows:
            messagebox.showinfo(
                "Позиция строки",
                "База не загружена или пуста.\n"
                "Задайте базу через «Настройка…».", parent=app.root)
            return
        self.store = store
        col_count = max([len(r) for r in store.rows] or [1])
        # Имена колонок: при has_header перечитываем первую строку файла
        names = ["Колонка %d" % (i + 1) for i in range(col_count)]
        if store.has_header and store.filepath and os.path.exists(store.filepath):
            text = None
            for enc in ("utf-8-sig", "cp1251"):
                try:
                    with open(store.filepath, "r", encoding=enc) as f:
                        text = f.readline()
                    break
                except Exception:
                    continue
            if text:
                cells = [c.strip() for c in text.strip().split(store.separator)]
                for i in range(min(col_count, len(cells))):
                    if cells[i]:
                        names[i] = cells[i]
        # СНАЧАЛА список колонок, ПОТОМ col_var (UnboundLocalError,
        # если choices использовать до присваивания)
        choices = ["%d — %s" % (i + 1, names[i]) for i in range(col_count)]

        self.win = tk.Toplevel(app.root)
        self.win.title("Позиция строки")
        self.win.configure(bg=C.get("Фон окна"))
        self.win.resizable(False, False)
        self.win.transient(app.root)

        row1 = tk.Frame(self.win, bg=C.get("Фон окна"))
        row1.pack(fill=tk.X, padx=14, pady=(14, 4))
        tk.Label(row1, text="Содержит:", font=("Segoe UI", 14),
                 bg=C.get("Фон окна")).pack(side=tk.LEFT)
        self.query_var = tk.StringVar()
        q_entry = tk.Entry(row1, textvariable=self.query_var,
                           font=("Segoe UI", 14), bg="white", width=26)
        q_entry.pack(side=tk.LEFT, padx=(8, 16))
        q_entry.bind("<Return>", lambda e: self._find_first())
        tk.Label(row1, text="В колонке:", font=("Segoe UI", 14),
                 bg=C.get("Фон окна")).pack(side=tk.LEFT)
        self.col_var = tk.StringVar(value=choices[0])
        self.col_combo = ttk.Combobox(row1, textvariable=self.col_var,
                                      state="readonly", values=choices,
                                      width=22, font=("Segoe UI", 12))
        self.col_combo.pack(side=tk.LEFT, padx=(8, 0))
        self.col_combo.current(0)

        self.pos_var = tk.StringVar()
        tk.Label(self.win, textvariable=self.pos_var,
                 font=("Consolas", 13, "bold"),
                 bg=C.get("Фон окна"), fg=C.get("Предпросмотр"),
                 wraplength=860, justify=tk.LEFT).pack(fill=tk.X, padx=14, pady=6)

        btn_row = tk.Frame(self.win, bg=C.get("Фон окна"))
        btn_row.pack(fill=tk.X, padx=14, pady=(4, 14))
        tk.Button(btn_row, text="Первый совпавший", command=self._find_first,
                  font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Выбрать"),
                  fg="white", padx=14, pady=6, cursor="hand2").pack(side=tk.LEFT)
        tk.Button(btn_row, text="<< Назад", command=self._find_prev,
                  font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Настройка поля"),
                  fg="white", padx=14, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(10, 0))
        tk.Button(btn_row, text="Вперед >>", command=self._find_next,
                  font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Настройка поля"),
                  fg="white", padx=14, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(10, 0))
        tk.Button(btn_row, text="Закрыть", command=self.win.destroy,
                  font=("Segoe UI", 14, "bold"), bg=C.get("Кнопка Отмена"),
                  fg="white", padx=14, pady=6, cursor="hand2").pack(side=tk.RIGHT)

        self._refresh_pos()
        self.win.geometry("+%d+%d" % (app.root.winfo_rootx() + 180,
                                      app.root.winfo_rooty() + 160))

    def _col(self):
        """Номер колонки из выбора: '2 — ISO track 2' -> 2"""
        s = self.col_var.get()
        if " — " in s:
            return max(1, self.app._to_int(s.split(" — ")[0], 1))
        return max(1, self.app._to_int(s, 1))

    def _match(self, row_idx):
        """Совпадает ли строка row_idx (с 0) с запросом.
        Пустой запрос - любая строка (простое перемещение)."""
        q = self.query_var.get().strip().lower()
        if not q:
            return True
        col = self._col()
        row = self.store.rows[row_idx]
        cell = row[col - 1] if (col - 1) < len(row) else ""
        return q in cell.lower()

    def _refresh_pos(self):
        """Показ позиции + обновление GUI + автосохранение позиции"""
        store = self.store
        if store.exhausted:
            self.pos_var.set("Строка %d из %d (БАЗА КОНЧИЛАСЬ)"
                             % (store.current_row, store.rows_total))
        else:
            row = store.rows[store.current_row - 1]
            self.pos_var.set("Строка %d из %d:  %s"
                             % (store.current_row, store.rows_total,
                                "  |  ".join(row)))
        self.app._update_preview()
        self.app._sync_counter_display()
        self.app._autosave()

    def _find_first(self):
        for i in range(len(self.store.rows)):
            if self._match(i):
                self.store.current_row = i + 1
                self._refresh_pos()
                return
        messagebox.showinfo("Позиция строки", "Совпадений нет.", parent=self.win)

    def _find_next(self):
        for i in range(self.store.current_row, len(self.store.rows)):
            if self._match(i):
                self.store.current_row = i + 1
                self._refresh_pos()
                return
        messagebox.showinfo("Позиция строки", "Дальше совпадений нет.", parent=self.win)

    def _find_prev(self):
        for i in range(self.store.current_row - 2, -1, -1):
            if self._match(i):
                self.store.current_row = i + 1
                self._refresh_pos()
                return
        messagebox.showinfo("Позиция строки", "Раньше совпадений нет.", parent=self.win)

# === EOF: database_position_window.py | V1 ===