"""ZeroManaHQ — Hardware-Aware Job Queue & Resource Monitor.

Tailored for local creator workstations (e.g., 16-thread CPU, 7.7 GB RAM, RTX 3050 6 GB):
- Sequential background job queue prevents concurrent FFmpeg/Whisper OOM crashes
- Live progress parsing & subprocess cancellation
- Persistent job history (`cache/jobs_history.json`)
- Zero-dependency Windows/cross-platform CPU, RAM, Disk, & NVIDIA GPU health telemetry
"""

from __future__ import annotations

import ctypes
import gc
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app_paths import REPO_ROOT

CACHE_DIR = REPO_ROOT / "cache"
JOBS_HISTORY_PATH = CACHE_DIR / "jobs_history.json"

_GPU_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _get_memory_stats() -> dict[str, Any]:
    """Read system RAM usage via Win32 GlobalMemoryStatusEx (or safe fallback)."""
    if os.name == "nt":
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_gb = round(stat.ullTotalPhys / (1024**3), 1)
                free_gb = round(stat.ullAvailPhys / (1024**3), 1)
                return {
                    "ram_total_gb": total_gb,
                    "ram_free_gb": free_gb,
                    "ram_used_pct": int(stat.dwMemoryLoad),
                }
        except Exception:
            pass
    return {"ram_total_gb": 0.0, "ram_free_gb": 0.0, "ram_used_pct": 0}


def _get_nvidia_gpu_stats(ttl_sec: float = 8.0) -> dict[str, Any]:
    """Query local NVIDIA GPU name & free VRAM via nvidia-smi (cached for ttl_sec)."""
    now = time.monotonic()
    if _GPU_CACHE["data"] is not None and (now - _GPU_CACHE["ts"]) < ttl_sec:
        return dict(_GPU_CACHE["data"])

    info = {"gpu_name": "CPU Only", "gpu_vram_total_mb": 0, "gpu_vram_free_mb": 0, "gpu_util_pct": 0}
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            res = subprocess.run(
                [smi, "--query-gpu=name,memory.total,memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 4:
                    info = {
                        "gpu_name": parts[0],
                        "gpu_vram_total_mb": int(float(parts[1])),
                        "gpu_vram_free_mb": int(float(parts[2])),
                        "gpu_util_pct": int(float(parts[3])),
                    }
        except Exception:
            pass

    _GPU_CACHE["ts"] = now
    _GPU_CACHE["data"] = info
    return dict(info)


def get_system_health(nvenc_ready: bool = False) -> dict[str, Any]:
    """Return real-time CPU, RAM, Disk, and RTX GPU health telemetry."""
    du = shutil.disk_usage(str(REPO_ROOT))
    free_gb = round(du.free / (1024**3), 1)
    total_gb = round(du.total / (1024**3), 1)
    mem = _get_memory_stats()
    gpu = _get_nvidia_gpu_stats()
    cuda_whisper = False
    try:
        import ctranslate2

        cuda_whisper = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        cuda_whisper = False

    ram_total = float(mem.get("ram_total_gb", 0.0) or 0.0)
    ram_free = float(mem.get("ram_free_gb", 0.0) or 0.0)
    return {
        "cpu_threads": os.cpu_count() or 4,
        **mem,
        "disk_free_gb": free_gb,
        "disk_total_gb": total_gb,
        "disk_low": free_gb < 2.5,
        "low_ram_mode": 0 < ram_free < 2.0,
        "device_profile": "8gb-rtx-optimized" if (0 < ram_total <= 9.0 and nvenc_ready) else ("rtx-accelerated" if nvenc_ready else "standard"),
        **gpu,
        "nvenc_ready": nvenc_ready,
        "cuda_whisper": cuda_whisper,
    }


def _estimate_progress_from_line(line: str, cur_pct: int) -> int:
    """Derive rough progress percentage from pipeline logs & FFmpeg status output."""
    low = line.lower()
    if "[hermes][step 1]" in low or "[ai study]" in low:
        return max(cur_pct, 18)
    if "[hermes][step 2]" in low or "[mangaconverter]" in low:
        return max(cur_pct, 36)
    if "[hermes][step 3]" in low or "[auto captions]" in low:
        return max(cur_pct, 55)
    if "time=" in low and "bitrate=" in low:
        m = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", low)
        if m:
            sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            return max(cur_pct, min(92, 60 + int(sec * 1.1)))
    if "[transformer] rendered" in low or "[hermes][step 4]" in low:
        return max(cur_pct, 95)
    return cur_pct


class JobManager:
    """Sequential background job runner with live progress, cancellation, and persistent history."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._active_proc: subprocess.Popen[str] | None = None
        self._cancel_requested = False
        self._state: dict[str, Any] = {
            "id": "",
            "running": False,
            "action": "idle",
            "status": "idle",
            "progress": 0,
            "log": "",
            "result": None,
            "queued": [],
        }
        self._history: list[dict[str, Any]] = self._load_history()
        self._worker_thread = threading.Thread(target=self._loop, daemon=True)
        self._worker_thread.start()

    def _load_history(self) -> list[dict[str, Any]]:
        if JOBS_HISTORY_PATH.exists():
            try:
                data = json.loads(JOBS_HISTORY_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data[:20]
            except Exception:
                pass
        return []

    def _save_history(self) -> None:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            JOBS_HISTORY_PATH.write_text(json.dumps(self._history[:20], indent=2), encoding="utf-8")
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._state,
                "queued": list(self._state["queued"]),
                "queue_len": len(self._state["queued"]),
                "history": list(self._history[:12]),
            }

    def enqueue_subprocess(self, action: str, cmd: list[str], cwd: Path = REPO_ROOT, label: str = "") -> str:
        job_id = f"{action}_{int(time.time() * 1000)}"
        item = {
            "id": job_id,
            "kind": "subprocess",
            "action": action,
            "label": label or action,
            "cmd": cmd,
            "cwd": cwd,
            "initial_log": f"$ {' '.join(cmd)}\n",
        }
        self._enqueue(item)
        return job_id

    def enqueue_task(
        self,
        action: str,
        initial_log: str,
        fn: Callable[[], tuple[dict[str, Any] | None, str]],
        label: str = "",
    ) -> str:
        job_id = f"{action}_{int(time.time() * 1000)}"
        item = {
            "id": job_id,
            "kind": "callable",
            "action": action,
            "label": label or action,
            "fn": fn,
            "initial_log": initial_log,
        }
        self._enqueue(item)
        return job_id

    def _enqueue(self, item: dict[str, Any]) -> None:
        with self._lock:
            self._state["queued"].append({"id": item["id"], "action": item["action"], "label": item["label"]})
        self._queue.put(item)

    def cancel_current(self) -> dict[str, Any]:
        with self._lock:
            if not self._state["running"]:
                return {"ok": False, "detail": "No running job to cancel."}
            self._cancel_requested = True
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        return {"ok": True}

    def _loop(self) -> None:
        while True:
            item = self._queue.get()
            started_at = datetime.now(timezone.utc).isoformat()
            with self._lock:
                self._cancel_requested = False
                self._state["queued"] = [q for q in self._state["queued"] if q["id"] != item["id"]]
                self._state.update({
                    "id": item["id"],
                    "running": True,
                    "action": item["action"],
                    "status": "running",
                    "progress": 8,
                    "log": item.get("initial_log", ""),
                    "result": None,
                })

            final_status = "done"
            try:
                if item["kind"] == "subprocess":
                    popen_kwargs: dict[str, Any] = {
                        "cwd": str(item["cwd"]),
                        "stdout": subprocess.PIPE,
                        "stderr": subprocess.STDOUT,
                        "text": True,
                        "encoding": "utf-8",
                        "errors": "replace",
                    }
                    if os.name == "nt":
                        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    proc = subprocess.Popen(item["cmd"], **popen_kwargs)
                    with self._lock:
                        self._active_proc = proc
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        with self._lock:
                            self._state["log"] = str(self._state["log"])[-22000:] + line
                            self._state["progress"] = _estimate_progress_from_line(line, int(self._state["progress"]))
                    rc = proc.wait()
                    with self._lock:
                        self._active_proc = None
                        cancelled = self._cancel_requested
                    final_status = "cancelled" if cancelled else ("done" if rc == 0 else f"failed (exit {rc})")
                else:
                    res, done_log = item["fn"]()
                    with self._lock:
                        self._state["result"] = res
                        self._state["log"] += done_log
                        self._state["progress"] = 100
                    final_status = "done"
            except Exception as exc:
                final_status = f"error: {exc}"
                with self._lock:
                    self._state["log"] += f"[{item['action']}] Error: {exc}\n"

            with self._lock:
                self._active_proc = None
                self._state["running"] = False
                self._state["status"] = final_status
                self._state["progress"] = 100 if final_status == "done" else self._state["progress"]
                self._history.insert(0, {
                    "id": item["id"],
                    "action": item["action"],
                    "label": item["label"],
                    "status": final_status,
                    "started_at": started_at,
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                })
                self._history = self._history[:20]
                self._save_history()
            gc.collect()
            self._queue.task_done()
