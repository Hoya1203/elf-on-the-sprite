"""Pip's brain: a small, transparent tool-using agent (no external LLM needed).

Each chat turn runs the same loop a bigger agent would:

    plan (intent)  ->  act (tools, incl. the GitHub connector)  ->  observe  ->  reply

The trace of every step is returned to the UI so you can watch Pip work.
The tools are local: the List (tasks) and the little book (facts) on the
Sprite's disk, the clock, the dispatch builder, and the Sprites connector
gateway for GitHub.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from elf_store import KST, now_iso, now_kst

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}

DATE_TOKEN = (
    r"(?:today|tonight|eod|tomorrow|tmrw|tmr|next\s+week|"
    r"(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day)?|"
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/\-]\d{1,2}|"
    r"[a-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?|\d{1,2}(?:st|nd|rd|th)?\s+[a-z]{3,9})"
)
DUE_RE = re.compile(
    r"(?:,?\s+(?:by|due|before|on|until|til)\s+|\s*@\s*|\s*~\s*|\s*\()\s*(" + DATE_TOKEN + r")\s*\)?\s*$",
    re.IGNORECASE,
)
KOREAN_DUE_RE = re.compile(
    r"\s*(오늘|내일|모레|이번\s*주\s*\w+|\d{1,2}\s*월\s*\d{1,2}\s*일)\s*까지\s*$"
)

HELP_TEXT = (
    "I'm Pip — a small elf with a few sharp tools. Try:\n"
    "• add buy hot cocoa by Dec 30 — put something on the List\n"
    "• done 2 · remove 2 — strike off or drop a task\n"
    "• what's on my list — read the List back\n"
    "• remember: I'm in Busan — write a fact in my little book\n"
    "• what do you remember — read the little book\n"
    "• github pulse — recent public activity via the Sprites connector\n"
    "• build my dispatch — today's brief from list + GitHub\n"
    "• status — where I live, how many times I've woken up, connector state"
)


# --------------------------------------------------------------------------- dates
def parse_date_token(token: str, today: date) -> date | None:
    t = token.strip().lower().rstrip(",.")
    if t in ("today", "tonight", "eod"):
        return today
    if t in ("tomorrow", "tmrw", "tmr"):
        return today + timedelta(days=1)
    if t in ("next week", "next  week"):
        return today + timedelta(days=7)
    if t in WEEKDAYS:
        delta = (WEEKDAYS[t] - today.weekday()) % 7
        return today + timedelta(days=delta or 7)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})[/\-](\d{1,2})", t)
    if m:
        mo, da = int(m[1]), int(m[2])
        y = today.year if mo >= today.month else today.year + 1
        try:
            return date(y, mo, da)
        except ValueError:
            return None
    m = re.fullmatch(r"([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?", t)
    if m and m[1] in MONTHS:
        mo, da = MONTHS[m[1]], int(m[2])
        y = today.year if mo >= today.month else today.year + 1
        try:
            return date(y, mo, da)
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)", t)
    if m and m[2] in MONTHS:
        mo, da = MONTHS[m[2]], int(m[1])
        y = today.year if mo >= today.month else today.year + 1
        try:
            return date(y, mo, da)
        except ValueError:
            return None
    return None


def parse_due(text: str, today: date) -> tuple[str, date | None]:
    """Strip a trailing due phrase ("by Dec 30", "12월 30일까지") from text."""
    m = KOREAN_DUE_RE.search(text)
    if m:
        tok = m.group(1)
        if tok.startswith("오늘"):
            d = today
        elif tok.startswith("내일"):
            d = today + timedelta(days=1)
        elif tok.startswith("모레"):
            d = today + timedelta(days=2)
        else:
            mm = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", tok)
            d = None
            if mm:
                mo, da = int(mm[1]), int(mm[2])
                y = today.year if mo >= today.month else today.year + 1
                try:
                    d = date(y, mo, da)
                except ValueError:
                    d = None
        if d:
            return text[: m.start()].strip(" ,;:") or text, d
    m = DUE_RE.search(text)
    if m:
        d = parse_date_token(m.group(1), today)
        if d:
            cleaned = text[: m.start()].strip(" ,;:-") or text
            return cleaned, d
    return text, None


def fmt_date(d: str | date | None) -> str:
    if not d:
        return ""
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d)
        except ValueError:
            return d
    return f"{MONTH_NAMES[d.month]} {d.day}"


def due_label(due: str | None, today: date) -> str:
    if not due:
        return ""
    try:
        d = date.fromisoformat(due)
    except ValueError:
        return ""
    delta = (d - today).days
    if delta < 0:
        return f"overdue {fmt_date(d)}"
    if delta == 0:
        return "due today"
    if delta == 1:
        return "due tomorrow"
    return f"due {fmt_date(d)} (D-{delta})"


# --------------------------------------------------------------------------- tasks
def task_public(t: dict) -> dict:
    return {"id": t["id"], "text": t["text"], "due": t.get("due"), "done": bool(t.get("done"))}


def fmt_task_line(t: dict, today: date) -> str:
    mark = "✓" if t.get("done") else "▢"
    lbl = due_label(t.get("due"), today)
    tail = f" · {lbl}" if lbl else ""
    return f"{mark} #{t['id']} {t['text']}{tail}"


def _add_task(state: dict, text: str, due: date | None) -> dict:
    tid = int(state.get("next_task_id") or 1)
    state["next_task_id"] = tid + 1
    task = {
        "id": tid,
        "text": text[:200],
        "due": due.isoformat() if due else None,
        "done": False,
        "created_at": now_iso(),
        "done_at": None,
    }
    state.setdefault("tasks", []).append(task)
    return task


def _find_task(state: dict, ref: str | None, words: str | None, include_done: bool = True) -> dict | None:
    tasks = state.get("tasks", [])
    if ref and ref.isdigit():
        for t in tasks:
            if str(t["id"]) == ref and (include_done or not t.get("done")):
                return t
        return None
    if words:
        needle = words.strip().lower()
        if not needle:
            return None
        pool = [t for t in tasks if include_done or not t.get("done")]
        for t in pool:  # open tasks first, exact-ish match
            if not t.get("done") and needle in t["text"].lower():
                return t
        for t in pool:
            if needle in t["text"].lower():
                return t
    return None


# --------------------------------------------------------------------------- dispatch
def _pick_note(overdue: list, due_today: list, soon: list, later: list, open_tasks: list, gh: dict | None) -> str:
    if overdue:
        t = overdue[0]
        return f"Start with #{t['id']} “{t['text']}” — it's been waiting the longest. One thing off the list beats a perfect plan."
    if due_today:
        t = due_today[0]
        return f"“{t['text']}” is due today. Do that one first and the rest of the day is yours."
    if soon:
        t = soon[0]
        return f"Nothing is due today. #{t['id']} “{t['text']}” is next on the horizon — a ten-minute start would be a lovely present for future you."
    if later:
        t = later[0]
        return f"Nothing is due today. #{t['id']} “{t['text']}” is up on {fmt_date(t['due'])} — plenty of time, and an early start never hurts."
    if open_tasks:
        return "Nothing is dated yet. Pick one item from the List and give it a day — `add ... by Friday` works."
    return "The List is clear. Cocoa's on me. Add something with `add ...` or just enjoy the quiet."


def build_dispatch(store, conns, trigger: str = "on demand", now: datetime | None = None) -> dict:
    """Compose the daily dispatch from the List, the clock, and GitHub (connector)."""
    now = now or now_kst()
    today = now.date()
    state = store.load()
    handle = state.get("handle") or getattr(conns, "handle", "Hoya1203")
    trace: list[dict] = [{"type": "thought", "text": f"Intent: build dispatch ({trigger})"}]

    gh = None
    if conns is not None:
        gh = conns.github_pulse(handle)
        for c in gh.get("calls", []):
            trace.append({
                "type": "connector",
                "text": f"connector github → {c['method']} {c['path']} · {c['status']} · {c['ms']} ms",
            })
        trace.append({
            "type": "observation",
            "text": f"GitHub pulse: ok={gh.get('ok')} · {len(gh.get('items', []))} items",
        })

    tasks = state.get("tasks", [])
    open_tasks = [t for t in tasks if not t.get("done")]
    overdue = sorted(
        [t for t in open_tasks if t.get("due") and date.fromisoformat(t["due"]) < today],
        key=lambda t: t["due"],
    )
    due_today = [t for t in open_tasks if t.get("due") == today.isoformat()]
    soon = sorted(
        [t for t in open_tasks if t.get("due") and today < date.fromisoformat(t["due"]) <= today + timedelta(days=3)],
        key=lambda t: t["due"],
    )
    later = sorted(
        [t for t in open_tasks if t.get("due") and date.fromisoformat(t["due"]) > today + timedelta(days=3)],
        key=lambda t: t["due"],
    )
    undated = [t for t in open_tasks if not t.get("due")]
    done = [t for t in tasks if t.get("done")]

    hackmas_day = (today - date(2026, 12, 26)).days + 1
    season: dict = {"days_to_new_year": (date(today.year + 1, 1, 1) - today).days}
    if 1 <= hackmas_day <= 7:
        season["hackmas_day"] = hackmas_day

    hour = now.hour
    if 5 <= hour < 12:
        greeting = "Good morning"
    elif 12 <= hour < 18:
        greeting = "Good afternoon"
    elif 18 <= hour < 23:
        greeting = "Good evening"
    else:
        greeting = "Up late"

    gh_summary = None
    if gh is not None:
        gh_summary = {
            "ok": bool(gh.get("ok")),
            "connected": bool(gh.get("connected")),
            "error": gh.get("error"),
            "handle": handle,
            "items": gh.get("items", [])[:5],
            "profile": gh.get("profile") or {},
            "repos": gh.get("repos", [])[:3],
            "fetched_at": gh.get("fetched_at"),
            "gateway": gh.get("gateway"),
            "calls": gh.get("calls", []),
        }

    dispatch = {
        "built_at": now_iso(),
        "built_at_kst": now.strftime("%b %d, %H:%M KST"),
        "trigger": trigger,
        "date_iso": today.isoformat(),
        "date_label": f"{today.strftime('%A')}, {MONTH_NAMES[today.month]} {today.day}",
        "greeting": greeting,
        "season": season,
        "overdue": [task_public(t) for t in overdue],
        "today": [task_public(t) for t in due_today],
        "soon": [task_public(t) for t in soon],
        "later": [task_public(t) for t in later],
        "undated": [task_public(t) for t in undated],
        "done_count": len(done),
        "open_count": len(open_tasks),
        "github": gh_summary,
        "note": _pick_note(overdue, due_today, soon, later, open_tasks, gh),
        "trace": trace,
    }

    def _save(st):
        st["dispatch"] = dispatch
        if gh is not None:
            log = st.setdefault("connector_log", [])
            for c in gh.get("calls", []):
                log.append({"ts": now_iso(), "tool": "dispatch.github", **c})
            del log[:-24]

    store.update(_save)
    return dispatch


def dispatch_text(d: dict) -> str:
    try:
        today = date.fromisoformat(d.get("date_iso") or "")
    except ValueError:
        today = now_kst().date()
    lines = [f"{d['greeting']} — {d['date_label']}"]
    season = d.get("season") or {}
    bits = []
    if season.get("hackmas_day"):
        bits.append(f"Hack-mas Day {season['hackmas_day']}")
    dny = season.get("days_to_new_year")
    if dny is not None:
        bits.append("New Year is tomorrow" if dny == 1 else f"{dny} days to New Year")
    if bits:
        lines.append(" · ".join(bits))
    if d["overdue"]:
        lines.append("Due now: " + " · ".join(f"#{t['id']} {t['text']} ({due_label(t['due'], today)})" for t in d["overdue"]))
    else:
        lines.append("Due now: nothing overdue ✓")
    if d["today"]:
        lines.append("Today: " + " · ".join(f"#{t['id']} {t['text']}" for t in d["today"]))
    if d["soon"]:
        lines.append("Next 3 days: " + " · ".join(f"#{t['id']} {t['text']} ({due_label(t['due'], today)})" for t in d["soon"]))
    if d.get("later"):
        lines.append("Later: " + " · ".join(f"#{t['id']} {t['text']} ({due_label(t['due'], today)})" for t in d["later"][:4]) + (" …" if len(d["later"]) > 4 else ""))
    if d["undated"]:
        lines.append(f"Waiting (no date): {len(d['undated'])} → " + " · ".join(f"#{t['id']} {t['text']}" for t in d["undated"][:3]) + (" …" if len(d["undated"]) > 3 else ""))
    gh = d.get("github")
    if gh:
        if gh.get("ok") and gh.get("items"):
            lines.append(f"GitHub (@{gh.get('handle')}): " + " | ".join(gh["items"][:3]))
        elif gh.get("ok"):
            lines.append(f"GitHub (@{gh.get('handle')}): quiet — no recent public activity.")
        elif gh.get("connected"):
            lines.append(f"GitHub: connector connected, but the call failed: {gh.get('error')}")
        else:
            lines.append("GitHub: connector not connected to this Sprite yet.")
    lines.append(f"Pip's note: {d['note']}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- status
def status_text(store, conns) -> str:
    from elf_store import read_boot_id, read_uptime_s

    st = store.load()
    gh = conns.github_status()
    boots = st.get("boots", [])
    bid = read_boot_id() or "unknown"
    up = read_uptime_s()
    lines = ["Where I live: a Fly.io Sprite (Sprites 2, systemd-less guest, durable disk)."]
    lines.append(f"• Boot id: {bid[:8]}… · boots remembered on disk: {len(boots)}")
    if up is not None:
        lines.append(f"• This VM has been up {up // 60}m {up % 60}s since it last woke")
    lines.append(f"• Chat turns handled so far: {st.get('turns', 0)}")
    if gh["connected"]:
        lines.append("• GitHub connector: connected ✓ — my code holds no GitHub token; every call goes through the Sprites gateway.")
        lines.append(f"  gateway: {gh['gateway']}")
    else:
        lines.append("• GitHub connector: not connected yet — add it in the Fly.io dashboard → Sprites → Connectors.")
        if not gh.get("gateway_ok"):
            lines.append(f"  (gateway unreachable: {gh.get('gateway_error')})")
    fly = conns.fly_status() if hasattr(conns, "fly_status") else {"connected": False}
    if fly.get("connected"):
        lines.append("• Fly.io Machines connector: connected ✓ (read-only) — " + str(fly.get("gateway") or ""))
    else:
        lines.append("• Fly.io Machines connector: not connected")
    log = st.get("connector_log") or []
    if log:
        last = log[-1]
        lines.append(f"• Last connector call: {last.get('method','GET')} {last.get('path')} → {last.get('status')} in {last.get('ms')} ms")
    return "\n".join(lines)


# --------------------------------------------------------------------------- chat
def _record_connector_calls(store, calls: list[dict]) -> None:
    for c in calls:
        store.log_connector({"ts": now_iso(), **c})


def handle_message(message: str, store, conns, now: datetime | None = None) -> dict:
    now = now or now_kst()
    today = now.date()
    text = (message or "").strip()
    trace: list[dict] = []
    changed = False

    if not text:
        return {"reply": HELP_TEXT, "trace": trace, "state_changed": False}
    low = text.lower()

    # ---- remember -----------------------------------------------------------
    m = re.match(r"^(?:remember|note|keep in mind|don'?t forget)(?: that| this|:)?\s+(.+)$", text, re.I)
    if m:
        fact_text = m.group(1).strip().rstrip(".")
        if len(fact_text) < 3:
            return {"reply": "Remember what? Try `remember: you're in Busan`.", "trace": trace, "state_changed": False}
        trace.append({"type": "thought", "text": "Intent: remember a fact"})

        def _save_fact(st):
            facts = st.setdefault("facts", [])
            for f in facts:
                if f["text"].lower() == fact_text.lower():
                    return f, False
            fid = int(st.get("next_fact_id") or 1)
            st["next_fact_id"] = fid + 1
            f = {"id": fid, "text": fact_text[:280], "added_at": now_iso()}
            facts.append(f)
            return f, True

        fact, added = store.update(_save_fact)
        changed = added
        trace.append({"type": "tool", "name": "memory.write", "text": f"note #{fact['id']}"})
        if added:
            reply = f"Noted in my little book: “{fact['text']}”. It's on the Sprite's disk, so it survives my naps."
        else:
            reply = f"Already in my little book: “{fact['text']}”."
        return {"reply": reply, "trace": trace, "state_changed": changed}

    # ---- recall -------------------------------------------------------------
    if re.search(r"\b(what do you remember|what do you know|recall|your notes|your memory|little book)\b", low):
        trace.append({"type": "thought", "text": "Intent: recall facts"})
        st = store.load()
        facts = st.get("facts", [])
        q = ""
        mm = re.search(r"(?:about|on)\s+(.+)$", low)
        if mm:
            q = mm.group(1).strip(" ?.")
        if q:
            facts = [f for f in facts if q in f["text"].lower()]
        trace.append({"type": "tool", "name": "memory.read", "text": f"{len(facts)} note(s)"})
        if not facts:
            if q:
                reply = f"Nothing in my little book about “{q}” yet."
            else:
                reply = "My little book is empty so far. Say `remember: you're in Busan` and I'll write it down."
        else:
            reply = "From my little book:\n" + "\n".join(
                f"• {f['text']}  (noted {fmt_date(f['added_at'][:10])})" for f in facts[:12]
            )
        return {"reply": reply, "trace": trace, "state_changed": False}

    # ---- add task -----------------------------------------------------------
    m = re.match(r"^(?:add|todo|to-do|new task|task)\b[:\s]+(.+)$", text, re.I) or re.match(
        r"^(?:remind me to|remind me)\s+(.+)$", text, re.I
    )
    if m:
        raw = m.group(1).strip()
        trace.append({"type": "thought", "text": "Intent: add a task to the List"})
        clean, due = parse_due(raw, today)
        if not clean:
            clean, due = raw, None

        def _add(st):
            return _add_task(st, clean, due)

        task = store.update(_add)
        changed = True
        trace.append({"type": "tool", "name": "list.add", "text": f"#{task['id']} {task['text']}"})
        if due:
            trace.append({"type": "observation", "text": f"due {due.isoformat()} → {due_label(due.isoformat(), today)}"})
            reply = f"On the List: #{task['id']} “{task['text']}” — {due_label(due.isoformat(), today)}."
        else:
            reply = f"On the List: #{task['id']} “{task['text']}” (no date yet — add one with `add {task['text'][:24]} by Friday`)."
        return {"reply": reply, "trace": trace, "state_changed": changed}

    # ---- done ---------------------------------------------------------------
    m = re.match(r"^(?:done|complete|completed|finish|finished|check(?:ed)? off|tick|strike)\b[\s:#]*(\d+)?\s*(.*)$", text, re.I)
    if m and (m.group(1) or m.group(2)):
        trace.append({"type": "thought", "text": "Intent: complete a task"})
        ref, words = m.group(1), m.group(2)

        def _done(st):
            t = _find_task(st, ref, words, include_done=False)
            if not t:
                return None
            t["done"] = True
            t["done_at"] = now_iso()
            remaining = len([x for x in st.get("tasks", []) if not x.get("done")])
            return t, remaining

        res = store.update(_done)
        if not res:
            reply = "I couldn't find an open task like that. Say `what's on my list` to see the numbers."
            return {"reply": reply, "trace": trace, "state_changed": False}
        t, remaining = res
        changed = True
        trace.append({"type": "tool", "name": "list.done", "text": f"#{t['id']}"})
        return {
            "reply": f"✓ Struck off #{t['id']} “{t['text']}”. {remaining} still on the List.",
            "trace": trace,
            "state_changed": changed,
        }

    # ---- delete -------------------------------------------------------------
    m = re.match(r"^(?:delete|remove|drop|cancel)\b[\s:#]*(\d+)?\s*(.*)$", text, re.I)
    if m and (m.group(1) or m.group(2)):
        trace.append({"type": "thought", "text": "Intent: remove a task"})
        ref, words = m.group(1), m.group(2)

        def _del(st):
            t = _find_task(st, ref, words, include_done=True)
            if not t:
                return None
            st["tasks"] = [x for x in st.get("tasks", []) if x["id"] != t["id"]]
            return t

        t = store.update(_del)
        if not t:
            return {"reply": "I couldn't find that task on the List.", "trace": trace, "state_changed": False}
        trace.append({"type": "tool", "name": "list.remove", "text": f"#{t['id']}"})
        return {"reply": f"Dropped #{t['id']} “{t['text']}” from the List.", "trace": trace, "state_changed": True}

    # ---- status -------------------------------------------------------------
    if re.search(r"\b(status|awake|asleep|sleep|connector|connectors|health|where do you live|who are you really|how are you)\b", low):
        trace.append({"type": "thought", "text": "Intent: status"})
        trace.append({"type": "tool", "name": "connector.status + sprite.info", "text": "gateway list"})
        return {"reply": status_text(store, conns), "trace": trace, "state_changed": False}

    # ---- github pulse -------------------------------------------------------
    if re.search(r"\b(github|pulse|commits?|repos?|repositories|shipped)\b", low):
        trace.append({"type": "thought", "text": "Intent: GitHub pulse via Sprites connector"})
        st = store.load()
        handle = st.get("handle") or conns.handle
        gh = conns.github_pulse(handle)
        _record_connector_calls(store, gh.get("calls", []))
        for c in gh.get("calls", []):
            trace.append({"type": "connector", "text": f"{c['method']} {c['path']} → {c['status']} · {c['ms']} ms"})
        if not gh.get("connected"):
            reply = (
                "The GitHub connector isn't connected to this Sprite yet.\n"
                "I never hold a GitHub token — I can only reach GitHub through the Sprites connector gateway.\n"
                "Add it in the Fly.io dashboard → Sprites → Connectors → GitHub, grant access to the `elf` Sprite, then ask me again."
            )
            return {"reply": reply, "trace": trace, "state_changed": False}
        if not gh.get("ok"):
            reply = f"The GitHub connector is connected, but the gateway call failed: {gh.get('error')}"
            return {"reply": reply, "trace": trace, "state_changed": False}
        trace.append({"type": "observation", "text": f"{gh.get('event_count', 0)} public events → {len(gh.get('items', []))} lines"})
        lines = [f"GitHub pulse for @{handle} — through the Sprites connector gateway (no token on this Sprite):"]
        if gh.get("items"):
            lines += [f"• {i}" for i in gh["items"]]
        else:
            lines.append("• No recent public activity.")
        prof = gh.get("profile") or {}
        if prof.get("public_repos") is not None:
            lines.append(f"· {prof.get('public_repos')} public repos · {prof.get('followers', 0)} followers")
        for r in gh.get("repos", [])[:3]:
            star = f"★{r.get('stars')}" if r.get("stars") is not None else ""
            lang = f" · {r.get('language')}" if r.get("language") else ""
            lines.append(f"· {r.get('name')}{lang} {star} — pushed {r.get('pushed_rel') or 'recently'}")
        return {"reply": "\n".join(lines), "trace": trace, "state_changed": False}

    # ---- fly machines -------------------------------------------------------
    if re.search(r"\b(fly apps?|fly machines?|machines|fly\.io apps?|my apps|my machines)\b", low):
        trace.append({"type": "thought", "text": "Intent: Fly.io Machines via Sprites connector"})
        fr = conns.fly_apps()
        for c in fr.get("calls", []):
            store.log_connector({"ts": now_iso(), "tool": "fly.apps", **c})
            trace.append({"type": "connector", "text": f"{c['method']} {c['path']} → {c['status']} · {c['ms']} ms"})
        if not fr.get("connected"):
            reply = (
                "The Fly.io Machines connector isn't connected to this Sprite yet.\n"
                "I reach the Machines API only through the Sprites connector gateway — the org token stays in Fly.io."
            )
            return {"reply": reply, "trace": trace, "state_changed": False}
        if not fr.get("ok"):
            return {
                "reply": f"The Fly.io Machines connector is connected, but the gateway call failed: {fr.get('error')}",
                "trace": trace,
                "state_changed": False,
            }
        apps = fr.get("apps") or []
        total = fr.get("total_apps")
        lines = ["Fly.io Machines — read-only, through the Sprites connector gateway (no token on this Sprite):"]
        if not apps:
            lines.append("• 0 apps in your Fly org — a clean slate. (I'm not a Machine myself: I live on a Sprite.)")
        else:
            lines.append(f"• {total} app(s) in your Fly org:")
            for a in apps:
                lines.append(f"  · {a.get('name')} · {a.get('status') or 'unknown'}")
        return {"reply": "\n".join(lines), "trace": trace, "state_changed": False}

    # ---- dispatch -----------------------------------------------------------
    if re.search(r"\b(dispatch|brief|briefing|morning|today'?s plan|what should i do|build.*(dispatch|brief)|daily)\b", low):
        trace.append({"type": "thought", "text": "Intent: build today's dispatch"})
        d = build_dispatch(store, conns, trigger="on demand", now=now)
        trace.extend(d.get("trace", [])[1:])
        return {"reply": dispatch_text(d), "trace": trace, "state_changed": True}

    # ---- list ---------------------------------------------------------------
    if re.search(r"\b(list|tasks?|todos?|to-dos?|what do i have|what'?s on|show me|show)\b", low) or low in ("list", "ls"):
        trace.append({"type": "thought", "text": "Intent: read the List"})
        st = store.load()
        tasks = st.get("tasks", [])
        open_t = [t for t in tasks if not t.get("done")]
        done_t = [t for t in tasks if t.get("done")]
        trace.append({"type": "tool", "name": "list.read", "text": f"{len(open_t)} open · {len(done_t)} done"})
        if not tasks:
            reply = "The List is empty. Add the first thing with `add … by Friday`."
            return {"reply": reply, "trace": trace, "state_changed": False}
        open_sorted = sorted(open_t, key=lambda t: (t.get("due") is None, t.get("due") or "", t["id"]))
        lines = [f"The List — {len(open_t)} open · {len(done_t)} done"]
        lines += [fmt_task_line(t, today) for t in open_sorted]
        if done_t:
            lines += [fmt_task_line(t, today) for t in done_t[-6:]]
        return {"reply": "\n".join(lines), "trace": trace, "state_changed": False}

    # ---- time ---------------------------------------------------------------
    if re.search(r"\b(what time|what day|what date|time is it|date is it|what'?s the time)\b", low):
        trace.append({"type": "thought", "text": "Intent: clock"})
        trace.append({"type": "tool", "name": "clock.now", "text": "Asia/Seoul"})
        return {
            "reply": f"It's {now.strftime('%H:%M')} on {now.strftime('%A')}, {MONTH_NAMES[now.month]} {now.day}, {now.year} in Seoul (KST).",
            "trace": trace,
            "state_changed": False,
        }

    # ---- help ---------------------------------------------------------------
    if low in ("help", "?", "commands", "menu") or "what can you do" in low or "how do you work" in low:
        trace.append({"type": "thought", "text": "Intent: help"})
        return {"reply": HELP_TEXT, "trace": trace, "state_changed": False}

    # ---- greeting / thanks --------------------------------------------------
    if re.match(r"^(hi+|hello+|hey+|yo|howdy|hiya|good (morning|afternoon|evening)|안녕)[!,.\s]*$", low) or low.startswith("hi pip"):
        st = store.load()
        open_n = len([t for t in st.get("tasks", []) if not t.get("done")])
        gh = conns.github_status()
        conn_line = "GitHub connector is connected ✓" if gh.get("connected") else "GitHub connector isn't connected yet"
        reply = (
            f"Hello! Pip here, on duty inside a Sprite. {open_n} thing(s) open on the List · {conn_line}.\n"
            "Ask me for `build my dispatch`, `github pulse`, or `what's on my list`."
        )
        return {"reply": reply, "trace": [{"type": "thought", "text": "Intent: greeting"}], "state_changed": False}

    if re.match(r"^(thanks|thank you|thx|ty|cheers|nice|good (elf|job))\b", low):
        return {
            "reply": "Any time. I'll be here — sleeping on the disk until you need me.",
            "trace": [{"type": "thought", "text": "Intent: thanks"}],
            "state_changed": False,
        }

    # ---- sweater easter egg -------------------------------------------------
    if "sweater" in low:
        return {
            "reply": "Ah, the Ugly Sweater Award. Flip the 🎄 Sweater mode switch in the corner — the interface gets gloriously tacky. You've been warned.",
            "trace": [{"type": "thought", "text": "Intent: sweater mode"}],
            "state_changed": False,
        }

    # ---- fallback -----------------------------------------------------------
    trace.append({"type": "thought", "text": "Intent: not recognised"})
    return {
        "reply": "That one's a bit past my pointy ears — I'm a small elf, not a big model. I'm sharp at these:\n" + HELP_TEXT,
        "trace": trace,
        "state_changed": False,
    }
