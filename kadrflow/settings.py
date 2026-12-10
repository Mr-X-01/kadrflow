"""Пользовательские настройки приложения (data/settings.json).

Храним только то, что человек выбирает сам:
  * encoder — "auto" | "gpu" | "cpu": чем кодировать клипы;
  * download_dir — куда складывать скачанные исходники;
  * clips_dir — куда сохранять готовые клипы;
  * ask_folder — спрашивать папку при каждом сохранении.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict

from .config import DATA_DIR

SETTINGS_FILE = DATA_DIR / "settings.json"
DEFAULTS: Dict[str, Any] = {
    "encoder": "auto",          # auto = GPU, если железо умеет; cpu = всегда libx264
    "download_dir": "",
    "clips_dir": "",
    "ask_folder": True,
    "cpu_cap": 100,
    "gpu_preference": "auto",
    "asr_model": "small",
    "asr_engine": "auto",
    "render_power": 100,
}
_LOCK = threading.Lock()


def _load() -> Dict[str, Any]:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**DEFAULTS, **data}
    except (OSError, ValueError):
        pass
    return dict(DEFAULTS)


def _save(data: Dict[str, Any]) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get() -> Dict[str, Any]:
    with _LOCK:
        data = _load()
    # пустые папки не отдаём как валидные пути
    for key in ("download_dir", "clips_dir"):
        value = str(data.get(key) or "")
        data[key] = value if value and Path(value).is_dir() else ""
    return data


def encoder_mode() -> str:
    """auto | gpu | cpu — с учётом переменной окружения как оверрайда."""
    env = os.environ.get("KADRFLOW_HW_ENCODE", "").strip().lower()
    if env in ("0", "false", "no", "off"):
        return "cpu"
    if env in ("1", "true", "yes", "on"):
        return "gpu"
    mode = str(get().get("encoder") or "auto")
    return mode if mode in ("auto", "gpu", "cpu") else "auto"


def update(patch: Dict[str, Any]) -> Dict[str, Any]:
    with _LOCK:
        data = _load()
        if "encoder" in patch and patch["encoder"] in ("auto", "gpu", "cpu"):
            data["encoder"] = patch["encoder"]
        for key in ("download_dir", "clips_dir"):
            if key in patch:
                value = str(patch[key] or "").strip()
                data[key] = value
        if "ask_folder" in patch:
            data["ask_folder"] = bool(patch["ask_folder"])
        if "cpu_cap" in patch:
            data["cpu_cap"] = max(20, min(100, int(patch["cpu_cap"])))
        if "render_power" in patch:
            data["render_power"] = max(25, min(100, int(patch["render_power"])))
        if patch.get("gpu_preference") in ("auto", "integrated", "discrete"):
            data["gpu_preference"] = patch["gpu_preference"]
        if patch.get("asr_model") in ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"):
            data["asr_model"] = patch["asr_model"]
        if patch.get("asr_engine") in ("auto", "faster-whisper", "whisper.cpp"):
            data["asr_engine"] = patch["asr_engine"]
        _save(data)
    return get()
