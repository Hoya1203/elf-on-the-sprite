"""Unit tests for Pip's brain (stdlib unittest, no network).

Run from the project root:   python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))

from elf_agent import (  # noqa: E402
    build_dispatch,
    dispatch_text,
    handle_message,
    parse_due,
)
from elf_store import KST, Store  # noqa: E402


class FakeConns:
    handle = "Hoya1203"

    def __init__(self, connected: bool = True, ok: bool = True):
        self.connected = connected
        self.ok = ok

    def github_status(self):
        if self.connected:
            return {
                "connected": True, "provider": "github",
                "gateway": "http://sprite.internal/v1/gateway/github/conn_test",
                "restricted": False, "available": True, "gateway_ok": True,
            }
        return {
            "connected": False, "provider": "github", "gateway": None,
            "restricted": False, "available": True, "gateway_ok": True,
        }

    def fly_status(self):
        if getattr(self, "fly", False):
            return {"connected": True, "provider": "fly_machines",
                    "gateway": "http://sprite.internal/v1/gateway/custom_api/conn_fly", "read_only": True}
        return {"connected": False, "provider": "fly_machines", "gateway": None}

    def fly_apps(self):
        if not getattr(self, "fly", False):
            return {"ok": False, "connected": False, "error": "not connected", "calls": [], "apps": [], "total_apps": None}
        return {
            "ok": True, "connected": True,
            "gateway": "http://sprite.internal/v1/gateway/custom_api/conn_fly",
            "apps": [], "total_apps": 0,
            "calls": [{"method": "GET", "path": "/v1/apps?org_slug=346-test", "status": 200, "ms": 88, "ok": True}],
        }

    def github_pulse(self, handle=None):
        if not self.connected:
            return {"ok": False, "connected": False, "error": "not connected", "calls": [], "items": []}
        if not self.ok:
            return {
                "ok": False, "connected": True, "error": "GitHub API said 500: boom",
                "calls": [{"method": "GET", "path": "/users/Hoya1203", "status": 500, "ms": 12, "ok": False}],
                "items": [], "gateway": "http://sprite.internal/v1/gateway/github/conn_test",
            }
        return {
            "ok": True, "connected": True,
            "gateway": "http://sprite.internal/v1/gateway/github/conn_test",
            "handle": handle or "Hoya1203",
            "profile": {"login": "Hoya1203", "public_repos": 42, "followers": 3},
            "items": ["2h ago · pushed 2 commits to Hoya1203/elf-on-the-sprite — “Add pixel elf”"],
            "repos": [{"name": "Hoya1203/elf-on-the-sprite", "language": "Python", "stars": 1, "pushed_rel": "2h ago"}],
            "event_count": 12,
            "calls": [
                {"method": "GET", "path": "/users/Hoya1203", "status": 200, "ms": 101, "ok": True},
                {"method": "GET", "path": "/users/Hoya1203/events/public?per_page=30", "status": 200, "ms": 318, "ok": True},
                {"method": "GET", "path": "/users/Hoya1203/repos?sort=pushed&per_page=4", "status": 200, "ms": 200, "ok": True},
            ],
            "fetched_at": "2026-12-26T08:30:00Z",
        }


NOW = datetime(2026, 12, 26, 17, 30, tzinfo=KST)  # Saturday, Hack-mas Day 1


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.conns = FakeConns()

    def tearDown(self):
        self.tmp.cleanup()

    def say(self, message: str, conns=None) -> dict:
        return handle_message(message, self.store, conns or self.conns, now=NOW)


class TestParseDue(unittest.TestCase):
    def test_by_month_day(self):
        text, due = parse_due("buy hot cocoa by Dec 30", date(2026, 12, 26))
        self.assertEqual(text, "buy hot cocoa")
        self.assertEqual(due, date(2026, 12, 30))

    def test_weekday_rolls_to_next_occurrence(self):
        # 2026-12-26 is a Saturday; "by friday" → 2027-01-01
        _, due = parse_due("submit the report by friday", date(2026, 12, 26))
        self.assertEqual(due, date(2027, 1, 1))

    def test_tomorrow_and_iso(self):
        _, due = parse_due("stretch your legs by tomorrow", date(2026, 12, 26))
        self.assertEqual(due, date(2026, 12, 27))
        _, due = parse_due("renew passport before 2027-01-10", date(2026, 12, 26))
        self.assertEqual(due, date(2027, 1, 10))

    def test_korean_due(self):
        text, due = parse_due("성적 확인하기 12월 30일까지", date(2026, 12, 26))
        self.assertEqual(text, "성적 확인하기")
        self.assertEqual(due, date(2026, 12, 30))

    def test_no_due_keeps_text(self):
        text, due = parse_due("water the plants", date(2026, 12, 26))
        self.assertEqual(text, "water the plants")
        self.assertIsNone(due)


class TestListTools(Base):
    def test_add_list_done_delete(self):
        r = self.say("add buy hot cocoa by Dec 30")
        self.assertIn("On the List: #1", r["reply"])
        self.assertIn("due Dec 30 (D-4)", r["reply"])
        self.assertTrue(r["state_changed"])
        self.assertEqual([s["type"] for s in r["trace"]], ["thought", "tool", "observation"])

        self.say("add wrap gifts by tomorrow")
        listing = self.say("what's on my list")
        self.assertIn("#1 buy hot cocoa", listing["reply"])
        self.assertIn("#2 wrap gifts", listing["reply"])
        self.assertIn("due tomorrow", listing["reply"])

        done = self.say("done 1")
        self.assertIn("Struck off #1", done["reply"])
        self.assertIn("1 still on the List", done["reply"])

        done2 = self.say("complete wrap gifts")
        self.assertIn("#2", done2["reply"])

        delete = self.say("delete 2")
        self.assertIn("Dropped #2", delete["reply"])
        st = self.store.load()
        self.assertEqual([t["id"] for t in st["tasks"]], [1])
        self.assertTrue(st["tasks"][0]["done"])

    def test_done_unknown_is_honest(self):
        r = self.say("done 9")
        self.assertIn("couldn't find", r["reply"])
        self.assertFalse(r["state_changed"])


class TestMemory(Base):
    def test_remember_and_recall(self):
        r = self.say("remember: I'm in Busan")
        self.assertIn("Noted in my little book", r["reply"])
        again = self.say("remember: I'm in Busan")
        self.assertIn("Already in my little book", again["reply"])
        rec = self.say("what do you remember")
        self.assertIn("I'm in Busan", rec["reply"])
        self.assertEqual(len(self.store.load()["facts"]), 1)

    def test_recall_empty(self):
        r = self.say("what do you remember")
        self.assertIn("empty so far", r["reply"])


class TestConnector(Base):
    def test_github_pulse_uses_connector_and_logs_calls(self):
        r = self.say("github pulse")
        self.assertIn("through the Sprites connector gateway", r["reply"])
        self.assertIn("pushed 2 commits", r["reply"])
        kinds = [s["type"] for s in r["trace"]]
        self.assertIn("connector", kinds)
        self.assertEqual(len(self.store.load()["connector_log"]), 3)
        self.assertEqual(self.store.load()["connector_log"][1]["status"], 200)

    def test_github_not_connected(self):
        r = self.say("github pulse", conns=FakeConns(connected=False))
        self.assertIn("isn't connected", r["reply"])
        self.assertIn("never hold a GitHub token", r["reply"])

    def test_github_error_reported(self):
        r = self.say("github pulse", conns=FakeConns(ok=False))
        self.assertIn("gateway call failed", r["reply"])
        self.assertIn("500", r["reply"])

    def test_status(self):
        r = self.say("status")
        self.assertIn("GitHub connector: connected ✓", r["reply"])
        self.assertIn("http://sprite.internal/v1/gateway/github/conn_test", r["reply"])
        self.assertIn("Fly.io Machines connector: not connected", r["reply"])

    def test_fly_apps_via_connector(self):
        conns = FakeConns()
        conns.fly = True
        r = self.say("fly apps", conns=conns)
        self.assertIn("through the Sprites connector gateway", r["reply"])
        self.assertIn("0 apps in your Fly org", r["reply"])
        kinds = [s["type"] for s in r["trace"]]
        self.assertIn("connector", kinds)
        self.assertEqual(self.store.load()["connector_log"][-1]["status"], 200)

    def test_fly_apps_not_connected(self):
        r = self.say("fly machines")
        self.assertIn("isn't connected to this Sprite yet", r["reply"])


class TestDispatch(Base):
    def test_dispatch_sections_and_connector(self):
        self.say("add overdue thing by Dec 20")
        self.say("add today thing by today")
        self.say("add soon thing by Dec 28")
        self.say("add later thing by 2027-01-05")
        self.say("add someday thing")
        d = build_dispatch(self.store, self.conns, trigger="07:00 automation", now=NOW)
        self.assertEqual([t["text"] for t in d["overdue"]], ["overdue thing"])
        self.assertEqual([t["text"] for t in d["today"]], ["today thing"])
        self.assertEqual([t["text"] for t in d["soon"]], ["soon thing"])
        self.assertEqual([t["text"] for t in d["later"]], ["later thing"])
        self.assertEqual([t["text"] for t in d["undated"]], ["someday thing"])
        self.assertEqual(d["season"]["hackmas_day"], 1)
        self.assertEqual(d["season"]["days_to_new_year"], 6)
        self.assertTrue(d["github"]["ok"])
        self.assertIn("Start with #1", d["note"])
        self.assertEqual(d["trigger"], "07:00 automation")

        text = dispatch_text(d)
        self.assertIn("Hack-mas Day 1", text)
        self.assertIn("Due now: #1 overdue thing", text)
        self.assertIn("Later: #4 later thing", text)
        self.assertIn("Pip's note:", text)

        # saved on disk
        self.assertEqual(self.store.load()["dispatch"]["trigger"], "07:00 automation")
        # connector calls logged from the dispatch build
        self.assertEqual(len(self.store.load()["connector_log"]), 3)

    def test_dispatch_without_connector(self):
        self.say("add today thing by today")
        d = build_dispatch(self.store, FakeConns(connected=False), now=NOW)
        self.assertFalse(d["github"]["ok"])
        self.assertIn("connector not connected", dispatch_text(d))

    def test_chat_dispatch(self):
        self.say("add today thing by today")
        r = self.say("build my dispatch")
        self.assertIn("Good afternoon — Saturday, Dec 26", r["reply"])
        self.assertIn("Today: #1 today thing", r["reply"])
        self.assertTrue(r["state_changed"])
        self.assertEqual(self.store.load()["dispatch"]["trigger"], "on demand")

    def test_empty_list_note(self):
        d = build_dispatch(self.store, self.conns, now=NOW)
        self.assertIn("List is clear", d["note"])


class TestMisc(Base):
    def test_help_and_fallback(self):
        self.assertIn("add buy hot cocoa by Dec 30", self.say("help")["reply"])
        fb = self.say("make me a sandwich")
        self.assertIn("not a big model", fb["reply"])
        self.assertFalse(fb["state_changed"])

    def test_greeting(self):
        r = self.say("hi")
        self.assertIn("Pip here", r["reply"])

    def test_clock(self):
        r = self.say("what time is it")
        self.assertIn("17:30", r["reply"])
        self.assertIn("Seoul", r["reply"])


if __name__ == "__main__":
    unittest.main()
