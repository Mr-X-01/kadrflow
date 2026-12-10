"""CPU limits and GPU preferences with explicit enforcement status."""
from __future__ import annotations

import atexit
import ctypes
import json
import os
import sys
import threading
import time

from . import settings

_LOCK = threading.RLock()
_JOB = None
_CAP = 100
_THREAD = None
_STOP = threading.Event()
_STATUS = {"cpu_cap": 100, "enforced": False, "mechanism": "none", "warning": ""}


@atexit.register
def _shutdown_limiter() -> None:
    # Let the worker's finally block resume every child before normal shutdown.
    _STOP.set()
    if _THREAD is not None and _THREAD.is_alive():
        _THREAD.join(timeout=2)


def status() -> dict:
    with _LOCK:
        return dict(_STATUS)


def apply_cpu(cap: int) -> dict:
    global _JOB, _CAP, _THREAD
    cap = max(20, min(100, int(cap)))
    with _LOCK:
        _CAP = cap
        _STATUS.update(cpu_cap=cap, enforced=False, mechanism="none", warning="")
        if sys.platform == "win32":
            try:
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                from ctypes import wintypes
                kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
                kernel.CreateJobObjectW.restype = wintypes.HANDLE
                kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
                kernel.SetInformationJobObject.restype = wintypes.BOOL
                kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
                kernel.AssignProcessToJobObject.restype = wintypes.BOOL
                kernel.GetCurrentProcess.restype = wintypes.HANDLE
                kernel.CloseHandle.argtypes = [wintypes.HANDLE]
                class Rate(ctypes.Structure):
                    _fields_ = [("flags", ctypes.c_uint32), ("rate", ctypes.c_uint32)]
                if _JOB is None and cap < 100:
                    handle = kernel.CreateJobObjectW(None, None)
                    if not handle:
                        raise OSError(ctypes.get_last_error())
                    if not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
                        kernel.CloseHandle(handle)
                        raise OSError(ctypes.get_last_error())
                    _JOB = handle
                if _JOB is not None:
                    info = Rate(0x1 | 0x4 if cap < 100 else 0, cap * 100)
                    if not kernel.SetInformationJobObject(_JOB, 15, ctypes.byref(info), ctypes.sizeof(info)):
                        raise OSError(ctypes.get_last_error())
                _STATUS.update(enforced=cap < 100, mechanism="Windows Job Object")
            except (OSError, AttributeError) as exc:
                _STATUS["warning"] = f"Windows не разрешила CPU-лимит ({type(exc).__name__}). Лимит не применяется."
        elif cap < 100:
            try:
                import psutil  # noqa: F401
                if _THREAD is None or not _THREAD.is_alive():
                    _THREAD = threading.Thread(target=_child_limiter, name="cpu-limit", daemon=True)
                    _THREAD.start()
                _STATUS.update(enforced=True, mechanism="child process duty cycle",
                               warning="macOS/Linux: ограничиваются дочерние процессы; Whisper также ограничен числом потоков")
            except ImportError:
                _STATUS["warning"] = "Для лимита дочерних процессов нужен psutil"
    return status()


def _child_limiter() -> None:
    import psutil
    root = psutil.Process()
    previous = {}
    last_sample = time.monotonic()
    while not _STOP.is_set():
        cap = _CAP
        if cap >= 100:
            _STOP.wait(.2)
            previous = {}
            continue
        began = time.monotonic()
        elapsed = max(.01, began-last_sample)
        last_sample = began
        running = []
        total = 0.0
        try:
            for proc in root.children(recursive=True):
                try:
                    times = proc.cpu_times()
                    value = times.user + times.system
                    identity = (proc.pid, proc.create_time())
                    old = previous.get(identity, value)
                    total += max(0, value-old)
                    previous[identity] = value
                    running.append(proc)
                except psutil.Error:
                    continue
            rate = max(1, os.cpu_count() or 1) * cap/100
            rest = min(.4, max(0, total/rate-elapsed))
            suspended = []
            try:
                if rest > .005:
                    for proc in running:
                        try:
                            proc.suspend(); suspended.append(proc)
                        except psutil.Error:
                            pass
                    _STOP.wait(rest)
            finally:
                for proc in suspended:
                    try:
                        proc.resume()
                    except psutil.Error:
                        pass
            active = {(p.pid, p.create_time()) for p in running if p.is_running()}
            previous = {key: value for key, value in previous.items() if key in active}
        except psutil.Error:
            pass
        _STOP.wait(max(.02, .1 - (time.monotonic()-began)))


def apply_gpu() -> dict:
    preference = settings.get().get("gpu_preference", "auto")
    result = {"preference": preference, "system_preference": False, "warning": ""}
    if sys.platform == "win32":
        try:
            import winreg
            from .config import ffmpeg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences") as key:
                paths = [sys.executable, ffmpeg()]
                for path in paths:
                    path = os.path.abspath(path)
                    if preference == "auto":
                        try:
                            winreg.DeleteValue(key, path)
                        except FileNotFoundError:
                            pass
                    else:
                        value = 1 if preference == "integrated" else 2
                        winreg.SetValueEx(key, path, 0, winreg.REG_SZ, f"GpuPreference={value};")
            result["system_preference"] = True
        except (OSError, ValueError):
            result["warning"] = "Не удалось записать предпочтение GPU в Windows; порядок энкодеров всё равно изменён"
    else:
        result["warning"] = "Предпочтение меняет порядок доступных энкодеров; выбор физического адаптера выполняет драйвер"
    return result


def adapters() -> list[dict]:
    from . import utils
    try:
        if sys.platform == 'win32':
            result = utils.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_VideoController | Select-Object Name,AdapterCompatibility,PNPDeviceID | ConvertTo-Json -Compress'], timeout=15)
            rows = json.loads(result.stdout or '[]')
            if isinstance(rows, dict): rows = [rows]
            return [{'name':str(row.get('Name','')),'vendor':str(row.get('AdapterCompatibility','')),
                     'id':str(row.get('PNPDeviceID',''))} for row in rows if isinstance(row,dict)]
        if sys.platform == 'darwin':
            result = utils.run(['system_profiler','SPDisplaysDataType','-json'], timeout=20)
            rows = json.loads(result.stdout or '{}').get('SPDisplaysDataType',[])
            return [{'name':str(row.get('sppci_model') or row.get('_name') or ''),
                     'vendor':str(row.get('spdisplays_vendor') or ''),'id':str(index)}
                    for index,row in enumerate(rows)]
    except (OSError,ValueError):
        pass
    return []
