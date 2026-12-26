#!/usr/bin/env python3
"""Scheduled job: write the morning dispatch while the user sleeps.

A Sprite automation runs this at 22:00 UTC (07:00 KST) every day:

    sprite-env automation create morning-dispatch \
        --cron '0 22 * * *' \
        --exec -- /usr/bin/python3 /home/sprite/elf/app/dispatch_job.py

The Sprite wakes for the run, the dispatch (list + GitHub via connector) is
saved to the state file on disk, and the Sprite goes back to sleep.
"""
from __future__ import annotations

from elf_agent import build_dispatch, dispatch_text
from elf_connector import Connectors
from elf_store import Store, now_iso


def main() -> int:
    store = Store()
    conns = Connectors()
    dispatch = build_dispatch(store, conns, trigger="07:00 automation")

    def _stamp(st):
        st["last_automation"] = now_iso()

    store.update(_stamp)
    print(dispatch_text(dispatch))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
