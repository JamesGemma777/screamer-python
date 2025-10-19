"""
player.py
Отвечает за создание overlay-окна поверх всех окон и проигрывание mp4 через ffpyplayer.
Использует ctypes WinAPI для управления окном и получения HWND из tkinter.
"""
import ctypes
import threading
import time
import os
import logging
from typing import Optional, Tuple
from PIL import Image, ImageTk
import tkinter as tk

from ffpyplayer.player import MediaPlayer

# WinAPI константы и функции
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

SW_SHOW = 5
SW_HIDE = 0
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080

SetWindowPos = user32.SetWindowPos
SetForegroundWindow = user32.SetForegroundWindow
SetFocus = user32.SetFocus
SetActiveWindow = user32.SetActiveWindow
ShowWindow = user32.ShowWindow
GetDesktopWindow = user32.GetDesktopWindow
GetSystemMetrics = user32.GetSystemMetrics
SM_CXSCREEN = 0
SM_CYSCREEN = 1
GetWindowRect = user32.GetWindowRect
GetForegroundWindow = user32.Getforegroundwindow if hasattr(user32, "Getforegroundwindow") else user32.GetForegroundWindow
GetWindowTextW = user32.GetWindowTextW
GetWindowTextLengthW = user32.GetWindowTextLengthW

# logger
logger = logging.getLogger("screamer.player")


class OverlayPlayer:
    """
    OverlayPlayer создаёт borderless Toplevel поверх всех окон и рисует кадры видео в canvas.
    Воспроизведение использует ffpyplayer.MediaPlayer: кадры читаются и рисуются в tkinter.
    """

    def __init__(self, parent_tk_root: tk.Tk):
        self.root = parent_tk_root
        self.overlay: Optional[tk.Toplevel] = None
        self.canvas: Optional[tk.Canvas] = None
        self._playing = threading.Event()
        self._stop_requested = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._fk_handle = None  # hwnd overlay
        self._img_ref = None  # сохранение ссылки на PhotoImage
        self._player: Optional[MediaPlayer] = None

    def _create_overlay_window(self) -> int:
        """
        Создаёт Toplevel без рамок и возвращает hwnd окна.
        Устанавливает расширенные стили WS_EX_TOPMOST | WS_EX_TOOLWINDOW.
        """
        # Создаём Toplevel налету
        overlay = tk.Toplevel(self.root)
        overlay.overrideredirect(True)  # no chrome
        overlay.attributes("-topmost", True)
        # полный экран по размерам экрана
        screen_w = user32.GetSystemMetrics(SM_CXSCREEN)
        screen_h = user32.GetSystemMetrics(SM_CYSCREEN)
        overlay.geometry(f"{screen_w}x{screen_h}+0+0")
        # Прячем курсор (временно) — опционально
        # overlay.config(cursor="none")

        # Canvas для отображения кадров
        canvas = tk.Canvas(overlay, width=screen_w, height=screen_h, highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        # Получаем HWND Tk окна (winfo_id даёт HWND на Windows)
        hwnd = int(overlay.winfo_id())

        # Устанавливаем расширенные стили через SetWindowLong
        # note: читаем/устанавливаем через ctypes
        try:
            GWL_EXSTYLE = -20
            GetWindowLong = user32.GetWindowLongW
            SetWindowLong = user32.SetWindowLongW
            cur = GetWindowLong(hwnd, GWL_EXSTYLE)
            new = cur | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
            SetWindowLong(hwnd, GWL_EXSTYLE, new)
            # Установим topmost и покажем
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            ShowWindow(hwnd, SW_SHOW)
            # Принудительно в foreground
            SetForegroundWindow(hwnd)
            SetFocus(hwnd)
            SetActiveWindow(hwnd)
        except Exception as e:
            logger.exception("Ошибка при установке стилей окна: %s", e)

        self.overlay = overlay
        self.canvas = canvas
        self._fk_handle = hwnd
        return hwnd

    def _destroy_overlay(self):
        """Разрушает overlay окно."""
        try:
            if self.overlay:
                self.overlay.destroy()
        except Exception as e:
            logger.exception("Ошибка при уничтожении overlay: %s", e)
        finally:
            self.overlay = None
            self.canvas = None
            self._fk_handle = None
            self._img_ref = None

    def _play_loop(self, filepath: str):
        """Основной цикл проигрывания — читаем кадры из MediaPlayer и рисуем в tkinter."""
        try:
            self._create_overlay_window()
            # создаём плеер. ffpyplayer сам будет выводить звук (если доступно).
            self._player = MediaPlayer(filepath, ff_opts={"paused": False})
            logger.info("Запущено воспроизведение: %s", filepath)
            self._playing.set()
            self._stop_requested.clear()

            while not self._stop_requested.is_set():
                frame, val = self._player.get_frame(timeout=1.0/30)
                if frame is None:
                    # дождёмся EOF
                    if val == 'eof':
                        logger.info("Достигнут EOF.")
                        break
                    # иначе пауза — продолжаем
                    continue
                img, pts = frame  # img - ffpyplayer.tools.Image
                # Получаем байты и размер
                try:
                    arr = img.to_bytearray()[0]
                    w, h = img.get_size()
                    mode = 'RGB'  # ffmpeg обычно отдаёт RGB24
                    # Создаём PIL Image из сырых байтов
                    pil = Image.frombuffer(mode, (w, h), arr, 'raw', mode, 0, 1)
                    # Масштабируем под экран
                    screen_w = user32.GetSystemMetrics(SM_CXSCREEN)
                    screen_h = user32.GetSystemMetrics(SM_CYSCREEN)
                    pil = pil.resize((screen_w, screen_h), Image.BILINEAR)
                    photo = ImageTk.PhotoImage(pil)
                except Exception as e:
                    logger.exception("Ошибка при обработке кадра: %s", e)
                    continue

                # Рисуем в mainloop (через after), чтобы не блокировать ffplayer
                def _draw(p=photo):
                    try:
                        if self.canvas:
                            self.canvas.delete("all")
                            self.canvas.create_image(0, 0, anchor="nw", image=p)
                            # сохраняем ссылку, иначе изображение исчезнет
                            self._img_ref = p
                    except Exception as e:
                        logger.exception("Ошибка при отрисовке кадра в tkinter: %s", e)
                # Вызов в UI-потоке
                try:
                    self.root.after(0, _draw)
                except Exception:
                    # если root уже закрыт — прерываем
                    break

                # маленькая задержка, в основном управление происходит через ffpyplayer fps
                # check stop flag
                if val == 'eof':
                    break
            logger.info("Проигрывание завершено/прервано.")
        except Exception as e:
            logger.exception("Исключение в play loop: %s", e)
        finally:
            try:
                if self._player:
                    try:
                        self._player.close_player()
                    except Exception:
                        pass
            except Exception:
                pass
            # Уничтожаем overlay в UI-потоке
            try:
                self.root.after(0, self._destroy_overlay)
            except Exception:
                self._destroy_overlay()
            self._playing.clear()
            self._stop_requested.clear()
            logger.info("Overlay уничтожен, плеер остановлен.")

    def play(self, filepath: str):
        """Запускает воспроизведение в отдельном потоке. Игнорирует новые запросы, если уже играет."""
        with self._lock:
            if self._playing.is_set():
                logger.info("Play вызван, но уже идёт воспроизведение.")
                return False
            if not os.path.isfile(filepath):
                logger.warning("Файл не найден: %s", filepath)
                return False
            self._thread = threading.Thread(target=self._play_loop, args=(filepath,), daemon=True)
            self._thread.start()
            return True

    def stop(self):
        """Запрос на остановку воспроизведения."""
        with self._lock:
            if not self._playing.is_set():
                return
            self._stop_requested.set()
            # также попытаемся закрыть player немедленно
            try:
                if self._player:
                    self._player.close_player()
            except Exception:
                pass

    def is_playing(self) -> bool:
        return self._playing.is_set()
