"""
main.py
Точка входа: настраивает логирование, создаёт Tk root и запускает GUI.
"""
import logging
import os
import sys
import tkinter as tk

from gui import ScreamerGUI
from config import ensure_dirs_and_config

LOGFILE = "log.txt"

def setup_logging():
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.FileHandler(LOGFILE, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    # console handler for debug when running from interpreter
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

def main():
    try:
        setup_logging()
        ensure_dirs_and_config()
        logging.info("Screamer started.")
        root = tk.Tk()
        app = ScreamerGUI(root)
        root.protocol("WM_DELETE_WINDOW", root.quit)
        root.mainloop()
        logging.info("Screamer exited cleanly.")
    except Exception as e:
        logging.exception("Fatal error in main: %s", e)
        try:
            import tkinter.messagebox as mb
            mb.showerror("Ошибка", f"Фатальная ошибка: {e}\nСмотри log.txt для деталей.")
        except Exception:
            pass
        sys.exit(1)

if __name__ == "__main__":
    main()
