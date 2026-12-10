"""Native whisper.cpp CLI adapter with token timing and automatic CPU retry."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from . import resources, utils
from .config import MODELS_DIR, ffmpeg

REVISION = "5359861c739e955e79d9a303bcbc70fb988958b1"
MODELS = {
    "tiny": ("ggml-tiny-q5_1.bin", "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7"),
    "base": ("ggml-base-q5_1.bin", "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"),
    "small": ("ggml-small-q5_1.bin", "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"),
    "medium": ("ggml-medium-q5_0.bin", "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f"),
    "large-v3": ("ggml-large-v3-q5_0.bin", "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1"),
    "large-v3-turbo": ("ggml-large-v3-turbo-q5_0.bin", "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
}
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def binaries() -> list[tuple[Path, bool]]:
    override = os.environ.get("KADRFLOW_WHISPER_CPP", "")
    if override:
        path = Path(override)
        return [(path, False), (path, True)] if path.is_file() else []
    folders = [ROOT / "whisper", ROOT / "build" / "whisper-bundle"]
    result = []
    filename = "whisper-cli.exe" if sys.platform == "win32" else "whisper-cli"
    for folder in folders:
        gpu = folder / ("vulkan" if sys.platform == "win32" else "metal") / filename
        cpu = folder / "cpu" / filename
        if gpu.is_file():
            result.append((gpu, False))
            if sys.platform != "win32":
                result.append((gpu, True))
        if cpu.is_file():
            result.append((cpu, True))
        if result:
            break
    return result


def model_path(name: str) -> Path | None:
    filename = MODELS[name][0]
    for candidate in (MODELS_DIR / "ggml" / filename,
                      ROOT / "models" / "whisper-cpp" / filename,
                      ROOT / "build" / "ggml-models" / filename):
        if candidate.is_file() and candidate.stat().st_size > 1024*1024:
            return candidate
    return None


def download_model(name: str, folder: Path | None = None) -> Path:
    from huggingface_hub import hf_hub_download
    filename, expected = MODELS[name]
    target_folder = folder or MODELS_DIR / "ggml"
    path = Path(hf_hub_download("ggerganov/whisper.cpp", filename, revision=REVISION,
                                 local_dir=str(target_folder)))
    hasher = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1024*1024):
            hasher.update(chunk)
    if hasher.hexdigest() != expected:
        path.unlink(missing_ok=True)
        raise ValueError("Контрольная сумма модели whisper.cpp не совпала")
    return path


def parse_result(data: dict, offset: float = 0, duration: float = float('inf')) -> list[dict]:
    result = []
    for segment in data.get("transcription", []):
        try:
            a, b = [float(segment["offsets"][key])/1000 for key in ("from", "to")]
        except (KeyError, TypeError, ValueError):
            continue
        text = str(segment.get("text", "")).strip()
        if not text or not all(math.isfinite(value) for value in (a, b)) or b <= a:
            continue
        a, b = max(0, a), min(duration, b)
        if b <= a:
            continue
        words = []
        for token in segment.get("tokens", []):
            raw = str(token.get("text", ""))
            if not raw.strip() or raw.lstrip().startswith("[_") or raw.lstrip().startswith("<|"):
                continue
            try:
                start, end = [float(token["offsets"][key])/1000 for key in ("from", "to")]
            except (KeyError, TypeError, ValueError):
                continue
            if not all(math.isfinite(value) for value in (start, end)):
                continue
            start, end = max(a, start), min(b, end)
            if end <= start:
                continue
            if words and not raw[0].isspace():
                words[-1]["word"] += raw.strip()
                words[-1]["end"] = max(words[-1]["end"], offset+end)
            else:
                words.append({"word": raw.strip(), "start": offset+start, "end": offset+end})
        if not words:
            tokens = text.split()
            step = (b-a)/len(tokens)
            words = [{"word": word, "start": offset+a+index*step, "end": offset+a+(index+1)*step}
                     for index, word in enumerate(tokens)]
        result.append({"start": offset+a, "end": offset+b, "text": text, "words": words,
                       "quality": {"avg_logprob": 0.0, "engine": "whisper.cpp"}})
    return result


def _invoke(command: list[str], duration: float, on_progress=None) -> int:
    process = subprocess.Popen(resources.wrap_nice(command), stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, text=True, errors='replace', **utils.subprocess_kwargs())
    limit = max(120, duration*2)
    def kill():
        try:
            if process.poll() is None: process.kill()
        except OSError:
            pass
    timer = threading.Timer(limit, kill)
    timer.daemon = True
    timer.start()
    last_progress = -1
    try:
        assert process.stderr is not None
        for line in process.stderr:
            match = re.search(r'progress\s*=\s*(\d+)%', line)
            if match:
                percent = int(match.group(1))
                if percent > last_progress:
                    last_progress = percent
                    timer.cancel()
                    timer = threading.Timer(limit, kill)
                    timer.daemon = True; timer.start()
                if on_progress:
                    on_progress(min(1.0, percent/100))
        return process.wait()
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill(); process.wait()
        if process.stderr:
            process.stderr.close()


def _run(wav: Path, model: Path, prefix: Path, language: str | None, duration: float, on_progress=None,
         detect_only: bool = False) -> tuple[dict, str]:
    failures = []
    for binary, cpu in binaries():
        prefix.with_suffix('.json').unlink(missing_ok=True)
        command = [str(binary), "-m", str(model), "-f", str(wav), "-l", language or "auto",
                   "-ojf", "-of", str(prefix), "-t", str(resources.whisper_threads()), "-pp"]
        if cpu:
            command.append("-ng")
        if detect_only:
            command.append("-dl")
        try:
            returncode = _invoke(command, duration, on_progress)
            output = prefix.with_suffix('.json')
            if returncode == 0 and output.is_file():
                data = json.loads(output.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data, "cpu" if cpu else ("vulkan" if sys.platform == "win32" else "metal")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        failures.append(binary.name + (" CPU" if cpu else " GPU"))
    raise utils.MediaError("whisper.cpp не смог обработать звук; попытки: " + ', '.join(failures))


def transcribe(wav: Path, name: str, duration: float, language: str | None = None,
               on_progress=None) -> dict:
    model = model_path(name)
    if model is None or not binaries():
        raise utils.MediaError("Движок или модель whisper.cpp не установлены")
    started = time.monotonic()
    segments, languages, devices = [], {}, set()
    with TemporaryDirectory(prefix='cpp-', dir=str(wav.parent)) as tmp:
        work = Path(tmp)
        # Bounded WAV chunks also limit native CLI memory on multi-hour recordings.
        count = max(1, math.ceil(duration/300))
        detected = language
        if not detected:
            # Reuse the two-excerpt policy without loading a second Whisper model.
            from .transcribe import _detect_spoken_language
            class Detector:
                def detect_language(self, audio, **kwargs):
                    import numpy as np
                    from faster_whisper.vad import get_speech_timestamps
                    spans = get_speech_timestamps(audio)
                    if not spans:
                        raise ValueError('No speech in excerpt')
                    voice = np.concatenate([audio[item['start']:item['end']] for item in spans])[:16000*30]
                    path = work/'language.wav'
                    with wave.open(str(path), 'wb') as out:
                        out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000)
                        out.writeframes((np.clip(voice,-1,1)*32767).astype('<i2').tobytes())
                    result, _ = _run(path, model, work/'language-result', None, len(voice)/16000,
                                     detect_only=True)
                    code = result.get('result', {}).get('language')
                    if not isinstance(code, str) or not re.fullmatch('[a-z]{2,3}', code):
                        raise ValueError('No detected language')
                    return code, 1.0, [(code,1.0)]
            detected, _ = _detect_spoken_language(Detector(), wav, duration)
        for index in range(count):
            offset = index*300
            length = min(300, duration-offset)
            chunk = work/f'audio-{index}.wav'
            process = utils.run([ffmpeg(), '-y', '-v', 'error',
                '-ss', str(offset), '-i', str(wav), '-t', str(length), '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(chunk)], timeout=120)
            if process.returncode:
                raise utils.MediaError('Не удалось подготовить звук для whisper.cpp')
            if on_progress:
                on_progress(offset/max(1,duration), f'Распознавание whisper.cpp · {index+1}/{count}')
            callback = (lambda value: on_progress(min(.99,(offset+value*length)/max(1,duration)),
                                                 f'Распознавание whisper.cpp · {index+1}/{count}')) if on_progress else None
            data, device = _run(chunk, model, work/f'result-{index}', detected, length, callback)
            devices.add(device)
            part = parse_result(data, offset, length)
            from .transcribe import _wrong_script
            if detected and _wrong_script(part, detected):
                retry, retry_device = _run(chunk, model, work/f'retry-{index}', detected, length, callback)
                retried = parse_result(retry, offset, length)
                if retried and not _wrong_script(retried, detected):
                    data, part = retry, retried
                    devices.add(retry_device)
            lang = data.get('result', {}).get('language')
            if isinstance(lang, str):
                languages[lang] = languages.get(lang, 0) + sum(len(item['text']) for item in part)
                if not detected and part:
                    detected = lang
            segments.extend(part)
            chunk.unlink(missing_ok=True)
            if on_progress:
                on_progress(min(.99, (index+1)/count), f'Распознавание whisper.cpp · {index+1}/{count}')
    if not segments:
        raise utils.MediaError('whisper.cpp не нашёл речи')
    return {'language': language or (max(languages,key=languages.get) if languages else 'auto'),
            'duration': duration, 'segments': segments, 'engine': f'whisper.cpp-{name}',
            'took': round(time.monotonic()-started, 1), 'quality': {'requested_devices': sorted(devices)}}
