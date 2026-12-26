"""Tiny persistent state store for Pip the elf.

Everything the elf knows lives in one JSON file on the Sprite's durable disk:
tasks ("the List"), remembered facts, the latest dispatch, connector call log
and the boot ids the Sprite has woken up with.  The disk survives sleep and
restart, so the elf remembers even when the VM is warm-stopped.

Writes are atomic (write to a temp file, then os.replace) and guarded by an
flock so the HTTP server and the scheduled dispatch job can share the file.
"""
from __future__ import annotations

import fcntl
import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
DATA_DIR = Path(os.environ.get("ELF_DATA_DIR", ROOT_DIR / "data"))
STATE_PATH = DATA_DIR / "state.json"
LOCK_PATH = DATA_DIR / ".lock"

DEFAULT_HANDLE = os.environ.get("ELF_GITHUB_HANDLE", "Hoya1203")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_kst() -> datetime:
    return datetime.now(KST)


def default_state() -> dict:
    return {
        "version": 1,
        "created_at": now_iso(),
        "handle": DEFAULT_HANDLE,
        "next_task_id": 1,
        "next_fact_id": 1,
        "tasks": [],
        "facts": [],
        "dispatch": None,
        "connector_log": [],
        "boots": [],
        "wakes": 0,
        "last_request_ts": None,
        "last_wake_at": None,
        "turns": 0,
        "last_seen": None,
    }


def read_boot_id() -> str | None:
    """The kernel boot id changes when the Sprite gets a fresh VM."""
    for p in ("/proc/sys/kernel/random/boot_id",):
        try:
            v = Path(p).read_text().strip()
            if v:
                return v
        except OSError:
            pass
    return None


def read_uptime_s() -> int | None:
    try:
        return int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        return None


class Store:
    """Thread-safe + process-safe JSON state on disk."""

    def __init__(self, data_dir: str | os.PathLike | None = None):
        self.dir = Path(data_dir) if data_dir else DATA_DIR
        self.path = self.dir / "state.json"
        self.lock_path = self.dir / ".lock"
        self._tlock = threading.RLock()
        self.dir.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _locked(self):
        with self._tlock:
            self.lock_path.touch(exist_ok=True)
            fh = open(self.lock_path, "r+")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
                fh.close()

    def _read(self) -> dict:
        if not self.path.exists():
            return default_state()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return default_state()
            base = default_state()
            for k, v in base.items():
                data.setdefault(k, v)
            return data
        except (OSError, json.JSONDecodeError):
            # Never lose the old file silently: keep a copy beside it.
            try:
                self.path.replace(self.path.with_suffix(".json.corrupt"))
            except OSError:
                pass
            return default_state()

    def _write(self, state: dict) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def load(self) -> dict:
        with self._locked():
            return self._read()

    def update(self, fn):
        """Run fn(state) under the lock, persist the result and return fn's value."""
        with self._locked():
            state = self._read()
            result = fn(state)
            self._write(state)
            return result

    def log_connector(self, entry: dict) -> None:
        def _apply(st):
            log = st.setdefault("connector_log", [])
            log.append(entry)
            del log[:-24]  # keep the last 24 calls
        self.update(_apply)
