"""Sprites connector client.

Pip never holds a GitHub token.  Every GitHub call goes to the Sprites
connector gateway on the Sprite's private bridge:

    http://sprite.internal/v1/gateway/github/<connection_id>/<path>

The platform checks which Sprite is calling, applies the connector's access
policy, attaches the stored credential and forwards the request to
api.github.com.  On Sprites 2 the gateway URL for a provider is discovered
from  GET http://sprite.internal/v1/gateway/list  (or `sprite-env connectors
find github`).
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

GATEWAY_BASE = "http://sprite.internal/v1/gateway"
GATEWAY_LIST = GATEWAY_BASE + "/list"
USER_AGENT = "elf-on-the-sprite/1.0 (+https://github.com/Hoya1203/elf-on-the-sprite)"


def _timed_get(url: str, timeout: float = 10.0) -> dict:
    """GET a URL and return {ok, status, ms, data|error} without raising."""
    t0 = time.monotonic()
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            ms = int((time.monotonic() - t0) * 1000)
            data = None
            if body:
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    data = body.decode("utf-8", "replace")[:500]
            return {"ok": 200 <= resp.status < 300, "status": resp.status, "ms": ms, "data": data}
    except urllib.error.HTTPError as e:
        ms = int((time.monotonic() - t0) * 1000)
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = ""
        return {"ok": False, "status": e.code, "ms": ms, "error": detail or e.reason}
    except Exception as e:  # URLError, timeout, ...
        ms = int((time.monotonic() - t0) * 1000)
        return {"ok": False, "status": 0, "ms": ms, "error": str(e)}


def _connection_base(c: dict) -> str | None:
    """Pull the gateway base URL out of a connection record, defensively."""
    for key in ("gateway_base_url", "gateway_url", "base_url", "url"):
        v = c.get(key)
        if isinstance(v, str) and v.startswith("http"):
            return v.rstrip("/")
    cid = c.get("connection_id") or c.get("id") or c.get("conn_id") or c.get("connection") or c.get("name")
    provider = c.get("provider") or "github"
    if cid:
        return f"{GATEWAY_BASE}/{provider}/{cid}"
    return None


def rel_time(iso: str | None, now: datetime | None = None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    now = now or datetime.now(timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


def summarize_event(ev: dict) -> str | None:
    """Turn one GitHub public event into a short human line."""
    etype = ev.get("type") or ""
    repo = (ev.get("repo") or {}).get("name") or "?"
    payload = ev.get("payload") or {}
    when = rel_time(ev.get("created_at"))
    prefix = f"{when} · " if when else ""
    if etype == "PushEvent":
        commits = payload.get("commits") or []
        size = payload.get("size") or len(commits)
        head = ""
        if commits:
            msg = (commits[0].get("message") or "").strip().splitlines()
            if msg:
                head = f" — “{msg[0][:72]}”"
        return f"{prefix}pushed {size} commit{'s' if size != 1 else ''} to {repo}{head}"
    if etype == "CreateEvent":
        ref_type = payload.get("ref_type") or "ref"
        ref = payload.get("ref")
        if ref_type == "repository":
            return f"{prefix}created repository {repo}"
        return f"{prefix}created {ref_type} {ref or ''} in {repo}".strip()
    if etype == "DeleteEvent":
        return f"{prefix}deleted {payload.get('ref_type') or 'ref'} {payload.get('ref') or ''} in {repo}".strip()
    if etype == "WatchEvent":
        return f"{prefix}starred {repo}"
    if etype == "ForkEvent":
        return f"{prefix}forked {repo}"
    if etype == "IssuesEvent":
        action = payload.get("action") or "updated"
        num = (payload.get("issue") or {}).get("number")
        title = (payload.get("issue") or {}).get("title") or ""
        return f"{prefix}{action} issue #{num} in {repo} — “{title[:60]}”"
    if etype == "IssueCommentEvent":
        num = (payload.get("issue") or {}).get("number")
        return f"{prefix}commented on issue #{num} in {repo}"
    if etype == "PullRequestEvent":
        action = payload.get("action") or "updated"
        num = (payload.get("pull_request") or {}).get("number")
        return f"{prefix}{action} pull request #{num} in {repo}"
    if etype == "ReleaseEvent":
        tag = (payload.get("release") or {}).get("tag_name") or ""
        return f"{prefix}published release {tag} in {repo}"
    if etype == "PublicEvent":
        return f"{prefix}made {repo} public"
    if etype == "MemberEvent":
        return f"{prefix}added a collaborator to {repo}"
    if etype:
        return f"{prefix}{etype} in {repo}"
    return None


class Connectors:
    """Discovers Sprites connectors on the Sprite's bridge and calls them."""

    def __init__(self, handle: str = "Hoya1203"):
        self.handle = handle

    # ------------------------------------------------------------------ list
    def gateway_list(self) -> dict:
        return _timed_get(GATEWAY_LIST, timeout=5.0)

    def find_github(self) -> tuple[dict | None, dict]:
        """Return (connection, gateway_list_result). Connection has 'base'."""
        gl = self.gateway_list()
        if gl.get("ok") and isinstance(gl.get("data"), dict):
            for c in gl["data"].get("connections") or []:
                if (c.get("provider") or "") == "github":
                    base = _connection_base(c)
                    if base:
                        return {"base": base, "raw": c}, gl
        # Fallback: ask the guest CLI (sprite-env connectors find github).
        try:
            out = subprocess.run(
                ["sprite-env", "connectors", "find", "github"],
                capture_output=True, text=True, timeout=8,
            )
            if out.returncode == 0 and out.stdout.strip():
                parsed = json.loads(out.stdout)
                if parsed.get("match") == "connected":
                    conn = parsed.get("connector") or {}
                    base = _connection_base(conn)
                    if base:
                        return {"base": base, "raw": conn}, gl
        except Exception:
            pass
        return None, gl

    def github_status(self) -> dict:
        conn, gl = self.find_github()
        data = gl.get("data") if isinstance(gl.get("data"), dict) else {}
        available = any(
            (a.get("provider") or "") == "github" for a in (data.get("available") or [])
        )
        restricted = [
            r for r in (data.get("restricted") or []) if (r.get("provider") or "") == "github"
        ]
        if conn:
            return {
                "connected": True,
                "provider": "github",
                "gateway": conn["base"],
                "restricted": False,
                "available": available,
                "gateway_ok": True,
            }
        return {
            "connected": False,
            "provider": "github",
            "gateway": None,
            "restricted": bool(restricted),
            "available": available,
            "gateway_ok": bool(gl.get("ok")),
            "gateway_error": None if gl.get("ok") else gl.get("error"),
            "setup_hint": "Fly.io dashboard → Sprites → Connectors → Add connector → GitHub",
        }

    # ------------------------------------------------------------------ fly machines
    def find_fly_machines(self) -> dict | None:
        """The Fly.io Machines connector is a Custom API connection to api.machines.dev."""
        gl = self.gateway_list()
        data = gl.get("data") if isinstance(gl.get("data"), dict) else {}
        for c in data.get("connections") or []:
            host = (c.get("upstream_host") or "").lower()
            name = (c.get("display_name") or "").lower()
            if c.get("provider") == "custom_api" and ("machines.dev" in host or "machines" in name):
                base = _connection_base(c)
                if base:
                    return {"base": base, "raw": c}
        return None

    def fly_status(self) -> dict:
        conn = self.find_fly_machines()
        if conn:
            raw = conn.get("raw") or {}
            return {
                "connected": True,
                "provider": "fly_machines",
                "gateway": conn["base"],
                "read_only": True,
                "upstream": raw.get("upstream_host") or "api.machines.dev",
                "display_name": raw.get("display_name") or "Fly.io Machines",
            }
        return {"connected": False, "provider": "fly_machines", "gateway": None}

    def fly_apps(self) -> dict:
        """List Fly.io apps in the org through the Machines connector gateway."""
        conn = self.find_fly_machines()
        calls: list[dict] = []
        if not conn:
            return {"ok": False, "connected": False, "error": "Fly.io Machines connector is not connected to this Sprite.", "calls": calls, "apps": [], "total_apps": None}
        raw = conn.get("raw") or {}
        test_url = (raw.get("provider_info") or {}).get("test_url") or ""
        path = "/v1/apps"
        if test_url:
            try:
                from urllib.parse import urlparse
                u = urlparse(test_url)
                path = (u.path or "/v1/apps") + (("?" + u.query) if u.query else "")
            except Exception:
                path = "/v1/apps"
        r = _timed_get(conn["base"] + path, timeout=12.0)
        calls.append({"method": "GET", "path": path, "status": r.get("status"), "ms": r.get("ms"), "ok": r.get("ok")})
        if not r["ok"]:
            return {"ok": False, "connected": True, "error": f"Machines API said {r.get('status')}: {r.get('error')}", "calls": calls, "apps": [], "total_apps": None, "gateway": conn["base"]}
        data = r.get("data") if isinstance(r.get("data"), dict) else {}
        apps = []
        for a in (data.get("apps") or [])[:10]:
            if isinstance(a, dict):
                apps.append({"name": a.get("name") or a.get("id") or "app", "status": a.get("status"), "organization": a.get("organization")})
        return {
            "ok": True,
            "connected": True,
            "gateway": conn["base"],
            "apps": apps,
            "total_apps": data.get("total_apps", len(apps)),
            "calls": calls,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    # ------------------------------------------------------------------ github
    def github_pulse(self, handle: str | None = None) -> dict:
        """Recent public GitHub activity, fetched through the connector."""
        handle = handle or self.handle
        conn, _gl = self.find_github()
        calls: list[dict] = []
        if not conn:
            return {
                "ok": False,
                "connected": False,
                "error": "GitHub connector is not connected to this Sprite.",
                "calls": calls,
                "items": [],
            }
        base = conn["base"]

        def call(path: str) -> dict:
            r = _timed_get(base + path, timeout=12.0)
            calls.append({
                "method": "GET",
                "path": path,
                "status": r.get("status"),
                "ms": r.get("ms"),
                "ok": r.get("ok"),
            })
            return r

        prof = call(f"/users/{handle}")
        if not prof["ok"]:
            return {
                "ok": False,
                "connected": True,
                "error": f"GitHub API said {prof.get('status')}: {prof.get('error')}",
                "calls": calls,
                "items": [],
                "gateway": base,
            }
        p = prof.get("data") if isinstance(prof.get("data"), dict) else {}
        profile = {
            "login": p.get("login") or handle,
            "name": p.get("name"),
            "public_repos": p.get("public_repos"),
            "followers": p.get("followers"),
            "created_at": p.get("created_at"),
            "html_url": p.get("html_url"),
        }

        ev = call(f"/users/{handle}/events/public?per_page=30")
        events = ev.get("data") if ev.get("ok") and isinstance(ev.get("data"), list) else []
        items: list[str] = []
        for e in events:
            line = summarize_event(e)
            if line and line not in items:
                items.append(line)
            if len(items) >= 5:
                break

        rp = call(f"/users/{handle}/repos?sort=pushed&per_page=4")
        repos = []
        if rp.get("ok") and isinstance(rp.get("data"), list):
            for r in rp["data"][:4]:
                repos.append({
                    "name": r.get("full_name") or r.get("name"),
                    "description": (r.get("description") or "")[:90],
                    "language": r.get("language"),
                    "stars": r.get("stargazers_count"),
                    "pushed_at": r.get("pushed_at"),
                    "pushed_rel": rel_time(r.get("pushed_at")),
                    "url": r.get("html_url"),
                })

        return {
            "ok": True,
            "connected": True,
            "gateway": base,
            "handle": handle,
            "profile": profile,
            "items": items,
            "repos": repos,
            "event_count": len(events),
            "calls": calls,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
