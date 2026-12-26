#!/usr/bin/env python3
"""Elf on the Sprite — HTTP server for Pip, the tiny personal agent.

Python standard library only.  Serves the single-page UI and a small JSON API:

    GET  /                the UI
    GET  /health          liveness probe
    GET  /api/state       everything the UI renders (tasks, dispatch, connector, sprite facts)
    POST /api/chat        {"message": "..."} → Pip's reply + the agent trace
    POST /api/tasks       {"text": "..."} → add to the List (understands "by Dec 30")
    POST /api/tasks/toggle {"id": 3} → strike off / put back
    POST /api/tasks/delete {"id": 3}
    POST /api/dispatch    build today's dispatch now (List + GitHub connector)
    POST /api/pulse       GitHub pulse through the Sprites connector gateway

The server is meant to run as the Sprite's `http` service on port 8080.
"""
from __future__ import annotations

import json
import os
import sys
import time as _time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from elf_agent import build_dispatch, dispatch_text, handle_message, parse_due
from elf_connector import Connectors
from elf_store import Store, now_iso, now_kst, read_boot_id, read_uptime_s

STATIC_DIR = Path(__file__).resolve().parent / "static"
PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "0.0.0.0")

store = Store()
conns = Connectors(handle=os.environ.get("ELF_GITHUB_HANDLE", "Hoya1203"))

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}


def ensure_boot() -> None:
    """Remember every kernel boot id we have seen — proof the disk persists."""
    bid = read_boot_id()
    if not bid:
        return
    st = store.load()
    if any(b.get("boot_id") == bid for b in st.get("boots", [])):
        return

    def _apply(state):
        boots = state.setdefault("boots", [])
        if not any(b.get("boot_id") == bid for b in boots):
            boots.append({"boot_id": bid, "first_seen": now_iso()})
            del boots[:-20]

    store.update(_apply)


WAKE_GAP_S = 60  # a request after this much quiet counts as a wake from sleep


def note_request() -> None:
    """Count wakes: a request that arrives after the Sprite was quiet (asleep)."""
    now = _time.time()
    st = store.load()
    last = st.get("last_request_ts")
    wake = last is None or (now - float(last)) >= WAKE_GAP_S

    def _apply(state):
        state["last_request_ts"] = now
        if wake:
            state["wakes"] = int(state.get("wakes") or 0) + 1
            state["last_wake_at"] = now_iso()

    store.update(_apply)


def snapshot() -> dict:
    ensure_boot()
    note_request()
    st = store.load()
    gh = conns.github_status()
    fly = conns.fly_status()
    tasks = st.get("tasks", [])
    open_tasks = [t for t in tasks if not t.get("done")]
    return {
        "ok": True,
        "now_kst": now_kst().strftime("%Y-%m-%d %H:%M KST"),
        "now_iso": now_iso(),
        "sprite": {
            "name": os.environ.get("ELF_SPRITE_NAME", "elf"),
            "boot_id": (read_boot_id() or "")[:8],
            "boots": len(st.get("boots", [])),
            "wakes": int(st.get("wakes") or 0),
            "last_wake_at": st.get("last_wake_at"),
            "boots_seen": [
                {"boot_id": b["boot_id"][:8], "first_seen": b["first_seen"]}
                for b in st.get("boots", [])
            ],
            "uptime_s": read_uptime_s(),
            "host": os.environ.get("ELF_PUBLIC_HOST", "elf-caktm.sprites.app"),
        },
        "handle": st.get("handle"),
        "tasks": tasks,
        "facts": st.get("facts", []),
        "dispatch": st.get("dispatch"),
        "connector": {
            "github": gh,
            "fly": fly,
            "recent_calls": (st.get("connector_log") or [])[-8:],
        },
        "stats": {
            "turns": st.get("turns", 0),
            "open": len(open_tasks),
            "done": len(tasks) - len(open_tasks),
            "facts": len(st.get("facts", [])),
        },
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "PipElf/1.0"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------ utils
    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass

    def _json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _read_json(self, limit: int = 16_384) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > limit:
            return {}
        raw = self.rfile.read(n)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def log_message(self, fmt: str, *args) -> None:  # quieter logs for the Sprite
        sys.stdout.write("%s - %s\n" % (self.address_string(), fmt % args))
        sys.stdout.flush()

    # ------------------------------------------------------------------ routes
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in STATIC:
            name, ctype = STATIC[path]
            fp = STATIC_DIR / name
            if not fp.exists():
                self._json({"ok": False, "error": "not found"}, 404)
                return
            self._send(200, fp.read_bytes(), ctype, {"Cache-Control": "no-cache"})
            return
        if path == "/health":
            self._json({"ok": True, "service": "elf-on-the-sprite", "time": now_iso()})
            return
        if path == "/api/state":
            self._json(snapshot())
            return
        if path == "/api/connector/status":
            self._json({"ok": True, "github": conns.github_status()})
            return
        self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        data = self._read_json()

        if path == "/api/chat":
            message = str(data.get("message") or "").strip()[:500]
            if not message:
                self._json({"ok": False, "error": "empty message"}, 400)
                return
            result = handle_message(message, store, conns)

            def _tick(st):
                st["turns"] = int(st.get("turns") or 0) + 1
                st["last_seen"] = now_iso()

            store.update(_tick)
            self._json({"ok": True, **result, "state": snapshot()})
            return

        if path == "/api/tasks":
            text = str(data.get("text") or "").strip()[:200]
            if not text:
                self._json({"ok": False, "error": "empty task"}, 400)
                return
            today = now_kst().date()
            clean, due = parse_due(text, today)
            if not clean:
                clean, due = text, None
            result = handle_message(f"add {clean}" + (f" by {due.isoformat()}" if due else ""), store, conns)
            self._json({"ok": True, **result, "state": snapshot()})
            return

        if path == "/api/tasks/toggle":
            try:
                tid = int(data.get("id"))
            except (TypeError, ValueError):
                self._json({"ok": False, "error": "bad id"}, 400)
                return

            def _toggle(st):
                for t in st.get("tasks", []):
                    if t["id"] == tid:
                        t["done"] = not t.get("done")
                        t["done_at"] = now_iso() if t["done"] else None
                        return t
                return None

            t = store.update(_toggle)
            if not t:
                self._json({"ok": False, "error": "task not found"}, 404)
                return
            self._json({"ok": True, "task": t, "state": snapshot()})
            return

        if path == "/api/tasks/delete":
            try:
                tid = int(data.get("id"))
            except (TypeError, ValueError):
                self._json({"ok": False, "error": "bad id"}, 400)
                return

            def _delete(st):
                before = len(st.get("tasks", []))
                st["tasks"] = [t for t in st.get("tasks", []) if t["id"] != tid]
                return before - len(st["tasks"])

            removed = store.update(_delete)
            if not removed:
                self._json({"ok": False, "error": "task not found"}, 404)
                return
            self._json({"ok": True, "removed": tid, "state": snapshot()})
            return

        if path == "/api/dispatch":
            d = build_dispatch(store, conns, trigger=str(data.get("trigger") or "on demand")[:20])
            self._json({"ok": True, "dispatch": d, "reply": dispatch_text(d), "state": snapshot()})
            return

        if path == "/api/pulse":
            gh = conns.github_pulse(str(data.get("handle") or "") or None)
            for c in gh.get("calls", []):
                store.log_connector({"ts": now_iso(), "tool": "github.pulse", **c})
            self._json({"ok": True, "github": gh, "state": snapshot()})
            return

        self._json({"ok": False, "error": "not found"}, 404)


def main() -> None:
    ensure_boot()
    ThreadingHTTPServer.allow_reuse_address = True
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Pip the elf is awake on http://{HOST}:{PORT} (data: {store.dir})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
