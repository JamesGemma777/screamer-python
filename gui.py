"""
gui.py
Tkinter GUI: две вкладки (Главная, Настройки), управление старт/стоп scheduler'а,
кнопки для открытия папки, тестового проигрывания и сохранения настроек.
"""
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import logging
import time
import webbrowser
import json

from config import load_config, save_config, ensure_dirs_and_config, DEFAULT_CONFIG
from scheduler import RandomScheduler
from player import OverlayPlayer

logger = logging.getLogger("screamer.gui")


class ScreamerGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Скриммер")
        self.root.geometry("480x320")
        self.config = load_config()
        ensure_dirs_and_config()

        # Logger file handler is configured in main.py

        # player
        self.player = OverlayPlayer(self.root)

        # Scheduler: callback должен выполняться в UI-потоке; мы определяем обёртку
        self.scheduler = RandomScheduler(self.config.get("chance_seconds", 6969), self._on_trigger_background)

        self._last_trigger_ts = None

        self._build_ui()
        self._refresh_file_list()

        # internal flag to avoid re-entrancy при проигрывании
        self._locked_playing = False

    def _build_ui(self):
        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=6, pady=6)

        # --- main tab
        frm_main = ttk.Frame(nb)
        nb.add(frm_main, text="Главная")

        self.start_btn = ttk.Button(frm_main, text="Старт", command=self.toggle_scheduler)
        self.start_btn.pack(pady=8)

        self.state_label = ttk.Label(frm_main, text="Остановлено", foreground="red")
        self.state_label.pack(pady=4)

        self.last_label = ttk.Label(frm_main, text="Последнее срабатывание: —")
        self.last_label.pack(pady=4)

        # --- settings tab
        frm_set = ttk.Frame(nb)
        nb.add(frm_set, text="Настройки")

        # video folder open
        btn_open = ttk.Button(frm_set, text="Открыть папку с видео", command=self.open_video_folder)
        btn_open.pack(pady=6, anchor="w")

        # chance seconds
        row = ttk.Frame(frm_set)
        row.pack(fill="x", pady=6)
        ttk.Label(row, text="Настройка шанса (1/N в секунду):").pack(side="left", padx=(0,8))
        self.chance_var = tk.StringVar(value=str(self.config.get("chance_seconds", DEFAULT_CONFIG["chance_seconds"])))
        self.chance_entry = ttk.Entry(row, textvariable=self.chance_var, width=10)
        self.chance_entry.pack(side="left")

        # file selection
        ttk.Label(frm_set, text="Выберите видео для проигрывания:").pack(anchor="w", pady=(12, 4))
        self.file_var = tk.StringVar()
        self.file_combo = ttk.Combobox(frm_set, textvariable=self.file_var, state="readonly")
        self.file_combo.pack(fill="x", padx=6)

        # buttons: save, check/play sample
        btn_row = ttk.Frame(frm_set)
        btn_row.pack(fill="x", pady=12)
        ttk.Button(btn_row, text="Сохранить настройки", command=self.save_settings).pack(side="left")
        ttk.Button(btn_row, text="Проверить видео", command=self.check_play).pack(side="left", padx=8)

        # status bar
        self.status_bar = ttk.Label(self.root, text="Готов", relief="sunken", anchor="w")
        self.status_bar.pack(fill="x", side="bottom")

    def toggle_scheduler(self):
        if self.scheduler.is_running():
            self.scheduler.stop()
            self.start_btn.config(text="Старт")
            self.state_label.config(text="Остановлено", foreground="red")
        else:
            # обновляем шансы
            try:
                n = int(self.chance_var.get())
                if n < 1:
                    raise ValueError()
                self.scheduler.chance_seconds = n
                self.config["chance_seconds"] = n
            except Exception:
                messagebox.showwarning("Неверное значение", "Введите корректное целое число для N (>=1).")
                return
            self.scheduler.start()
            self.start_btn.config(text="Стоп")
            self.state_label.config(text="Запущено", foreground="green")

    def open_video_folder(self):
        folder = os.path.abspath(self.config.get("video_folder", "./video"))
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        # откроем в проводнике
        try:
            os.startfile(folder)
        except Exception:
            # fallback: использовать explorer
            os.system(f'explorer "{folder}"')

    def _refresh_file_list(self):
        folder = os.path.abspath(self.config.get("video_folder", "./video"))
        files = []
        try:
            for fn in os.listdir(folder):
                if fn.lower().endswith(".mp4"):
                    files.append(fn)
        except Exception as e:
            logger.exception("Ошибка чтения папки видео: %s", e)
        files_sorted = sorted(files)
        choices = ["Случайный"] + files_sorted
        self.file_combo['values'] = choices
        mode = self.config.get("selected_mode", "random")
        sel = self.config.get("selected_file", "")
        if mode == "random":
            self.file_combo.set("Случайный")
        else:
            if sel and sel in files_sorted:
                self.file_combo.set(sel)
            else:
                self.file_combo.set("Случайный")

    def save_settings(self):
        """Сохраняем конфигурацию в config.json"""
        # шанс
        try:
            n = int(self.chance_var.get())
            self.config["chance_seconds"] = max(1, n)
        except Exception:
            messagebox.showwarning("Ошибка", "Поле шанса должно быть целым числом >= 1.")
            return
        # выбор файла
        sel = self.file_combo.get()
        if sel == "Случайный" or sel == "":
            self.config["selected_mode"] = "random"
            self.config["selected_file"] = ""
        else:
            self.config["selected_mode"] = "file"
            self.config["selected_file"] = sel
        save_config(self.config)
        self.status_bar.config(text="Настройки сохранены.")
        self.root.after(3000, lambda: self.status_bar.config(text="Готов"))

    def check_play(self):
        """Проигрывание выбранного видео в мини-окне (не overlay)."""
        sel = self.file_combo.get()
        folder = os.path.abspath(self.config.get("video_folder", "./video"))
        if sel == "Случайный" or sel == "":
            # выбрать случайный файл
            files = [f for f in os.listdir(folder) if f.lower().endswith(".mp4")]
            if not files:
                messagebox.showwarning("Нет видео", "В папке video/ нет mp4 файлов.")
                return
            import random
            sel = random.choice(files)
        filepath = os.path.join(folder, sel)
        if not os.path.isfile(filepath):
            messagebox.showwarning("Файл не найден", f"Файл не найден: {filepath}")
            return

        # простая проверка: воспроизвести в overlay, но если пользователь хочет мини-окно — используем overlay и сразу закрываем по окончании (поведение задано).
        # Для теста мы попросим player воспроизвести выбранный файл.
        if self.player.is_playing():
            messagebox.showinfo("Проигрывание", "Плеер занят. Подождите, пока текущее видео завершится.")
            return
        # Запускаем play (это создаст overlay). Для мини-теста это приемлемо.
        ok = self.player.play(filepath)
        if not ok:
            messagebox.showwarning("Ошибка", "Не удалось запустить проигрывание. Смотрите log.txt.")
            return

    def _on_trigger_background(self):
        """
        Эта функция вызывается из scheduler в фоновом потоке.
        Мы не должны прямо вызывать GUI- и player-методы из другого потока.
        Поэтому делаем передачу в UI-поток через root.after.
        """
        try:
            self.root.after(0, self._on_trigger_ui)
        except Exception as e:
            logger.exception("Ошибка планирования on_trigger в UI: %s", e)

    def _on_trigger_ui(self):
        """Запуск скримера — вызывается в UI-потоке."""
        # Не запускаем если уже проигрывается
        if self.player.is_playing():
            logger.info("Игнорируем срабатывание: уже идёт проигрывание.")
            return

        # Проверяем текущий foreground window — если это fullscreen exclusive, лог и пропуск
        if self._is_foreground_exclusive_fullscreen():
            logger.warning("Foreground app in exclusive fullscreen detected; skipping overlay (may not work).")
            self._log("Exclusive fullscreen detected — пропущено воспроизведение.")
            return

        # выбираем файл
        folder = os.path.abspath(self.config.get("video_folder", "./video"))
        mode = self.file_combo.get()
        candidate = None
        if mode == "Случайный" or self.config.get("selected_mode", "random") == "random":
            files = [f for f in os.listdir(folder) if f.lower().endswith(".mp4")]
            if not files:
                messagebox.showwarning("Нет видео", "В папке video/ нет mp4 файлов.")
                return
            import random
            candidate = os.path.join(folder, random.choice(files))
        else:
            fn = self.config.get("selected_file") or self.file_combo.get()
            candidate = os.path.join(folder, fn)

        # обновляем last time
        self._last_trigger_ts = time.time()
        self.last_label.config(text=f"Последнее срабатывание: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self._last_trigger_ts))}")
        self._log(f"Trigger: {candidate}")

        # Остановим scheduler, чтобы во время проигрывания не возникали новые триггеры
        self.scheduler.stop()
        self.start_btn.config(text="Старт")
        self.state_label.config(text="Остановлено", foreground="red")

        # Запускаем плеер
        ok = self.player.play(candidate)
        if not ok:
            self._log("Failed to start player for: " + candidate)
            # возобновляем scheduler
            self.scheduler.start()
            self.start_btn.config(text="Стоп")
            self.state_label.config(text="Запущено", foreground="green")
            return

        # после окончания воспроизведения — когда player._playing очистится — возобновляем scheduler
        self._wait_for_play_and_resume()

    def _wait_for_play_and_resume(self):
        """Мониторим флаг плеера и после завершения возобновляем таймер (в отдельном потоке)."""
        def _watch():
            while self.player.is_playing():
                time.sleep(0.3)
            # resume scheduler only if user didn't explicitly stop
            # We use current config chance to resume
            try:
                # если пользователь нажал Стоп вручную — не перезапускаем
                if not self.scheduler.is_running():
                    # перезапускаем с текущим шансом, только если start_btn показывает "Старт" (т.е. был запущен раньше)
                    # Простая логика: всегда возобновляем таймер после скримера
                    self.scheduler.start()
                    # update UI in main thread
                    self.root.after(0, lambda: (self.start_btn.config(text="Стоп"), self.state_label.config(text="Запущено", foreground="green")))
            except Exception as e:
                logger.exception("Ошибка при возобновлении scheduler: %s", e)
        t = threading.Thread(target=_watch, daemon=True)
        t.start()

    def _log(self, text: str):
        """Лог в status_bar и log.txt (через logger)."""
        self.status_bar.config(text=text)
        logger.info(text)

    def _is_foreground_exclusive_fullscreen(self) -> bool:
        """
        Эвристика: если foreground window занимает весь экран и его заголовок содержит 'Minecraft' или 'java',
        считаем возможным exclusive fullscreen (DirectX exclusive) и пропускаем overlay.
        Это простая эвристика, не гарантирующая 100% точность.
        """
        try:
            fg = user32.GetForegroundWindow()
            rect = ctypes.wintypes.RECT()
            success = GetWindowRect(fg, ctypes.byref(rect))
            if not success:
                return False
            left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
            screen_w = user32.GetSystemMetrics(0)
            screen_h = user32.GetSystemMetrics(1)
            # крайняя проверка: покрывает ли окно весь экран
            covers = (left <= 0 and top <= 0 and right >= screen_w and bottom >= screen_h)
            if not covers:
                return False
            # получим текст заголовка
            length = GetWindowTextLengthW(fg)
            buf = ctypes.create_unicode_buffer(length + 1)
            GetWindowTextW(fg, buf, length + 1)
            title = buf.value.lower() if buf.value else ""
            # проверяем по ключевым словам
            if "minecraft" in title or "java" in title:
                return True
            # если заголовка нет, и окно покрывает весь экран — возможно это эксклюзивный fullscreen
            if title.strip() == "" and covers:
                return True
        except Exception:
            return False
        return False
