"""
config.py
Управление конфигурацией (чтение/запись config.json), проверка папки video.
"""
import json
import os
from typing import Dict, Any

DEFAULT_CONFIG = {
    "video_folder": "./video",
    "selected_mode": "random",   # "random" или "file"
    "selected_file": "",
    "chance_seconds": 6969
}

CONFIG_NAME = "config.json"


def ensure_dirs_and_config():
    """Создаёт video/ и config.json при их отсутствии."""
    cfg_path = os.path.join(os.getcwd(), CONFIG_NAME)
    video_dir = os.path.join(os.getcwd(), DEFAULT_CONFIG["video_folder"])
    if not os.path.isdir(video_dir):
        os.makedirs(video_dir, exist_ok=True)
    if not os.path.isfile(cfg_path):
        save_config(DEFAULT_CONFIG)
    return cfg_path


def load_config() -> Dict[str, Any]:
    """Загружает config.json, возвращает дефолт при ошибке."""
    cfg_path = os.path.join(os.getcwd(), CONFIG_NAME)
    if not os.path.isfile(cfg_path):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Простая валидация / заполнение пропущенных полей
        for k, v in DEFAULT_CONFIG.items():
            if k not in data:
                data[k] = v
        return data
    except Exception:
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()


def save_config(obj: Dict[str, Any]):
    """Сохраняет config.json атомарно."""
    cfg_path = os.path.join(os.getcwd(), CONFIG_NAME)
    tmp = cfg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, cfg_path)
