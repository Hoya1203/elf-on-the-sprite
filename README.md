# Elf on the Sprite 🎄

**Pip** is a tiny personal agent that lives on a [Fly.io Sprite](https://fly.io/sprites) — a hardware-isolated Linux computer with a durable disk that sleeps when idle and wakes when work arrives.

Pip keeps your to-do list (**the List**), remembers facts in **the little book** on its own disk, wakes up on a schedule to write your **daily dispatch**, and reaches external APIs through **Sprites connectors** — the credential stays in Fly.io and never enters the Sprite.

| | |
|---|---|
| **Live demo** | <https://elf-caktm.sprites.app> |
| **Demo video** | <https://youtu.be/3sI2-t0fvLA> (1:16, unlisted, with narration) |
| **Code** | <https://github.com/Hoya1203/elf-on-the-sprite> |
| **Built for** | [Hack-mas 2026 (Fly.io)](https://fly.io/hackmas/) · Dec 26, 2026 – Jan 1, 2027 |
| **Hack-mas checklist** | Runs on a Fly.io Sprite (Sprites 2) ✓ · Uses a Sprites connector through the gateway — **Fly.io Machines** (read-only, live on this Sprite) ✓ · a **GitHub** connector path is built in and switches on the moment a GitHub connection is added in the dashboard |
| **Stack** | Python 3 standard library only, vanilla HTML/CSS/JS — no build step, no external fonts, no API keys on the Sprite |
| **Tests** | `python3 -m unittest discover -s tests -v` → 22 tests |

> **One-sentence pitch:** A personal elf that lives on a Sprite: it keeps your list, remembers on disk across sleeps, wakes itself at 7 a.m. to write your dispatch, and calls APIs through Sprites connectors without ever holding the key.

---

## What Pip does

Open the live URL (the request wakes the sleeping Sprite in about a second — its files are right where it left them) and you get:

- **Today's dispatch** — greeting, date, *Hack-mas Day N* / days to New Year, anything overdue, due today, due in the next three days, later, things waiting without a date, your latest GitHub activity (when the GitHub connector is connected), and one line of advice. Built on demand when you arrive, or by the **07:00 KST automation** while you sleep.
- **Ask Pip** — a small command bar. Every answer shows the **agent trace**: what Pip thought, which tool it called, what came back (including each connector gateway call with status and latency).
- **The List** — add tasks (`wrap gifts by Dec 30` — natural-language due dates are parsed), tick them off, delete them. Stored on the Sprite's disk.
- **Connectors** — on this Sprite the **Fly.io Machines** connector is live (read-only): `fly apps` calls the Machines API through the Sprites gateway. The **GitHub** pulse path is already built in: add the GitHub connector in the dashboard and it starts working with no redeploy, still with no token on the Sprite.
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
| `fly apps` | lists the apps in your Fly org via the **Fly.io Machines** Sprites connector (read-only) |
| `github pulse` | calls GitHub through the Sprites connector gateway (once the GitHub connection is added) |
| `build my dispatch` | builds today's dispatch: List + clock + connector |
| `status` | Sprite facts, boot ids, connector state, last connector call |
| `help` | the short list |

Pip is honest about being small: it is a transparent, rule-based tool-using agent, not a hidden LLM. That is a design choice — the whole agent runs inside the Sprite on the Free plan with no API keys and no extra billing.

---

## Why it's an agent, not just a page

1. **Plan → act → observe → reply loop.** Every chat turn is classified into an intent (plan), runs one or more tools (act), gets results (observe) and replies. The trace is returned to the UI and shown under each answer.
2. **Tools, not hard-coded pages.**
   `list.add` · `list.read` · `list.done` · `list.remove` · `memory.write` · `memory.read` · `connector.fly_apps` · `connector.github_pulse` · `dispatch.build` · `clock.now` · `connector.status`
3. **Persistent memory across sleeps.** Everything Pip knows is one JSON file on the Sprite's durable disk (`data/state.json`): tasks, facts, the latest dispatch, connector call log, and the kernel boot ids it has seen. The header's *"N wake(s) remembered"* is read from that file — proof the disk survives sleep and restart.
4. **Scheduled autonomy.** A Sprite automation (`morning-dispatch`, cron `0 22 * * *` UTC = **07:00 KST**) wakes the sleeping Sprite, runs `app/dispatch_job.py`, writes the dispatch and lets the Sprite go back to sleep.
5. **Connector-mediated external action.** Calls go to `http://sprite.internal/v1/gateway/...` with **no `Authorization` header**. The Sprites gateway identifies the calling Sprite, applies the connector's access policy, attaches the stored credential and forwards the request. Pip's code and disk contain no credentials.
6. **Honest failure.** If a connector is missing, restricted or the upstream errors, Pip says so in plain words (and shows the gateway status in the trace) instead of pretending.

---

## Connectors on this Sprite

| Connector | Type | Access | Live? |
|---|---|---|---|
| **Fly.io Machines** (`api.machines.dev`) | Custom API · Fly.io org token (read-only) | name prefix `elf` → only this Sprite | ✅ connected — `GET /v1/apps?org_slug=… → 200 · ~100 ms`, response `{"total_apps":0,"apps":[]}` |
| **GitHub** (`api.github.com`) | OAuth · Sprites by fly.io | name prefix `elf` | wired in code; connection not added to the org (adding it requires re-confirming the GitHub password on GitHub's consent screen, so it is left for the owner) |

Verified from inside the Sprite:

```
$ sprite-env connectors find api.machines.dev
{"match":"connected","name":"Fly.io Machines","provider":"custom_api",
 "gateway":"http://sprite.internal/v1/gateway/custom_api/sR5v94RGW-QHPBnhJrRe4A",
 "policy":{"name_prefix":"elf"},"upstream":"api.machines.dev"}

$ curl -sS http://sprite.internal/v1/gateway/custom_api/sR5v94RGW-QHPBnhJrRe4A/v1/apps?org_slug=...
{"total_apps":0,"apps":[]}          # HTTP 200 · no Authorization header sent
```

---

## Architecture

```
Fly.io organization (Free plan, $1 welcome credit)
│
├── Sprite "elf"  (Sprites 2 · durable root disk · auto-sleep after 2 min idle)
│   ├── service `http`  →  python3 app/server.py  :8080
│   │        public URL: https://elf-caktm.sprites.app   (wakes the Sprite on request)
│   ├── automation `morning-dispatch`  ·  cron 0 22 * * * (UTC) = 07:00 KST
│   │        → python3 app/dispatch_job.py   (wakes, builds the dispatch, sleeps again)
│   ├── /home/sprite/elf/          ← this repository (cloned from GitHub)
│   ├── /home/sprite/elf/data/     ← state.json (tasks, facts, dispatch, connector log, boots)
│   └── no credentials anywhere on disk
│
└── Sprites connector gateway  http://sprite.internal/v1/gateway/<provider>/<connection-id>/<path>
         ├── Fly.io Machines (custom_api · sR5v94…): read-only org token held by Fly.io, prefix `elf`
         ├── GitHub (github · OAuth): wired in code, connection pending the owner's consent
         └── the gateway injects the credential — the Sprite never sees it
```

### Agent loop (what the UI trace shows)

```
THINK      Intent: Fly.io Machines via Sprites connector
CONNECTOR  GET /v1/apps?org_slug=346-… → 200 · 119 ms
Pip        Fly.io Machines — read-only, through the Sprites connector gateway (no token on this Sprite):
           • 0 apps in your Fly org — a clean slate. (I'm not a Machine myself: I live on a Sprite.)
```

---

## Screenshots

| | |
|---|---|
| ![Live page](docs/screenshots/01-live-hero.png) | ![fly apps through the connector gateway](docs/screenshots/02-fly-apps-connector-trace.png) |
| The live Sprite at <https://elf-caktm.sprites.app> (Dec 26, 2026) | `fly apps` — the trace shows the gateway call |
| ![Sweater mode](docs/screenshots/03-sweater-mode.png) | |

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
fly sprites config update -s elf --url-auth public

# 6. optional safety cap
fly sprites spend-limit set elf 1
```

Then add a connector in the dashboard (no key goes into the Sprite):

1. Fly.io dashboard → your org → **Sprites → Connectors → Add connector**
2. **Fly.io Machines** → *Read-only* → Generate token → Test connection → Name prefix `elf` → Add connector.
   Inside the Sprite `sprite-env connectors find api.machines.dev` should say `"match": "connected"`.
3. Optional: **GitHub** → Name prefix `elf` → Continue with GitHub → authorize *Sprites by fly.io* → save the policy.
   (GitHub asks for your password again on its consent screen; the token then lives in Fly.io's connector store.)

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
| GET | `/api/state` | — | everything the UI renders (tasks, facts, dispatch, connectors, sprite facts) |
| POST | `/api/chat` | `{"message": "fly apps"}` | `{reply, trace[], state_changed, state}` |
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
  elf_connector.py   Sprites connector gateway client (Fly.io Machines, GitHub, gateway list)
  elf_store.py       atomic JSON state on the durable disk + flock + boot-id tracking
  dispatch_job.py    the scheduled morning job (run by the Sprite automation)
  static/
    index.html       the page
    style.css        hand-rolled stylesheet (+ Sweater mode)
    app.js           pixel-elf SVG renderer, rendering, chat, trace, sweater toggle
    favicon.svg
tests/
  test_agent.py      22 unittest cases (no network): date parsing, tasks, memory,
                     connector success/failure (Fly Machines + GitHub), dispatch sections, chat routing
scripts/
  sprite_setup.sh    the commands above, in one script
docs/
  screenshots/       evidence from the live Sprite
```

---

## Evidence from the live Sprite (2026-12-26, KST)

- Sprite `elf` — Sprites 2, `running`, label `app:elf`, public URL `https://elf-caktm.sprites.app`, spend limit `$1.00` (≈ `$0.01` estimated usage so far).
- **Sleep → wake verified:** the Sprite suspended after 2 minutes idle (`Last running 2026-12-26T08:48:32Z`); the next request woke it in **1.70 s** with the same boot id, uptime continuing, and the on-disk wake counter went 1 → 2 (header shows *“2 wake(s) remembered”*).
- Service `http` — port 8080, `exposure: public`, process `/usr/bin/python3 /home/sprite/elf/app/server.py`.
- Automation `morning-dispatch` — cron `0 22 * * *` UTC, last run `2026-12-26T08:19:45Z` (manual test) exit 0, next `2026-12-26T22:00:00Z` = 07:00 KST.
- Connector `Fly.io Machines` (`custom_api`, read-only) — `match: connected`, policy `name_prefix: elf`, gateway call `GET /v1/apps?org_slug=… → 200` from inside the Sprite.
- Unit tests — 22/22 pass locally and inside the Sprite (`/usr/bin/python3 -m unittest discover -s tests`).
- No credential strings on the Sprite (`grep` over the app dir is empty; the only auth material is held by Fly.io's connector store).

---

## Privacy & safety notes

- **No secrets in this repo and none on the Sprite.** `.env`, `data/` and `__pycache__` are git-ignored. Connector credentials (the Fly.io Machines read-only org token; the GitHub OAuth token if added) live only in Fly.io's connector store.
- **The demo URL is public**, so it shows public/demo data only: a demo List, facts anyone can add, and read-only connector calls. Delete the Sprite (`fly sprites destroy -s elf`) to wipe everything, including its disk.
- **Connector scope is narrow:** the connection's access policy only admits Sprites whose name starts with `elf`. Remove the connection or revoke the GitHub grant any time in the Fly.io dashboard / GitHub settings.
- **Input bounds:** chat messages ≤ 500 chars, tasks ≤ 200 chars; all rendering uses `textContent` (no HTML injection); state writes are atomic (`os.replace`) and flock-guarded so the server and the automation can share the file.
- **Costs:** `--max-cpus 2 --max-ram-gb 2 --idle-timeout 2m` keeps the Sprite small and quick to sleep. A sleeping Sprite costs only cold storage; the whole demo fits comfortably inside the Free plan's $1 welcome credit.

---

## Ugly Sweater Award 🧶

Press **🎄 Sweater mode** in the corner: striped knit background, blinking lights, Comic Sans, dashed borders and a drop shadow you can see from the North Pole. Pip's concept — *a Christmas elf literally living on a "sprite"* — was built for it.

---

Built during Hack-mas 2026 (December 26, 2026) by [@Hoya1203](https://github.com/Hoya1203). MIT licensed.
