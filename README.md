# Elf on the Sprite 🎄

**Pip** is a tiny personal agent that lives on a [Fly.io Sprite](https://fly.io/sprites) — a hardware-isolated Linux computer with a durable disk that sleeps when idle and wakes when work arrives.

Pip keeps your to-do list (**the List**), remembers facts in **the little book** on its own disk, wakes up on a schedule to write your **daily dispatch**, and reaches **GitHub through a Sprites connector** — the OAuth token stays in Fly.io and never enters the Sprite.

| | |
|---|---|
| **Live demo** | <https://elf-caktm.sprites.app> |
| **Built for** | [Hack-mas 2026 (Fly.io)](https://fly.io/hackmas/) · Dec 26, 2026 – Jan 1, 2027 |
| **Hack-mas checklist** | Runs on a Fly.io Sprite ✓ · Uses a Sprites connector (GitHub, through the gateway) ✓ |
| **Stack** | Python 3 standard library only, vanilla HTML/CSS/JS — no build step, no external fonts, no API keys |
| **Tests** | `python3 -m unittest discover -s tests -v` → 20 tests |

> **One-sentence pitch:** A personal elf that lives on a Sprite: it keeps your list, remembers on disk across sleeps, wakes itself at 7 a.m. to write your dispatch, and calls GitHub through a Sprites connector without ever holding the key.

---

## What Pip does

Open the live URL (the request wakes the sleeping Sprite in about a second — its files are right where it left them) and you get:

- **Today's dispatch** — greeting, date, *Hack-mas Day N* / days to New Year, anything overdue, due today, due in the next three days, things waiting without a date, your latest GitHub activity, and one line of advice. Built on demand when you arrive, or by the 07:00 KST automation while you sleep.
- **Ask Pip** — a small command bar. Every answer shows the agent trace: what Pip thought, which tool it called, what came back (including each GitHub gateway call with status and latency).
- **The List** — add tasks (`wrap gifts by Dec 30` — natural-language due dates are parsed), tick them off, delete them. Stored on the Sprite's disk.
- **GitHub pulse** — recent public activity for the configured handle, pulled live through the Sprites connector gateway.
- **Under the hood** — Sprite boot id, how many boots it remembers on disk, connector state, gateway URL, and the recent connector call log.
- **🎄 Sweater mode** — a gloriously tacky theme toggle (a nod to the *Ugliest Sweater Award*). Off by default.

### Things to type

| Say this | Pip does |
|---|---|
| `add wrap gifts by Dec 30` | adds a task and parses the due date (`by friday`, `tomorrow`, `2027-01-05`, `12월 30일까지` all work) |
| `what's on my list` | reads the List back with due labels (`due today`, `D-4`, `overdue`) |
| `done 2` · `complete wrap gifts` | strikes a task off |
| `remove 2` | drops a task |
| `remember: I'm in Busan` | writes a fact to the little book (persisted on disk) |
| `what do you remember` | reads the little book |
| `github pulse` | calls GitHub through the Sprites connector gateway |
| `build my dispatch` | builds today's dispatch: List + clock + GitHub |
| `status` | Sprite facts, boot ids, connector state, last connector call |
| `help` | the short list |

Pip is honest about being small: it is a transparent, rule-based tool-using agent, not a hidden LLM. That is a design choice — the whole agent runs inside the Sprite on the Free plan with no API keys and no extra billing.

---

## Why it's an agent, not just a page

1. **Plan → act → observe → reply loop.** Every chat turn is classified into an intent (plan), runs one or more tools (act), gets results (observe) and replies. The trace is returned to the UI and shown under each answer.
2. **Tools, not hard-coded pages.**
   `list.add` · `list.read` · `list.done` · `list.remove` · `memory.write` · `memory.read` · `connector.github` (github pulse) · `dispatch.build` · `clock.now` · `connector.status`
3. **Persistent memory across sleeps.** Everything Pip knows is one JSON file on the Sprite's durable disk (`data/state.json`): tasks, facts, the latest dispatch, connector call log, and the kernel boot ids it has seen. The header's *"N wake(s) remembered"* is read from that file — proof the disk survives sleep and restart.
4. **Scheduled autonomy.** A Sprite automation (`morning-dispatch`, cron `0 22 * * *` UTC = **07:00 KST**) wakes the sleeping Sprite, runs `app/dispatch_job.py`, writes the dispatch (List + GitHub via connector) and lets the Sprite go back to sleep.
5. **Connector-mediated external action.** GitHub calls go to `http://sprite.internal/v1/gateway/github/<connection_id>/...` with **no `Authorization` header**. The Sprites gateway identifies the calling Sprite, applies the connector's access policy, attaches the stored OAuth credential and forwards to `api.github.com`. Pip's code and disk contain no GitHub token.
6. **Honest failure.** If the connector is missing, restricted or the upstream errors, Pip says so in plain words (and shows the gateway status in the trace) instead of pretending.

---

## Architecture

```
Fly.io organization (Free plan, $1 welcome credit)
│
├── Sprite "elf"  (Sprites 2 · durable root disk · auto-sleep when idle)
│   ├── service `http`  →  python3 app/server.py  :8080
│   │        public URL: https://elf-caktm.sprites.app   (wakes the Sprite on request)
│   ├── automation `morning-dispatch`  ·  cron 0 22 * * * (UTC) = 07:00 KST
│   │        → python3 app/dispatch_job.py   (wakes, builds the dispatch, sleeps again)
│   ├── /home/sprite/elf/          ← this repository (cloned from GitHub)
│   ├── /home/sprite/elf/data/     ← state.json (tasks, facts, dispatch, connector log, boots)
│   └── no credentials anywhere on disk
│
└── Sprites connector gateway  http://sprite.internal/v1/gateway/github/<connection>
         ├── Fly.io stores the GitHub OAuth credential for "Sprites by fly.io"
         ├── access policy: only Sprites whose name starts with `elf`
         └── forwards to https://api.github.com  (events, repos, profile)
```

### Agent loop (what the UI trace shows)

```
THINK      Intent: GitHub pulse via Sprites connector
CONNECTOR  GET /users/Hoya1203/events/public?per_page=30 → 200 · 318 ms
CONNECTOR  GET /users/Hoya1203/repos?sort=pushed&per_page=4 → 200 · 211 ms
OBSERVE    12 public events → 5 lines
Pip        • 2h ago · pushed 2 commits to Hoya1203/elf-on-the-sprite — “Add pixel elf”
```

---

## Run it on your own Sprite

You need [flyctl](https://fly.io/docs/flyctl/install/) (v0.5.34+) and a Fly.io account on the Free plan.

```bash
fly auth login

# 1. a Sprite (Sprites 2, sleeps after 2 minutes idle)
fly sprites create elf --skip-console --idle-timeout 2m --max-cpus 2 --max-ram-gb 2

# 2. put the code on its disk
fly sprites exec -s elf -- git clone https://github.com/Hoya1203/elf-on-the-sprite.git /home/sprite/elf

# 3. run the web app as the Sprite's `http` service (port 8080)
fly sprites exec -s elf -- sprite-env services create http --http-port 8080 --restart always -- \
  /usr/bin/python3 /home/sprite/elf/app/server.py

# 4. wake up at 07:00 KST (22:00 UTC) every day to write the dispatch
fly sprites exec -s elf -- sprite-env automation create morning-dispatch \
  --cron '0 22 * * *' --exec -- /usr/bin/python3 /home/sprite/elf/app/dispatch_job.py

# 5. make the URL public (optional — by default only org admins can open it)
fly sprites config update -s elf elf --url-auth public
```

Then connect GitHub in the dashboard (no key goes into the Sprite):

1. Fly.io dashboard → your org → **Sprites → Connectors → Add connector → GitHub**
2. **Name prefix:** `elf` (only this Sprite may use the connection) → **Continue with GitHub** → authorize *Sprites by fly.io*
3. Save the access policy. Inside the Sprite `sprite-env connectors find github` should now say `"match": "connected"`.

Environment knobs (all optional):

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | HTTP port of the `http` service |
| `ELF_DATA_DIR` | `<repo>/data` | where `state.json` lives (the durable disk) |
| `ELF_GITHUB_HANDLE` | `Hoya1203` | whose public GitHub activity to show |

---

## HTTP API

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/` | — | the single-page UI |
| GET | `/health` | — | `{"ok": true, ...}` |
| GET | `/api/state` | — | everything the UI renders (tasks, facts, dispatch, connector, sprite facts) |
| POST | `/api/chat` | `{"message": "github pulse"}` | `{reply, trace[], state_changed, state}` |
| POST | `/api/tasks` | `{"text": "wrap gifts by Dec 30"}` | `{reply, trace[], state}` |
| POST | `/api/tasks/toggle` | `{"id": 3}` | `{task, state}` |
| POST | `/api/tasks/delete` | `{"id": 3}` | `{removed, state}` |
| POST | `/api/dispatch` | `{}` | `{dispatch, reply, state}` |
| POST | `/api/pulse` | `{}` | `{github: {ok, items, repos, calls[]}, state}` |

---

## Repo layout

```
app/
  server.py          stdlib ThreadingHTTPServer: UI + JSON API (port 8080)
  elf_agent.py       Pip's brain: intent parser, date parsing, tools, dispatch builder
  elf_connector.py   Sprites connector gateway client (GitHub pulse, connector status)
  elf_store.py       atomic JSON state on the durable disk + flock + boot-id tracking
  dispatch_job.py    the scheduled morning job (run by the Sprite automation)
  static/
    index.html       the page
    style.css        hand-rolled stylesheet (+ Sweater mode)
    app.js           pixel-elf SVG renderer, rendering, chat, trace, sweater toggle
    favicon.svg
tests/
  test_agent.py      20 unittest cases (no network): date parsing, tasks, memory,
                     connector success/failure, dispatch sections, chat routing
scripts/
  sprite_setup.sh    the commands above, in one script
docs/
  screenshots/       evidence from the live Sprite
```

---

## Privacy & safety notes

- **No secrets in this repo and none on the Sprite.** `.env`, `data/` and `__pycache__` are git-ignored. The GitHub credential lives only in Fly.io's connector store.
- **The demo URL is public**, so it shows public data only: a demo List, facts anyone can add, and GitHub's *public* API for the configured handle. Delete the Sprite (`fly sprites destroy -s elf`) to wipe everything, including its disk.
- **Connector scope is narrow:** the connection's access policy only admits Sprites whose name starts with `elf`. Revoke the OAuth grant any time at GitHub → Settings → Applications → *Sprites by fly.io*.
- **Input bounds:** chat messages ≤ 500 chars, tasks ≤ 200 chars; all rendering uses `textContent` (no HTML injection); state writes are atomic (`os.replace`) and flock-guarded so the server and the automation can share the file.
- **Costs:** `--max-cpus 2 --max-ram-gb 2 --idle-timeout 2m` keeps the Sprite small and quick to sleep. A sleeping Sprite costs only cold storage; the whole demo fits comfortably inside the Free plan's $1 welcome credit.

---

## Ugly Sweater Award 🧶

Press **🎄 Sweater mode** in the corner: striped knit background, blinking lights, Comic Sans, dashed borders and a drop shadow you can see from the North Pole. Pip's concept — *a Christmas elf literally living on a "sprite"* — was built for it.

---

Built during Hack-mas 2026 (December 26, 2026) by [@Hoya1203](https://github.com/Hoya1203). MIT licensed.
