# ============================================================
# backup_tool.py — Утилита создания резервных копий
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import os
import shutil
import json
import re
from datetime import datetime

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(PROJECT_DIR, "backup_tool_settings.json")


class BackupTool:
    def __init__(self, root):
        self.root = root
        self.root.title("Генератор — Утилита бэкапов")
        self.root.geometry("700x600")
        self.root.configure(bg="#f0f0f0")
        
        self.scripts_dir = ""
        self.backup_dir = ""
        self.files = []

        self._load_settings()
        self._build_ui()
        self._bind_keys()

        # Проверка папок при старте
        if not self._validate_scripts_dir():
            if not self._select_scripts_folder(initial=True):
                self.root.destroy()
                return
        if not self._validate_backup_dir():
            if not self._select_backup_folder(initial=True):
                self.root.destroy()
                return

        self.refresh_file_list()
        self._update_button_states()

    def _load_settings(self):
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.scripts_dir = data.get("scripts_dir", "")
                    self.backup_dir = data.get("backup_dir", "")
            except Exception:
                pass

    def _save_settings(self):
        try:
            with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump({"scripts_dir": self.scripts_dir, "backup_dir": self.backup_dir}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"⚠️ Не удалось сохранить настройки: {e}")

    def _validate_scripts_dir(self):
        return self.scripts_dir and os.path.isdir(self.scripts_dir)

    def _validate_backup_dir(self):
        return self.backup_dir and os.path.isdir(self.backup_dir)

    def _build_ui(self):
        # Верхняя панель: Папка скриптов
        top_frame = tk.Frame(self.root, bg="#f0f0f0")
        top_frame.pack(fill="x", padx=15, pady=(15, 5))
        
        tk.Label(top_frame, text="Папка скриптов:", bg="#f0f0f0", font=("Segoe UI", 11, "bold")).pack(side="left")
        self.lbl_scripts = tk.Label(top_frame, text="Не выбрана", bg="#f0f0f0", fg="#1565C0", font=("Segoe UI", 11))
        self.lbl_scripts.pack(side="left", padx=10)
        tk.Button(top_frame, text="Сменить", command=self._change_scripts_folder, bg="#6e6e6e", fg="white", font=("Segoe UI", 10)).pack(side="right")

        # Список файлов
        list_frame = tk.Frame(self.root, bg="#f0f0f0")
        list_frame.pack(fill="both", expand=True, padx=15, pady=5)
        
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")
        
        self.listbox = tk.Listbox(
            list_frame, font=("Consolas", 11), selectmode=tk.SINGLE,
            yscrollcommand=scrollbar.set, bg="white", fg="#333",
            selectbackground="#2b7833", selectforeground="white"
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.listbox.yview)
        self.listbox.bind("<Double-Button-1>", lambda e: self.backup_selected())

        # Панель бэкапа
        mid_frame = tk.Frame(self.root, bg="#f0f0f0")
        mid_frame.pack(fill="x", padx=15, pady=5)
        
        tk.Label(mid_frame, text="Папка бэкапов:", bg="#f0f0f0", font=("Segoe UI", 11, "bold")).pack(side="left")
        self.lbl_backup = tk.Label(mid_frame, text="Не выбрана", bg="#f0f0f0", fg="#1565C0", font=("Segoe UI", 11))
        self.lbl_backup.pack(side="left", padx=10)
        tk.Button(mid_frame, text="Сменить", command=self._change_backup_folder, bg="#6e6e6e", fg="white", font=("Segoe UI", 10)).pack(side="right")

        # Поле лога
        log_frame = tk.LabelFrame(self.root, text="Лог операций", font=("Segoe UI", 10, "bold"), bg="#f0f0f0", fg="#004000", padx=5, pady=5)
        log_frame.pack(fill="both", expand=True, padx=15, pady=5)
        
        self.log_text = tk.Text(log_frame, height=8, font=("Consolas", 10), state="disabled", bg="white", wrap="word")
        self.log_text.pack(fill="both", expand=True)

        # Кнопки действий
        btn_frame = tk.Frame(self.root, bg="#f0f0f0")
        btn_frame.pack(pady=15)

        self.btn_backup_sel = tk.Button(btn_frame, text="Бакап выбранный (Ctrl+B)", command=self.backup_selected, bg="#2b7833", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=6, cursor="hand2")
        self.btn_backup_sel.pack(side="left", padx=5)

        self.btn_backup_all = tk.Button(btn_frame, text="Бакап все (Ctrl+Shift+B)", command=self.backup_all, bg="#2b7833", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=6, cursor="hand2")
        self.btn_backup_all.pack(side="left", padx=5)

        tk.Button(btn_frame, text="Обновить (F5)", command=self.refresh_file_list, bg="#6e6e6e", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=6, cursor="hand2").pack(side="left", padx=5)

        tk.Button(btn_frame, text="Выход", command=self.root.destroy, bg="#971309", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=6, cursor="hand2").pack(side="left", padx=5)

    def _bind_keys(self):
        self.root.bind("<F5>", lambda e: self.refresh_file_list())
        self.root.bind("<Control-b>", lambda e: self.backup_selected())
        self.root.bind("<Control-Shift-B>", lambda e: self.backup_all())

    def log(self, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"[{now}] {msg}\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def _update_button_states(self):
        state = "normal" if (self._validate_scripts_dir() and self._validate_backup_dir() and self.files) else "disabled"
        self.btn_backup_sel.config(state=state)
        self.btn_backup_all.config(state=state)

    def _select_scripts_folder(self, initial=False):
        title = "Выберите папку со скриптами (*.py)" if initial else "Выберите НОВУЮ папку со скриптами"
        folder = filedialog.askdirectory(title=title)
        if not folder:
            return False
        self.scripts_dir = folder
        self.lbl_scripts.config(text=folder)
        self._save_settings()
        return True

    def _select_backup_folder(self, initial=False):
        title = "Выберите папку для резервных копий" if initial else "Выберите НОВУЮ папку для резервных копий"
        folder = filedialog.askdirectory(title=title)
        if not folder:
            return False
        self.backup_dir = folder
        self.lbl_backup.config(text=folder)
        self._save_settings()
        return True

    def _change_scripts_folder(self):
        if self._select_scripts_folder(initial=False):
            self.log(f"🔄 Папка скриптов изменена на: {self.scripts_dir}")
            # По требованию: при смене папки скриптов запрашиваем новую папку для бэкапов
            if self._select_backup_folder(initial=False):
                self.log(f"🔄 Папка бэкапов изменена на: {self.backup_dir}")
            else:
                self.backup_dir = ""
                self.lbl_backup.config(text="Не выбрана")
            self.refresh_file_list()

    def _change_backup_folder(self):
        if self._select_backup_folder(initial=False):
            self.log(f"🔄 Папка бэкапов изменена на: {self.backup_dir}")
            self._update_button_states()

    def refresh_file_list(self):
        self.listbox.delete(0, "end")
        self.files = []
        
        if not self._validate_scripts_dir():
            self.log("⚠️ Папка скриптов не выбрана или не существует.")
            self._update_button_states()
            return

        try:
            for f in sorted(os.listdir(self.scripts_dir)):
                if f.endswith(".py") and f != "backup_tool.py":
                    full_path = os.path.join(self.scripts_dir, f)
                    if os.path.isfile(full_path):
                        self.files.append(f)
        except Exception as e:
            self.log(f"❌ Ошибка чтения папки: {e}")
            self._update_button_states()
            return

        if not self.files:
            self.log("⚠️ В выбранной папке нет файлов *.py")
        else:
            for f in self.files:
                self.listbox.insert("end", f)
            self.log(f"📂 Загружено файлов: {len(self.files)}")
            
        self._update_button_states()

    def _get_next_version(self, filename):
        """Возвращает максимальный номер N для формата 'имя.py (N)' в папке бэкапов."""
        max_n = 0
        # Экранируем имя файла для использования в регулярном выражении
        escaped_name = re.escape(filename)
        pattern = re.compile(rf"^{escaped_name} \((\d+)\)$")
        
        if os.path.exists(self.backup_dir):
            for f in os.listdir(self.backup_dir):
                match = pattern.match(f)
                if match:
                    n = int(match.group(1))
                    if n > max_n:
                        max_n = n
        return max_n + 1

    def backup_selected(self):
        if not (self._validate_scripts_dir() and self._validate_backup_dir()):
            return
        
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("Внимание", "Выберите файл из списка!")
            return
            
        filename = self.files[sel[0]]
        src = os.path.join(self.scripts_dir, filename)
        
        if not os.path.exists(src):
            self.log(f"❌ Файл не найден: {filename} (возможно, был удален)")
            self.refresh_file_list()
            return

        n = self._get_next_version(filename)
        name, ext = os.path.splitext(filename)
        dst_name = f"{name}{ext} ({n})"
        dst = os.path.join(self.backup_dir, dst_name)

        try:
            shutil.copy2(src, dst)
            self.log(f"✅ Скопировано: {filename} → {dst_name}")
        except Exception as e:
            self.log(f"❌ Ошибка копирования {filename}: {e}")

    def backup_all(self):
        if not (self._validate_scripts_dir() and self._validate_backup_dir()):
            return
        if not self.files:
            messagebox.showinfo("Внимание", "Нет файлов для копирования!")
            return

        today = datetime.now().strftime("%Y-%m-%d")
        max_n = 0
        # Ищем максимальный номер папки за сегодня
        pattern = re.compile(rf"^{today}-(\d+)$")
        if os.path.exists(self.backup_dir):
            for f in os.listdir(self.backup_dir):
                if os.path.isdir(os.path.join(self.backup_dir, f)):
                    match = pattern.match(f)
                    if match:
                        n = int(match.group(1))
                        if n > max_n:
                            max_n = n

        folder_name = f"{today}-{max_n + 1}"
        dst_dir = os.path.join(self.backup_dir, folder_name)

        try:
            os.makedirs(dst_dir)
            self.log(f"📁 Создана папка: {folder_name}")
        except Exception as e:
            self.log(f"❌ Ошибка создания папки {folder_name}: {e}")
            return

        success = 0
        for filename in self.files:
            src = os.path.join(self.scripts_dir, filename)
            dst = os.path.join(dst_dir, filename)
            try:
                if os.path.exists(src):
                    shutil.copy2(src, dst)
                    success += 1
                else:
                    self.log(f"⚠️ Пропущен (не найден): {filename}")
            except Exception as e:
                self.log(f"❌ Ошибка копирования {filename}: {e}")

        self.log(f"✅ Массовый бэкап завершен. Скопировано {success} из {len(self.files)} файлов в {folder_name}")


if __name__ == "__main__":
    root = tk.Tk()
    app = BackupTool(root)
    root.mainloop()

#
#
# === EOF: backup_tool.py | V1 ===