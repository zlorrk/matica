# -*- coding: utf-8 -*-
# ============================================================
# dialog_bridge.py — мост для диалогов оператора.
# Вынесено из gui_app.py (рефакторинг V20, день 9).
# Рабочий поток вызывает ask() — сообщение в очередь GUI,
# главный поток показывает окно и возвращает ответ через set_answer().
# Сам диалог из чужого потока НЕ вызывается (Tkinter не потокобезопасен).
# ============================================================
import threading


class DialogBridge(object):
    """Мост для диалогов.
    Рабочий поток вызывает ask() — сообщение попадает в очередь GUI,
    главный поток показывает окно и возвращает ответ через set_answer().
    Сам диалог из чужого потока НЕ вызывается (Tkinter не потокобезопасен).
    """
    def __init__(self, gui):
        self.gui = gui
        self.answer = None
        self.event = threading.Event()

    def ask(self, qtype):
        self.answer = None
        self.event.clear()
        self.gui.put_message(("dialog", qtype, self))
        # Ждем ответа главного потока (не дольше 5 минут)
        self.event.wait(300)
        return self.answer

    def set_answer(self, ans):
        self.answer = ans
        self.event.set()

# === EOF: dialog_bridge.py | V1 ===