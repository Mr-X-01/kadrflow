"""Explicit, background downloads from the model repositories used by faster-whisper."""
from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import settings
from .config import MODELS_DIR, WHISPER_LOCAL_DIR, WHISPER_MODEL

router = APIRouter(prefix="/api/models")
NAMES = ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo")
ROOT = MODELS_DIR / "downloaded"
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="model-download")
_LOCK = threading.RLock()
_STATE = {}


def selected() -> str:
    name = os.environ.get("KADRFLOW_WHISPER") or settings.get().get("asr_model") or WHISPER_MODEL
    return name if name in NAMES else "small"


def reference() -> str:
    name = selected()
    if name == "small" and WHISPER_LOCAL_DIR and (Path(WHISPER_LOCAL_DIR) / "model.bin").is_file():
        return WHISPER_LOCAL_DIR
    local = ROOT / name
    if ready(local):
        return str(local)
    return name


def ready(path: Path) -> bool:
    try:
        return ((path / "model.bin").stat().st_size > 1024 * 1024 and
                (path / "config.json").is_file() and (path / "tokenizer.json").is_file())
    except OSError:
        return False


def cached(name: str) -> bool:
    if name == "small" and WHISPER_LOCAL_DIR and ready(Path(WHISPER_LOCAL_DIR)):
        return True
    if ready(ROOT / name):
        return True
    from faster_whisper.utils import _MODELS
    repo = _MODELS.get(name, "")
    directory = MODELS_DIR / ("models--" + repo.replace("/", "--"))
    return any(ready(path) for path in directory.glob("snapshots/*"))


@router.get("")
def catalog():
    with _LOCK:
        states = dict(_STATE)
    return {"selected": selected(), "engine": settings.get().get("asr_engine", "auto"),
            "models": [{"name": name, "cached": cached(name),
                        **states.get(name, {})} for name in NAMES]}


class ModelIn(BaseModel):
    name: str


def _download(name: str) -> None:
    with _LOCK:
        _STATE[name] = {"status": "downloading"}
    try:
        from faster_whisper.utils import _MODELS
        from huggingface_hub import HfApi, snapshot_download
        repo = _MODELS[name]
        revision = HfApi().model_info(repo).sha
        folder = ROOT / name
        snapshot_download(repo, revision=revision, local_dir=str(folder),
                          allow_patterns=["model.bin", "config.json", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"])
        if not ready(folder):
            raise ValueError("Incomplete model")
        (folder / "source.json").write_text(json.dumps({"repo": repo, "revision": revision}), encoding="utf-8")
        with _LOCK:
            _STATE[name] = {"status": "ready"}
    except Exception:
        with _LOCK:
            _STATE[name] = {"status": "error", "error": "Не удалось скачать модель. Проверьте сеть и свободное место."}


@router.post("/download")
def download(body: ModelIn):
    if body.name not in NAMES:
        raise HTTPException(400, "Неизвестная модель")
    with _LOCK:
        if _STATE.get(body.name, {}).get("status") in ("queued", "downloading"):
            return {"status": "queued"}
        _STATE[body.name] = {"status": "queued"}
        _POOL.submit(_download, body.name)
    return {"status": "downloading"}


@router.post("/select")
def select(body: ModelIn):
    if body.name not in NAMES:
        raise HTTPException(400, "Неизвестная модель")
    from . import db, jobs
    if any(jobs.is_running(project["id"]) for project in db.list_projects(100)):
        raise HTTPException(409, "Дождитесь завершения обработки перед сменой модели")
    if not cached(body.name):
        raise HTTPException(400, "Сначала скачайте модель")
    settings.update({"asr_model": body.name})
    return {"selected": selected(), "environment_override": bool(os.environ.get("KADRFLOW_WHISPER"))}
