'use strict';
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null) continue;
    if (k === 'on') for (const [e, f] of Object.entries(v)) n.addEventListener(e, f);
    else if (k === 'class') n.className = v;
    else if (k === 'vars') for (const [a, b] of Object.entries(v)) n.style.setProperty(a, b);
    else if (k in n && k !== 'role') n[k] = v;
    else n.setAttribute(k, v);
  }
  n.append(...kids.filter((x) => x !== null && x !== undefined && x !== false));
  return n;
};
const icon = (name) => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  u.setAttribute('href', '#i-' + name);
  s.append(u);
  return s;
};

const ART = '../../assets/previews/';
const DARK = '#14161c', LIGHT = '#ffffff';
const WHO = { owen: 'Owen', jack: 'Jack', both: 'Owen and Jack' };
let S = null;                 // latest state from the app. S.os: this is the version for Little Games OS (src/os)
let pick = null;              // id of the game on show
let filter = 'all', query = '', view = 'home', sheet = null, busy = false;
const progress = {};          // id -> 0..1 while installing
const sizes = {};             // id -> { size } of the download

// ---------------------------------------------------------------- colour
const lum = (h) => { const [r, g, b] = [1, 3, 5].map((i) => { const c = parseInt(h.slice(i, i + 2), 16) / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const inkOn = (h) => ((lum(h) + 0.05) / (lum(DARK) + 0.05) > 1.05 / (lum(h) + 0.05) ? DARK : LIGHT);

// ---------------------------------------------------------------- sound
const Sound = (() => {
  const pool = {};
  return (name, gain = 1) => {
    if (!S?.settings.sound || !document.hasFocus()) return;
    const a = (pool[name] ||= Array.from({ length: 3 }, () => new Audio(`../../assets/sfx/${name}.wav`)));
    const p = a[a.i = ((a.i || 0) + 1) % 3];
    p.volume = Math.min(1, S.settings.volume * gain);
    p.currentTime = 0;
    p.play().catch(() => {});
  };
})();

// ---------------------------------------------------------------- little worlds
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const moves = (big) => !calm && (S.settings.worlds === 'all' || (S.settings.worlds === 'picked' && big));
function toy(id, big) {
  if (!moves(big)) return el('img', { class: 'toy', src: `${ART}${id}.webp`, alt: '', draggable: false });
  const v = el('video', { class: 'toy', src: `${ART}${id}${big ? '' : '-s'}.webm`, poster: big ? '' : `${ART}${id}.webp`, loop: true, muted: true, playsInline: true, preload: big ? 'auto' : 'metadata', disablePictureInPicture: true });
  if (big) v.play().catch(() => {}); else onScreen.observe(v);
  return v;
}
// Only worlds you can actually see are allowed to move.
const onScreen = new IntersectionObserver((list) => {
  for (const { target: v, isIntersecting } of list) { v.seen = isIntersecting; isIntersecting && !document.hidden ? v.play().catch(() => {}) : v.pause(); }
}, { rootMargin: '40px' });
document.addEventListener('visibilitychange', () => {
  for (const v of document.querySelectorAll('video')) (document.hidden || v.seen === false ? v.pause() : v.play().catch(() => {}));
});

// ---------------------------------------------------------------- lists
const game = (id = pick) => S.games.find((g) => g.id === id);
const FILTERS = [
  ['all', 'All', () => true],
  ['owen', 'Owen', (g) => g.by !== 'jack'],
  ['jack', 'Jack', (g) => g.by !== 'owen'],
  ['ready', 'Ready to play', (g) => (S.os ? !g.online : g.ready)],
  ['roblox', 'Roblox', (g) => g.kind === 'roblox'],
];
const filters = () => FILTERS.filter(([id, , test]) => id === 'all' || S.games.some(test));
function shown() {
  const test = FILTERS.find((f) => f[0] === filter)[2];
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return S.games.filter((g) => {
    if (g.hidden && !words.length) return false;
    const text = `${g.title} ${g.genre} ${g.tagline} ${g.about} ${WHO[g.by]} ${g.kind}`.toLowerCase();
    return test(g) && words.every((w) => text.includes(w));
  });
}

const minutes = (s) => (s < 60 ? 'under a minute' : s < 3600 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1).replace('.0', '')} h`);
function ago(ms) {
  const days = Math.floor((new Date().setHours(0, 0, 0, 0) - new Date(ms).setHours(0, 0, 0, 0)) / 864e5);
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days < 30 ? `${days} days ago` : new Date(ms).toLocaleDateString();
}
function statusText(g) {
  if (g.running) { const s = Math.floor((Date.now() - g.running) / 1000); return `Playing now, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; }
  if (g.installing) { const p = progress[g.id]; return p?.step === 'unpack' ? 'Unpacking…' : p?.total ? `Downloading ${Math.round((p.got / p.total) * 100)}%` : 'Downloading…'; }
  if (!g.ready) {
    if (S.scanning) return 'Looking for it on this computer…';
    return g.canInstall ? (g.needs ? `Not on this computer yet. It also needs ${g.needs}` : 'Not on this computer yet') : 'Not on this computer. If you have it, use the ⋯ button to show the hub where it is';
  }
  const bits = [S.os ? (g.online ? 'Plays over the internet' : 'Works without internet') : g.inBrowser ? 'Opens in your browser. You need a Roblox account' : g.kind === 'roblox' ? 'Plays in Roblox' : 'Already on this computer'];
  if (g.stats?.seconds > 0) bits.push(`played for ${minutes(g.stats.seconds)}`);
  if (g.stats?.last) bits.push(`last opened ${ago(g.stats.last)}`);
  return bits.join(', ');
}
function action(g) {
  if (g.running) return { label: 'Playing', disabled: true, icon: 'play' };
  if (g.installing) return { label: 'Cancel', icon: 'close', run: () => hub.cancelInstall(g.id) };
  if (g.ready) return { label: g.inBrowser ? 'Play in browser' : 'Launch', icon: 'play', run: () => launch(g.id) };
  if (S.scanning) return { label: 'Looking…', disabled: true, icon: 'find' };
  if (g.canInstall) { const mb = sizes[g.id]?.size; return { label: mb ? `Install, ${Math.round(mb / 1048576)} MB` : 'Install', icon: 'get', run: () => install(g.id) }; }
  return { label: 'Find it', icon: 'find', run: () => locate(g.id) };
}

// ---------------------------------------------------------------- drawing the main screen
function fitTitle() {
  const h = $('title');
  const home = $('home').clientHeight, tall = Math.max(90, home * 0.36);
  const tooBig = () => h.scrollWidth > h.clientWidth + 1 || h.offsetHeight > tall || h.parentElement.offsetHeight > home;
  let size = Math.min(118, innerWidth * 0.073);
  h.style.fontSize = size + 'px';
  while (size > 30 && tooBig()) h.style.fontSize = (size *= 0.95) + 'px';
}
function paintButton() {
  const g = game(), a = action(g), b = $('launch');
  $('launch-label').textContent = a.label;
  b.querySelector('use').setAttribute('href', '#i-' + a.icon);
  b.disabled = !!a.disabled;
  const p = progress[g.id];
  $('launch-fill').style.transform = `scaleX(${g.installing && p?.total ? p.got / p.total : 0})`;
  $('status').textContent = statusText(g);
}
let arriving = null;
function paintGame(first) {
  const g = game();
  const ink = inkOn(g.color);
  const r = document.documentElement.style;
  r.setProperty('--bg', g.color);
  r.setProperty('--ink', ink);
  r.setProperty('--accent', g.accent);
  r.setProperty('--accent-ink', inkOn(g.accent));
  hub.ink(ink);
  $('title').textContent = g.title;
  $('tagline').textContent = g.tagline;
  $('about').textContent = g.about;
  $('maker').textContent = `${g.genre}, made by ${WHO[g.by]}`;
  const copy = document.querySelector('.copy');
  copy.classList.add('still');
  void copy.offsetWidth;
  copy.classList.remove('still');
  fitTitle();
  paintButton();
  const box = $('tilt');
  for (const old of box.querySelectorAll('.toy:not(.out)')) { old.classList.replace('in', 'out') || old.classList.add('out'); setTimeout(() => old.remove(), 300); }
  clearTimeout(arriving); // still on its way when you moved on again: it would turn up late and stay behind this one
  arriving = setTimeout(() => { const t = toy(g.id, true); t.classList.add('in'); box.append(t); }, first ? 0 : 130);
  if (!g.ready && g.canInstall && !sizes[g.id]) hub.installInfo(g.id).then((i) => { if (i?.size) { sizes[g.id] = i; if (pick === g.id) paintButton(); } });
}

function choose(id, from, { quiet } = {}) {
  if (id === pick) return;
  const first = pick === null;
  pick = id;
  const g = game();
  Effects.flood({ color: g.color, accent: g.accent, ink: inkOn(g.color), fx: g.fx, from });
  paintGame(first);
  paintPicked();
  if (!first) { hub.remember(id); if (!quiet) Sound('move'); }
}
const spot = (n) => { const b = n.getBoundingClientRect(); return [(b.left + b.width / 2) / innerWidth, (b.top + b.height / 2) / innerHeight]; };

function paintPicked() {
  for (const t of $('row').children) if (t.dataset) t.setAttribute('aria-pressed', String(t.dataset.id === pick));
  for (const c of $('cards').children) c.classList.toggle('pick', c.dataset.id === pick && padLive);
  const on = $('row').querySelector('[aria-pressed=true]');
  if (on) { const row = $('row'); row.scrollTo({ left: on.offsetLeft - row.clientWidth / 2 + on.offsetWidth / 2, behavior: calm ? 'auto' : 'smooth' }); }
}
function badge(g) {
  if (g.running) return el('span', { class: 'badge on', title: 'Playing now' });
  if (!g.ready && !S.scanning) return el('span', { class: 'badge', title: 'Not on this computer yet' }, icon(g.canInstall ? 'get' : 'find'));
  return null;
}
let listKey = '';
function paintLists() {
  const list = shown();
  const key = JSON.stringify([list.map((g) => [g.id, g.ready, !!g.running, g.installing, g.by]), S.settings.worlds, S.scanning, view]);
  if (key === listKey) return;
  listKey = key;
  for (const v of document.querySelectorAll('#row video, #cards video')) onScreen.unobserve(v);
  $('row').replaceChildren(...(view === 'home' ? list.map((g) => el('button', { class: 'tile', 'data-id': g.id, vars: { '--c': g.color }, title: g.title, on: { click: (e) => choose(g.id, spot(e.currentTarget)), dblclick: () => act() } },
    el('span', { class: 'face' }, toy(g.id, false), badge(g)), el('span', { class: 'name' }, g.title))) : []));
  $('cards').replaceChildren(...(view === 'all' ? list.map((g) => {
    const a = action(g);
    return el('article', { class: 'card', 'data-id': g.id, vars: { '--c': g.color, '--k': inkOn(g.color) }, on: { click: (e) => { choose(g.id, spot(e.currentTarget)); setView('home'); } } },
      el('div', { class: 'pic' }, toy(g.id, false)), el('h3', {}, g.title), el('p', {}, g.tagline),
      el('div', { class: 'foot' }, el('span', {}, 'By ' + WHO[g.by]),
        el('button', { class: 'go', disabled: !!a.disabled, on: { click: (e) => { e.stopPropagation(); choose(g.id, spot(e.currentTarget), { quiet: true }); if (!g.ready) setView('home'); a.run?.(); } } }, icon(a.icon), a.label.split(',')[0])));
  }) : []));
  if (!list.length) (view === 'home' ? $('row') : $('cards')).append(el('p', { class: 'none' }, query ? `No games match "${query}".` : 'Nothing here yet.'));
  paintPicked();
}
function paintChips() {
  $('chips').replaceChildren(...filters().map(([id, name]) => el('button', { 'aria-pressed': String(filter === id), on: { click: () => setFilter(id) } }, S.os && id === 'ready' ? 'Works offline' : name)));
}
function setFilter(id) {
  filter = id;
  Sound('click', 0.7);
  paintChips();
  paintLists();
  const list = shown();
  if (list.length && !list.some((g) => g.id === pick)) choose(list[0].id, [0.2, 0.9], { quiet: true });
}
function setView(v) {
  if (view === v) return;
  view = v;
  document.body.classList.toggle('all', v === 'all');
  $('all').hidden = v !== 'all';
  $('nav-home').setAttribute('aria-pressed', String(v === 'home'));
  $('nav-all').setAttribute('aria-pressed', String(v === 'all'));
  paintLists();
  if (v === 'home') fitTitle();
}

// ---------------------------------------------------------------- doing things
const act = () => { const a = action(game()); if (!a.disabled) a.run?.(); };

async function launch(id) {
  if (busy) return;
  busy = true;
  const g = game(id), home = view === 'home', plain = calm || !S.settings.effects;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  Sound('launch');
  const b = $('launch').getBoundingClientRect();
  Effects.flood({ color: g.accent, ring: g.color, accent: g.color, ink: inkOn(g.accent), fx: g.fx, from: home ? [(b.left + b.width / 2) / innerWidth, (b.top + b.height / 2) / innerHeight] : [0.5, 0.5] });

  // The menu flies apart, and its little world moves to the middle. The loading scene takes over from there.
  const old = home ? $('tilt').querySelector('.toy:not(.out)') : $('cards').querySelector(`[data-id="${id}"] .toy`);
  const was = old?.getBoundingClientRect();
  const mine = home && old?.src.includes(`/${id}.`) ? old : toy(id, true);
  const stage = $('start-world');
  mine.classList.remove('in');
  stage.replaceChildren(mine);
  if (mine.play) mine.play().catch(() => {});
  $('start-text').textContent = `${g.inBrowser ? 'Opening' : 'Loading'} ${g.title}`;
  $('starting').hidden = false;
  document.body.classList.toggle('plain', plain);
  document.body.classList.add('starting');
  const box = (n) => { const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; };
  const world = box(stage), text = box($('start-text'));
  if (was && !plain) stage.animate({ transform: [`translate(${was.x + was.width / 2 - world.x - world.w / 2}px, ${was.y + was.height / 2 - world.y - world.h / 2}px) scale(${was.width / world.w})`, 'none'] }, { duration: 680, easing: 'cubic-bezier(.3, 1.35, .5, 1)' });
  const r = await hub.launch(id, { world, text, time: mine.currentTime || 0, at: Date.now(), calm: plain, ink: inkOn(g.color), accentInk: inkOn(g.accent) });

  if (r.away) { // the menu puts itself back together when you come back from the game
    for (let i = 0; i < 15 && !document.hidden; i++) await wait(100);
    while (document.hidden) await new Promise((ok) => document.addEventListener('visibilitychange', ok, { once: true }));
  }
  covered(false);
  document.body.classList.remove('starting');
  $('starting').hidden = true;
  if (mine === old && pick === id && !$('tilt').querySelector('.toy:not(.out)')) { $('tilt').append(mine); mine.classList.add('in'); if (mine.play) mine.play().catch(() => {}); } else stage.replaceChildren();
  const now = game();
  Effects.flood({ color: now.color, accent: now.accent, ink: inkOn(now.color), fx: now.fx, from: [0.5, 0.5] });
  busy = false;
  if (!r.ok) {
    const fixes = {
      locate: ['Show me where', () => locate(id)],
      folder: ['Open folder', () => hub.openFolder(id)],
      python: ['Pick Python', () => hub.python()],
      addons: ['Add them now', async () => {
        say(`Getting ${g.title} ready. This can take a minute…`, null, true);
        const ok = await hub.addons(id);
        ok ? launch(id) : oops('The add-ons couldn\'t be installed. Check the internet connection and try again.');
      }],
    };
    if (r.message) oops(r.message, fixes[r.fix]);
  }
}
async function install(id) {
  Sound('on');
  const r = await hub.install(id);
  delete progress[id];
  if (r.ok) { Sound('done'); say(`${game(id).title} is ready to play.`, ['Launch', () => { choose(id); launch(id); }]); } else if (r.message) oops(r.message);
}
async function locate(id) {
  const r = await hub.locate(id);
  if (r.ok) { Sound('done'); say(`Found ${game(id).title}.`); if (sheet === 'options') openOptions(); } else if (r.message) oops(r.message, ['Try again', () => locate(id)]);
}

let toastTimer;
function say(text, button, stay) {
  clearTimeout(toastTimer);
  $('toast').hidden = true;
  $('toast-text').textContent = text;
  const b = $('toast-act');
  b.hidden = !button;
  if (button) { b.textContent = button[0]; b.onclick = () => { $('toast').hidden = true; button[1](); }; }
  void $('toast').offsetWidth;
  $('toast').hidden = false;
  if (!stay) toastTimer = setTimeout(() => { $('toast').hidden = true; }, button ? 14000 : 6000);
}
const oops = (text, button) => { Sound('error'); say(text, button, true); };

// ---------------------------------------------------------------- side sheet
let backTo = null;
function openSheet(kind, title, body, wide) {
  if (!sheet) backTo = document.activeElement;
  const keep = sheet === kind ? $('sheet-body').scrollTop : 0;
  const was = sheet;
  sheet = kind;
  $('sheet-title').textContent = title;
  $('sheet').classList.toggle('wide', !!wide);
  $('sheet-body').replaceChildren(...body);
  $('veil').hidden = false;
  $('sheet').hidden = false;
  $('sheet-body').scrollTop = keep;
  if (was !== kind) { Sound('click'); $('sheet-close').focus({ focusVisible: false }); }
}
function closeSheet() {
  if (!sheet) return;
  sheet = null;
  $('veil').hidden = true;
  $('sheet').hidden = true;
  Sound('back');
  backTo?.focus?.({ focusVisible: false });
}
const line = (title, note, control) => el('div', { class: 'line' }, el('div', {}, el('b', {}, title), note ? el('small', {}, note) : null), control);
const seg = (label, now, options, change) => el('div', { class: 'seg', role: 'group', 'aria-label': label }, ...options.map(([v, name]) =>
  el('button', { 'aria-pressed': String(v === now), on: { click: () => { Sound('click', 0.7); change(v); } } }, name)));
const flip = (label, now, change) => el('button', { class: 'switch', role: 'switch', 'aria-checked': String(!!now), 'aria-label': label, on: { click: () => { Sound(now ? 'back' : 'on'); change(!now); } } });
const small = (name, run) => el('button', { class: 'small', on: { click: run } }, name);

function openHelp() {
  const g = game();
  const shots = g.shots.length ? [el('h3', {}, 'In the game'), el('div', { class: 'shots' }, ...g.shots.map((s) => el('img', { src: '../../assets/shots/' + s, alt: `${g.title} screenshot`, loading: 'lazy' })))] : [];
  openSheet('help', g.title, [el('p', {}, g.about), el('h3', {}, 'Controls'),
    el('table', { class: 'keys' }, el('tbody', {}, ...g.controls.map(([a, b]) => el('tr', {}, el('td', {}, a), el('td', {}, b))))), ...shots]);
}
const HOW = { chosen: 'You picked this', installed: 'Found in Windows\' installed apps', shortcut: 'Found through a shortcut', found: 'Found on your drives', remembered: 'Same place as last time', inside: 'Comes with the hub' };
function openOptions() {
  const g = game();
  const rows = [line('Made by', 'Shows under the game and in the Owen and Jack filters', seg('Made by', g.by, [['owen', 'Owen'], ['jack', 'Jack'], ['both', 'Both']], (v) => hub.maker(g.id, v)))];
  if (S.os) {
    rows.push(g.online ? line('Plays over the internet', 'To come back to the hub, hold Ctrl and press W') : line('Inside this app', 'It works without internet. To come back to the hub, press F10'));
  } else if (g.how === 'inside') {
    rows.push(line('Comes with the hub', 'It\'s always here, and it updates when the hub does', small('Open folder', () => hub.openFolder(g.id))));
  } else if (g.kind !== 'roblox') {
    rows.push(line(g.ready ? 'Where it is' : 'Not found yet', g.ready ? `${g.path}` : 'If it\'s on this computer, show the hub where', el('div', { class: 'seg' }, small('Change', () => locate(g.id)))));
    if (g.ready) rows.push(line('Game folder', HOW[g.how], small('Open folder', () => hub.openFolder(g.id))));
  } else {
    rows.push(g.inBrowser ? line('Opens in your browser', 'Install the Roblox app and the hub will use that instead', small('Get the app', () => hub.getRoblox())) : line('Opens in the Roblox app', 'If the app is ever removed, the hub uses your browser', null));
  }
  rows.push(line('Hide from the hub', 'You can still find it by searching', flip('Hide from the hub', g.hidden, (v) => hub.hide(g.id, v))));
  openSheet('options', `${g.title} options`, rows);
}
function updateText() {
  const u = S.update;
  return {
    checking: 'Checking for a new version…', latest: 'This is the newest version', downloading: `Getting version ${u.version}, ${u.percent || 0}%`,
    ready: `Version ${u.version} is ready to go in`, failed: 'Couldn\'t check. Is the internet connected?',
  }[u.step] || 'Checks by itself every few hours';
}
function onUpdate(u) {
  S.update = u;
  if (sheet === 'settings') openSettings();
  if (u.step === 'ready') { Sound('done'); say(`Version ${u.version} of the hub is ready.`, ['Restart now', () => hub.restartUpdate()]); }
}
function openSettings() {
  const s = S.settings;
  const set = (k) => (v) => hub.set(k, v);
  const vol = el('input', { type: 'range', min: 0, max: 100, value: Math.round(s.volume * 100), 'aria-label': 'Volume', on: { change: (e) => { hub.set('volume', e.target.value / 100).then(() => Sound('click')); } } });
  const ready = S.games.filter((g) => g.ready).length;
  const hidden = S.games.filter((g) => g.hidden);
  openSheet('settings', 'Settings', [
    el('h3', {}, 'Look'),
    line('Moving worlds', 'Turn some off if the computer feels slow', seg('Moving worlds', s.worlds, [['all', 'All'], ['picked', 'Just the big one'], ['off', 'Off']], set('worlds'))),
    line('Colour splashes and floating bits', null, flip('Colour splashes and floating bits', s.effects, set('effects'))),
    line('Hub in full screen', 'F11 does this too', flip('Hub in full screen', s.fullscreen, set('fullscreen'))),
    el('h3', {}, 'Sound'),
    line('Sound effects', null, flip('Sound effects', s.sound, set('sound'))),
    line('Volume', null, vol),
    ...(S.os ? [] : [el('h3', {}, 'When a game starts'),
    line('The hub should', null, seg('When a game starts', s.onLaunch, [['minimise', 'Get out of the way'], ['stay', 'Stay open'], ['close', 'Close']], set('onLaunch'))),
    line('Make every game full screen', 'Once it has loaded. Alt+F4 closes a game. In Roblox games, press F11 instead', flip('Make every game full screen', s.fullGames, set('fullGames'))),
    line('Open the hub when Windows starts', null, flip('Open the hub when Windows starts', s.startWithWindows, set('startWithWindows'))),
    el('h3', {}, 'Finding games'),
    line(S.scanning ? 'Looking…' : `${ready} of ${S.games.length} games ready to play`, 'The hub checks installed apps, shortcuts and your drives', small('Look again', async () => { const r = await hub.rescan(); say(`Found ${r.found} games on this computer.`); })),
    ...s.folders.map((f) => line('Also looks in', f, small('Remove', () => hub.removeFolder(f)))),
    line('Look somewhere else too', 'Add a folder where you keep games', small('Add folder', () => hub.addFolder())),
    line('New games go in', s.gamesDir, small('Change', () => hub.gamesDir())),
    line('Python', s.python || 'Picked automatically. Traffic uses it to run', small('Change', () => hub.python()))]),
    ...(hidden.length ? [el('h3', {}, 'Hidden games'), ...hidden.map((g) => line(g.title, null, small('Show again', () => hub.hide(g.id, false))))] : []),
    el('h3', {}, 'About'),
    line('Play times', 'How long and how often you\'ve played', small('Reset', (e) => {
      const b = e.currentTarget;
      if (b.dataset.sure) { hub.resetStats(); say('Play times are back to zero.'); } else { b.dataset.sure = 1; b.textContent = 'Really reset?'; }
    })),
    ...(S.update ? [
      line('Keep the hub up to date', 'New versions go in when you close the hub', flip('Keep the hub up to date', s.updates, set('updates'))),
      line(`Version ${S.version}`, updateText(), S.update.step === 'ready' ? small('Restart now', () => hub.restartUpdate()) : small('Check now', () => hub.checkUpdate())),
    ] : []),
    S.os && line('More games', `${S.more} more games by Owen and Jack need Windows or Roblox. They're in the hub for Windows`),
    line('Owen\'s Game Hub', `${S.update ? '' : `Version ${S.version}. `}Little worlds made in Blender, sounds made in Python.`, el('span')),
  ], true);
}

// ---------------------------------------------------------------- keyboard, mouse, controller
function step(n, jump) {
  const list = shown();
  if (!list.length) return;
  const i = list.findIndex((g) => g.id === pick);
  const next = list[Math.max(0, Math.min(list.length - 1, i + n))];
  if (next.id === pick) return;
  choose(next.id, jump || [n > 0 ? 1 : 0, 0.8]);
  if (view === 'all') $('cards').querySelector(`[data-id="${next.id}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
const columns = () => getComputedStyle($('cards')).gridTemplateColumns.split(' ').length;
addEventListener('keydown', (e) => {
  if (e.key === 'F11') { e.preventDefault(); hub.set('fullscreen', !S.settings.fullscreen); return; }
  if (e.key === 'Escape') { if (sheet) closeSheet(); else if (document.activeElement === $('search')) { $('search').value = query = ''; $('search').blur(); paintLists(); } else if (view === 'all') setView('home'); return; }
  if (sheet) { if (e.key === 'Tab') trap(e); return; }
  if (busy) { e.preventDefault(); return; }
  if (document.activeElement === $('search')) { if (e.key === 'Enter' && shown().length) { choose(shown()[0].id, [0.8, 0.8]); $('search').blur(); } return; }
  if (e.key === '/' || (e.key.toLowerCase() === 'f' && e.ctrlKey)) { e.preventDefault(); $('search').focus(); return; }
  const n = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: view === 'all' ? columns() : 0, ArrowUp: view === 'all' ? -columns() : 0 }[e.key];
  if (n) { e.preventDefault(); padLive = view === 'all'; step(n); } else if (e.key === 'Enter' && (document.activeElement === document.body || document.activeElement.classList.contains('tile'))) { e.preventDefault(); act(); }
});
function trap(e) {
  const f = [...$('sheet').querySelectorAll('button:not([disabled]), input')];
  const [a, z] = [f[0], f[f.length - 1]];
  if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); } else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
}
$('row').addEventListener('wheel', (e) => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) $('row').scrollLeft += e.deltaY; }, { passive: true });
addEventListener('pointermove', (e) => {
  const r = document.documentElement.style;
  r.setProperty('--ry', ((e.clientX / innerWidth - 0.5) * 11).toFixed(2) + 'deg');
  r.setProperty('--rx', ((0.5 - e.clientY / innerHeight) * 8).toFixed(2) + 'deg');
});

let padLive = false, held = {}, padWas = {};
function pads(now) {
  requestAnimationFrame(pads);
  // Games use the controller too, so the hub only listens while it's the window in front.
  const p = document.hasFocus() && !document.hidden ? [...navigator.getGamepads()].find((x) => x?.connected && x.mapping === 'standard') : null;
  if (!p) { padWas = null; return; }
  const b = (i) => p.buttons[i]?.pressed;
  const down = { left: b(14) || p.axes[0] < -0.6, right: b(15) || p.axes[0] > 0.6, up: b(12) || p.axes[1] < -0.6, down: b(13) || p.axes[1] > 0.6, a: b(0), b: b(1), x: b(2), y: b(3), lb: b(4), rb: b(5), start: b(9) };
  // Ignore whatever was already held when the hub came to the front.
  if (!padWas) { padWas = down; held = {}; return; }
  const hit = (k, repeat) => {
    if (!down[k]) { held[k] = 0; return false; }
    if (!padWas[k]) { held[k] = now + 380; return true; }
    if (repeat && held[k] && now > held[k]) { held[k] = now + 110; return true; }
    return false;
  };
  const keys = Object.fromEntries(Object.keys(down).map((k) => [k, hit(k, ['left', 'right', 'up', 'down'].includes(k))]));
  padWas = down;
  if (!Object.values(keys).some(Boolean)) return;
  if (!padLive) { padLive = true; paintPicked(); }
  $('pad').hidden = false;
  if (busy) return;
  if (sheet) {
    if (keys.b || keys.start) return closeSheet();
    const f = [...$('sheet').querySelectorAll('button:not([disabled]), input')];
    const i = f.indexOf(document.activeElement);
    const cur = document.activeElement;
    if (cur.type === 'range' && (keys.left || keys.right)) { cur.value = +cur.value + (keys.right ? 5 : -5); cur.dispatchEvent(new Event('change')); return; }
    if (keys.down || keys.right) f[Math.min(f.length - 1, i + 1)].focus();
    else if (keys.up || keys.left) f[Math.max(0, i - 1)].focus();
    else if (keys.a) cur.click();
    document.activeElement.scrollIntoView({ block: 'nearest' });
    return;
  }
  if (keys.left) step(-1); else if (keys.right) step(1);
  else if (view === 'all' && keys.up) step(-columns()); else if (view === 'all' && keys.down) step(columns());
  else if (keys.a) act(); else if (keys.b && view === 'all') setView('home');
  else if (keys.x) setView(view === 'all' ? 'home' : 'all'); else if (keys.y) openHelp(); else if (keys.start) openSettings();
  else if (keys.lb || keys.rb) { const f = filters(), i = f.findIndex((x) => x[0] === filter); setFilter(f[(i + (keys.rb ? 1 : f.length - 1)) % f.length][0]); }
}
requestAnimationFrame(pads);

// ---------------------------------------------------------------- wiring
$('launch').addEventListener('click', act);
$('open-help').addEventListener('click', openHelp);
$('open-options').addEventListener('click', openOptions);
$('open-settings').addEventListener('click', openSettings);
$('sheet-close').addEventListener('click', closeSheet);
$('veil').addEventListener('click', closeSheet);
$('toast-close').addEventListener('click', () => { $('toast').hidden = true; });
$('nav-home').addEventListener('click', () => { Sound('click'); setView('home'); });
$('nav-all').addEventListener('click', () => { Sound('click'); setView('all'); });
$('search').addEventListener('input', (e) => { query = e.target.value.trim(); paintLists(); });
addEventListener('resize', () => { if (view === 'home' && S) fitTitle(); });
setInterval(() => { if (S && game()?.running && !document.hidden) paintButton(); }, 1000);

function update(next) {
  const before = S && game();
  S = next;
  Effects.enable(S.settings.effects);
  if (before) {
    const g = game();
    if (before.by !== g.by) $('maker').textContent = `${g.genre}, made by ${WHO[g.by]}`;
    paintButton();
  }
  paintLists();
  if (sheet === 'settings') refresh(openSettings);
  if (sheet === 'options') refresh(openOptions);
}
// Redraw an open sheet without losing the place you were at.
function refresh(open) {
  const all = () => [...$('sheet').querySelectorAll('button, input')];
  const i = all().indexOf(document.activeElement);
  open();
  if (i >= 0) all()[i]?.focus({ focusVisible: false });
}
hub.on('state', (s) => { if (S) update(s); });
const covered = (on) => { Effects.rest(on); for (const v of $('starting').querySelectorAll('video')) on ? v.pause() : v.play().catch(() => {}); };
hub.on('covered', covered);
hub.on('taskbar', (tall) => document.documentElement.style.setProperty('--under', `${tall}px`));
hub.on('update', (u) => { if (S) onUpdate(u); });
hub.on('progress', (p) => { progress[p.id] = p; if (p.id === pick) paintButton(); });
hub.on('ended', ({ id, crashed, tail }) => { if (crashed) oops(`${game(id).title} closed right after it started.${tail ? ` It said: ${tail}` : ''}`, ['Open folder', () => hub.openFolder(id)]); });

(async () => {
  const s = await hub.state();
  S = s;
  Effects.enable(s.settings.effects);
  paintChips();
  await document.fonts.load('900 80px Archivo');
  const start = s.games.find((g) => g.id === s.last && !g.hidden) || s.games.find((g) => !g.hidden) || s.games[0];
  choose(start.id, [0.7, 0.45]);
  paintLists();
  new ResizeObserver(() => { if (view === 'home') fitTitle(); }).observe($('home')); // the row of games can change height while its pictures load
  Sound('welcome');
})();
