/* Elf on the Sprite — front-end (vanilla JS, no dependencies) */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);

  // ------------------------------------------------------------ pixel elf
  const PALETTE = {
    g: '#e8b64c',   // gold bobble
    h: '#2f8a5b',   // hat
    H: '#1d6442',   // hat shade
    r: '#c2453b',   // trim / scarf
    s: '#f2c69d',   // skin
    k: '#2a1a12',   // eyes
    b: '#6b4226',   // boots
  };
  const PIP_ROWS = [
    '.....g......',
    '....ggg.....',
    '...hhhhh....',
    '..hhhhhhh...',
    '..hhhhhhh...',
    '.hhhhhhhhh..',
    '.HHHHHHHHH..',
    '.rrrrrrrrr..',
    '..sssssss...',
    '.sksssssks..',
    '.sssssssss..',
    '..ssrrrss...',
    '...rrrrr....',
    '..rrrrrrr...',
    '...ss.ss....',
    '...bb.bb....',
  ];

  function buildPip() {
    const host = $('#pipArt');
    if (!host) return;
    const NS = 'http://www.w3.org/2000/svg';
    const rows = PIP_ROWS;
    const cols = rows[0].length;
    const cell = 7;
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', `0 0 ${cols} ${rows.length}`);
    svg.setAttribute('width', String(cols * cell));
    svg.setAttribute('height', String(rows.length * cell));
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Pip the pixel elf');
    rows.forEach((row, y) => {
      [...row].forEach((ch, x) => {
        if (ch === '.' || !PALETTE[ch]) return;
        const rect = document.createElementNS(NS, 'rect');
        rect.setAttribute('x', String(x));
        rect.setAttribute('y', String(y));
        rect.setAttribute('width', '1');
        rect.setAttribute('height', '1');
        rect.setAttribute('fill', PALETTE[ch]);
        svg.appendChild(rect);
      });
    });
    host.replaceChildren(svg);
  }

  // ------------------------------------------------------------ api + state
  let STATE = null;

  async function api(path, { method = 'GET', body } = {}) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    return res.json();
  }

  const els = {
    statusText: $('#statusText'),
    dispatchMeta: $('#dispatchMeta'),
    dispatchBody: $('#dispatchBody'),
    dispatchBtn: $('#dispatchBtn'),
    chatLog: $('#chatLog'),
    chatMeta: $('#chatMeta'),
    chatForm: $('#chatForm'),
    chatInput: $('#chatInput'),
    chips: $('#chips'),
    taskForm: $('#taskForm'),
    taskInput: $('#taskInput'),
    taskList: $('#taskList'),
    listMeta: $('#listMeta'),
    ghBadge: $('#ghBadge'),
    ghBody: $('#ghBody'),
    factsList: $('#factsList'),
    callLog: $('#callLog'),
    sweaterBtn: $('#sweaterBtn'),
  };

  // ------------------------------------------------------------ dates
  const MONTHS = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function todayIso(state) {
    return String((state && state.now_kst) || '').slice(0, 10);
  }
  function daysBetween(aIso, bIso) {
    const a = Date.parse(aIso + 'T00:00:00Z');
    const b = Date.parse(bIso + 'T00:00:00Z');
    return Math.round((b - a) / 86400000);
  }
  function fmtDue(iso) {
    const p = iso.split('-').map(Number);
    return `${MONTHS[p[1]] || p[1]} ${p[2]}`;
  }
  function dueInfo(due, state) {
    if (!due) return null;
    const today = todayIso(state);
    const delta = daysBetween(today, due);
    if (delta < 0) return { label: `overdue ${fmtDue(due)}`, short: 'overdue', cls: 'overdue' };
    if (delta === 0) return { label: 'due today', short: 'today', cls: 'today' };
    if (delta === 1) return { label: 'due tomorrow', short: 'tomorrow', cls: 'soon' };
    return { label: `due ${fmtDue(due)} · D-${delta}`, short: `${fmtDue(due)} · D-${delta}`, cls: 'soon' };
  }
  function kstTime(iso) {
    try {
      return new Date(iso).toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit' });
    } catch (e) { return ''; }
  }

  // ------------------------------------------------------------ render: all
  function renderAll() {
    if (!STATE) return;
    const s = STATE.sprite || {};
    els.statusText.textContent = `Sprite "${s.name || 'elf'}" · awake · boot ${s.boot_id || '—'}… · ${s.wakes || 0} wake(s) remembered`;
    els.chatMeta.textContent = `${(STATE.stats && STATE.stats.turns) || 0} turn(s) handled`;
    renderDispatch();
    renderTasks();
    renderConnectors();
    renderFacts();
  }

  // ------------------------------------------------------------ dispatch
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function addDispatchGroup(container, title, cls, tasks) {
    const g = el('div', 'dgroup ' + cls);
    g.appendChild(el('h3', '', title));
    for (const t of tasks) {
      const row = el('div', 'ditem ' + cls);
      row.appendChild(el('span', 'dot'));
      row.appendChild(el('span', 'idno', '#' + t.id));
      row.appendChild(el('span', 'tx', t.text));
      const info = dueInfo(t.due, STATE);
      if (info) row.appendChild(el('span', 'when', info.label));
      g.appendChild(row);
    }
    container.appendChild(g);
  }

  function renderDispatch() {
    const d = STATE.dispatch;
    const body = els.dispatchBody;
    body.replaceChildren();
    if (!d) {
      els.dispatchMeta.textContent = 'not built yet';
      body.appendChild(el('p', 'dempty', 'No dispatch yet — press “Build it now”.'));
      return;
    }
    els.dispatchMeta.textContent = `${d.built_at_kst} · ${d.trigger}`;

    body.appendChild(el('div', 'dispatch-date', `${d.greeting} — ${d.date_label}`));
    const season = el('div', 'season');
    if (d.season && d.season.hackmas_day) season.appendChild(el('span', 'pill gold', `Hack-mas Day ${d.season.hackmas_day}`));
    if (d.season && d.season.days_to_new_year != null) {
      const n = d.season.days_to_new_year;
      season.appendChild(el('span', 'pill', n === 0 ? 'New Year is today' : n === 1 ? 'New Year is tomorrow' : `${n} days to New Year`));
    }
    if (season.childNodes.length) body.appendChild(season);

    const openTotal = (d.overdue || []).length + (d.today || []).length + (d.soon || []).length + (d.later || []).length + (d.undated || []).length;
    if (openTotal === 0) {
      body.appendChild(el('p', 'dempty', 'The List is clear ✓ — add something and Pip will fold it into the next dispatch.'));
    } else {
      if ((d.overdue || []).length) addDispatchGroup(body, 'Due now', 'overdue', d.overdue);
      else body.appendChild(el('p', 'dempty', 'Nothing overdue ✓'));
      if ((d.today || []).length) addDispatchGroup(body, 'Due today', 'today', d.today);
      if ((d.soon || []).length) addDispatchGroup(body, 'Next 3 days', 'soon', d.soon);
      if ((d.later || []).length) addDispatchGroup(body, `Later — ${d.later.length} dated further out`, 'soon', d.later.slice(0, 4));
      if ((d.undated || []).length) addDispatchGroup(body, `Waiting — ${d.undated.length} without a date`, 'undated', d.undated.slice(0, 5));
    }

    const gh = d.github;
    const ghLine = el('div', 'dispatch-gh');
    if (gh && gh.ok && (gh.items || []).length) {
      ghLine.appendChild(el('strong', '', 'GitHub '));
      ghLine.appendChild(document.createTextNode(`· ${gh.items[0]}`));
    } else if (gh && gh.ok) {
      ghLine.appendChild(el('strong', '', 'GitHub '));
      ghLine.appendChild(document.createTextNode('· quiet — no recent public activity.'));
    } else if (gh && gh.connected) {
      ghLine.appendChild(el('strong', '', 'GitHub '));
      ghLine.appendChild(document.createTextNode(`· connector connected, call failed (${gh.error || 'error'})`));
    } else if (gh) {
      ghLine.appendChild(el('strong', '', 'GitHub '));
      ghLine.appendChild(document.createTextNode('· connector not connected to this Sprite yet.'));
    }
    if (ghLine.childNodes.length) body.appendChild(ghLine);

    body.appendChild(el('blockquote', 'note', `${d.note} — Pip`));
  }

  // ------------------------------------------------------------ tasks
  function renderTasks() {
    const tasks = (STATE && STATE.tasks) || [];
    const open = tasks.filter((t) => !t.done);
    const done = tasks.filter((t) => t.done);
    els.listMeta.textContent = `${open.length} open · ${done.length} done`;
    els.taskList.replaceChildren();

    if (!tasks.length) {
      els.taskList.appendChild(el('li', 'empty-list', 'The List is empty. Add the first thing above.'));
      return;
    }
    const byDue = [...open].sort((a, b) => {
      if (a.due && b.due) return a.due < b.due ? -1 : a.due > b.due ? 1 : a.id - b.id;
      if (a.due) return -1;
      if (b.due) return 1;
      return a.id - b.id;
    });
    const doneSorted = [...done].sort((a, b) => String(b.done_at || '').localeCompare(String(a.done_at || '')));
    for (const t of [...byDue, ...doneSorted]) els.taskList.appendChild(taskRow(t));
  }

  function taskRow(t) {
    const li = el('li', 'task' + (t.done ? ' done' : ''));

    const check = el('button', 'check', '✓');
    check.type = 'button';
    check.setAttribute('aria-pressed', t.done ? 'true' : 'false');
    check.setAttribute('aria-label', t.done ? `Put #${t.id} back on the List` : `Strike off #${t.id}`);
    check.addEventListener('click', () => toggleTask(t.id));

    const id = el('span', 'id', '#' + t.id);
    const text = el('span', 'text', t.text);
    li.append(check, id, text);

    if (!t.done) {
      const info = dueInfo(t.due, STATE);
      if (info) li.appendChild(el('span', 'due ' + info.cls, info.short));
    }
    const del = el('button', 'del', '×');
    del.type = 'button';
    del.setAttribute('aria-label', `Delete #${t.id}`);
    del.addEventListener('click', () => deleteTask(t.id));
    li.appendChild(del);
    return li;
  }

  async function toggleTask(id) {
    try {
      const res = await api('/api/tasks/toggle', { method: 'POST', body: { id } });
      if (res && res.ok) { STATE = res.state; renderAll(); }
    } catch (e) { /* leave UI as is */ }
  }
  async function deleteTask(id) {
    try {
      const res = await api('/api/tasks/delete', { method: 'POST', body: { id } });
      if (res && res.ok) { STATE = res.state; renderAll(); }
    } catch (e) { /* leave UI as is */ }
  }

  // ------------------------------------------------------------ github card
  // ------------------------------------------------------------ connectors card
  function renderConnectors() {
    const c = STATE.connector || {};
    const gh = c.github || {};
    const fly = c.fly || {};
    const calls = c.recent_calls || [];
    const dgh = STATE.dispatch && STATE.dispatch.github;
    const badge = els.ghBadge;
    const body = els.ghBody;
    body.replaceChildren();

    const n = (gh.connected ? 1 : 0) + (fly.connected ? 1 : 0);
    badge.textContent = n ? `${n} connected ✓` : 'none connected';
    badge.className = 'badge ' + (n ? 'ok' : 'off');

    // ---- Fly.io Machines (read-only) ----
    const flyBox = el('div', 'con-block');
    const flyHead = el('div', 'con-head');
    flyHead.appendChild(el('strong', '', 'Fly.io Machines'));
    flyHead.appendChild(el('span', 'badge-inline ' + (fly.connected ? 'ok' : 'off'), fly.connected ? 'connected ✓' : 'not connected'));
    if (fly.connected) flyHead.appendChild(el('span', 'muted small', 'read-only'));
    flyBox.appendChild(flyHead);
    if (fly.connected) {
      flyBox.appendChild(el('p', 'gh-note', 'The org token lives in Fly.io; Pip calls api.machines.dev through the Sprites connector gateway — nothing to leak on this Sprite.'));
      const lastFly = [...calls].reverse().find((x) => String(x.path || '').includes('/v1/apps'));
      if (lastFly) {
        flyBox.appendChild(el('p', 'gh-note', `Last call: GET ${lastFly.path} → ${lastFly.status} in ${lastFly.ms} ms · ${kstTime(lastFly.ts)} KST`));
      }
      flyBox.appendChild(el('p', 'gh-note', 'Ask Pip “fly apps” to list the apps in your Fly org any time.'));
    } else {
      flyBox.appendChild(el('p', 'gh-note', 'Not connected. Add it in the Fly.io dashboard → Sprites → Connectors → Fly.io Machines (name prefix “elf”).'));
    }
    body.appendChild(flyBox);

    // ---- GitHub ----
    const ghBox = el('div', 'con-block');
    const ghHead = el('div', 'con-head');
    ghHead.appendChild(el('strong', '', 'GitHub'));
    ghHead.appendChild(el('span', 'badge-inline ' + (gh.connected ? 'ok' : 'off'), gh.connected ? 'connected ✓' : (gh.restricted ? 'restricted' : 'not connected')));
    ghBox.appendChild(ghHead);

    if (dgh && dgh.ok) {
      const prof = dgh.profile || {};
      const who = el('div', 'gh-who');
      who.appendChild(el('strong', '', '@' + (prof.login || dgh.handle || STATE.handle)));
      who.appendChild(el('span', 'muted', `${prof.public_repos ?? '–'} public repos · ${prof.followers ?? 0} followers`));
      ghBox.appendChild(who);

      if ((dgh.items || []).length) {
        const ul = el('ul', 'gh-items');
        for (const it of dgh.items) ul.appendChild(el('li', '', it));
        ghBox.appendChild(ul);
      } else {
        ghBox.appendChild(el('p', 'gh-note', 'No recent public activity.'));
      }
      if ((dgh.repos || []).length) {
        const chips = el('div', 'gh-repos');
        for (const r of dgh.repos) {
          const bits = [r.name];
          if (r.language) bits.push(r.language);
          if (r.stars != null) bits.push('★' + r.stars);
          if (r.pushed_rel) bits.push(r.pushed_rel);
          chips.appendChild(el('span', 'repo-chip', bits.join(' · ')));
        }
        ghBox.appendChild(chips);
      }
      const first = (dgh.calls || [])[0];
      ghBox.appendChild(el('p', 'gh-note',
        first
          ? `Fetched through the Sprites connector gateway — GET ${first.path} → ${first.status} in ${first.ms} ms. No GitHub token lives on this Sprite.`
          : 'Fetched through the Sprites connector gateway. No GitHub token lives on this Sprite.'));
    } else if (gh.connected) {
      ghBox.appendChild(el('p', 'gh-note', 'Connected. Ask Pip for a “github pulse” or build a dispatch to pull fresh activity.'));
    } else {
      ghBox.appendChild(el('p', 'gh-note', 'Not connected to this Sprite yet. The gateway call is already built in: add the GitHub connector in the Fly.io dashboard → Sprites → Connectors → GitHub (name prefix “elf”) and the same code starts using it — still with no token on this Sprite.'));
    }
    body.appendChild(ghBox);
  }

  // ------------------------------------------------------------ under the hood
  function badgeInline(text, ok) {
    return el('span', 'badge-inline ' + (ok ? 'ok' : 'off'), text);
  }

  function renderFacts() {
    const s = STATE.sprite || {};
    const gh = (STATE.connector && STATE.connector.github) || {};
    const fly = (STATE.connector && STATE.connector.fly) || {};
    const facts = STATE.facts || [];
    const ul = els.factsList;
    ul.replaceChildren();

    const row = (k, v) => {
      const li = el('li');
      li.appendChild(el('span', 'k', k));
      const val = el('span', 'v');
      if (typeof v === 'string') val.textContent = v;
      else val.appendChild(v);
      li.appendChild(val);
      ul.appendChild(li);
    };

    row('Sprite', `${s.name || 'elf'} · Fly.io Sprites 2 · sleeps when idle, wakes on a request or a schedule`);
    row('Boot', `${s.boot_id || '—'}… · ${s.boots || 1} boot id(s) · ${s.wakes || 0} wake(s) after sleep` +
      (!s.uptime_s ? '' : ` · up ${Math.floor(s.uptime_s / 60)}m ${s.uptime_s % 60}s since last boot`));

    const ghVal = el('span');
    if (gh.connected) {
      ghVal.appendChild(badgeInline('connected ✓', true));
      ghVal.appendChild(document.createTextNode(' — key stays in Fly.io, not on this Sprite'));
    } else {
      ghVal.appendChild(badgeInline(gh.restricted ? 'restricted' : 'not connected', false));
    }
    row('GitHub connector', ghVal);

    if (gh.connected && gh.gateway) {
      const val = el('span');
      val.appendChild(el('code', '', gh.gateway));
      row('GitHub gateway', val);
    }

    const flyVal = el('span');
    if (fly.connected) {
      flyVal.appendChild(badgeInline('connected ✓', true));
      flyVal.appendChild(document.createTextNode(' — read-only, token stays in Fly.io'));
    } else {
      flyVal.appendChild(badgeInline('not connected', false));
    }
    row('Fly.io Machines connector', flyVal);
    if (fly.connected && fly.gateway) {
      const val = el('span');
      val.appendChild(el('code', '', fly.gateway));
      row('Fly gateway', val);
    }
    row('Little book', `${facts.length} fact(s) remembered`);
    row('Chat turns', String((STATE.stats && STATE.stats.turns) || 0));

    const calls = (STATE.connector && STATE.connector.recent_calls) || [];
    els.callLog.replaceChildren();
    if (!calls.length) {
      els.callLog.appendChild(el('li', '', 'No connector calls logged yet.'));
    } else {
      for (const c of [...calls].reverse()) {
        const li = el('li');
        li.appendChild(el('span', '', `${c.method || 'GET'} ${c.path || ''}`));
        li.appendChild(el('span', c.ok ? 'st-ok' : 'st-bad', `→ ${c.status ?? '—'}`));
        li.appendChild(el('span', '', `${c.ms ?? '—'} ms`));
        li.appendChild(el('span', '', kstTime(c.ts) + ' KST'));
        els.callLog.appendChild(li);
      }
    }
  }

  // ------------------------------------------------------------ chat
  const KIND = { thought: 'THINK', tool: 'TOOL', connector: 'CONNECTOR', observation: 'OBSERVE' };

  function renderTrace(trace) {
    const det = document.createElement('details');
    det.className = 'trace';
    det.open = true;
    const sum = document.createElement('summary');
    sum.textContent = `agent trace · ${trace.length} step${trace.length === 1 ? '' : 's'}`;
    det.appendChild(sum);
    const ol = document.createElement('ol');
    for (const step of trace) {
      const li = document.createElement('li');
      const kind = el('span', 'tkind ' + (step.type || ''), KIND[step.type] || String(step.type || '').toUpperCase());
      let text = step.text || '';
      if (step.type === 'tool' && step.name) text = `${step.name} · ${text}`;
      li.append(kind, el('span', 'ttext', text));
      ol.appendChild(li);
    }
    det.appendChild(ol);
    return det;
  }

  function collapseTraces() {
    document.querySelectorAll('#chatLog details.trace[open]').forEach((d) => { d.open = false; });
  }

  function addMessage(role, text, trace) {
    const wrap = el('div', 'msg ' + role);
    if (role === 'user') {
      wrap.textContent = text;
    } else {
      wrap.appendChild(el('div', 'bubble', text));
      if (trace && trace.length) wrap.appendChild(renderTrace(trace));
    }
    els.chatLog.appendChild(wrap);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
    return wrap;
  }

  let chatting = false;
  async function sendChat(message) {
    const msg = String(message || '').trim();
    if (!msg || chatting) return;
    chatting = true;
    collapseTraces();
    addMessage('user', msg);
    const typing = addMessage('pip', 'Pip is thinking…');
    typing.classList.add('typing');
    try {
      const res = await api('/api/chat', { method: 'POST', body: { message: msg } });
      typing.remove();
      if (res && res.ok) {
        addMessage('pip', res.reply, res.trace);
        if (res.state) { STATE = res.state; renderAll(); }
      } else {
        addMessage('pip', 'Hmm — that one bounced off the Sprite. Try again in a moment.');
      }
    } catch (e) {
      typing.remove();
      addMessage('pip', 'Hmm — I could not reach the Sprite. It may be waking up; give it a second and try again.');
    } finally {
      chatting = false;
    }
  }

  // ------------------------------------------------------------ dispatch build
  function dispatchIsStale(state) {
    const d = state && state.dispatch;
    if (!d) return true;
    if (d.date_iso !== todayIso(state)) return true;
    const built = Date.parse(d.built_at) || 0;
    for (const t of state.tasks || []) {
      if ((Date.parse(t.created_at) || 0) > built) return true;
      if (t.done_at && (Date.parse(t.done_at) || 0) > built) return true;
    }
    return false;
  }

  async function buildDispatch(announce) {
    els.dispatchBtn.disabled = true;
    try {
      const res = await api('/api/dispatch', { method: 'POST', body: {} });
      if (res && res.ok) {
        STATE = res.state;
        renderAll();
        if (announce) addMessage('pip', res.reply, res.dispatch && res.dispatch.trace);
      }
    } catch (e) { /* ignore */ }
    els.dispatchBtn.disabled = false;
  }

  // ------------------------------------------------------------ sweater mode
  function initSweater() {
    let on = false;
    try { on = localStorage.getItem('elf-sweater') === '1'; } catch (e) { /* ignore */ }
    const apply = (v) => {
      document.body.classList.toggle('sweater', v);
      els.sweaterBtn.setAttribute('aria-pressed', v ? 'true' : 'false');
      els.sweaterBtn.textContent = v ? '🎄 Sweater mode: ON' : '🎄 Sweater mode';
    };
    apply(on);
    els.sweaterBtn.addEventListener('click', () => {
      const next = !document.body.classList.contains('sweater');
      apply(next);
      try { localStorage.setItem('elf-sweater', next ? '1' : '0'); } catch (e) { /* ignore */ }
    });
  }

  // ------------------------------------------------------------ events
  function bindEvents() {
    els.chatForm.addEventListener('submit', (ev) => {
      ev.preventDefault();
      const v = els.chatInput.value;
      els.chatInput.value = '';
      sendChat(v);
    });
    els.chips.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.chip');
      if (btn) sendChat(btn.dataset.msg || btn.textContent);
    });
    els.taskForm.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const text = els.taskInput.value.trim();
      if (!text) return;
      els.taskInput.value = '';
      try {
        const res = await api('/api/tasks', { method: 'POST', body: { text } });
        if (res && res.ok) {
          collapseTraces();
          addMessage('pip', res.reply, res.trace);
          STATE = res.state; renderAll();
        }
      } catch (e) { /* ignore */ }
    });
    els.dispatchBtn.addEventListener('click', () => buildDispatch(true));
  }

  // ------------------------------------------------------------ init
  function welcomeText() {
    const s = STATE || {};
    const conn = (s.connector && s.connector.github) || {};
    const fly = (s.connector && s.connector.fly) || {};
    const bits = [];
    bits.push(conn.connected
      ? 'GitHub is wired up through a Sprites connector (the token stays in Fly.io, never on my disk).'
      : 'The GitHub connector is not hooked up to this Sprite yet.');
    if (fly.connected) bits.push('Fly.io Machines is connected read-only through another Sprites connector.');
    return `Hi, I'm Pip — a tiny elf who lives on this Fly.io Sprite (disk, naps and all). I keep the List, remember facts in my little book, write your daily dispatch, and check GitHub for you. ${bits.join(' ')}` + '\nTry a chip below, or just type a message.';
  }

  async function init() {
    buildPip();
    initSweater();
    bindEvents();
    try {
      STATE = await api('/api/state');
    } catch (e) {
      els.statusText.textContent = 'could not reach the Sprite — reload to wake it';
      return;
    }
    renderAll();
    addMessage('pip', welcomeText());
    if (dispatchIsStale(STATE)) await buildDispatch(false);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
