'use strict';
// The hub as an app for Little Games OS, or any browser. app.js asks `hub` for everything Windows
// does in the real hub, so this answers instead. GAMES comes from games.js, which tools/make_lga.js writes.
// Little Games OS asks every app for less movement, to suit its own pixel look. The hub's little worlds are meant to move, and Settings can stop them.
const askSystem = window.matchMedia.bind(window);
window.matchMedia = (q) => (q.includes('reduced-motion') ? { matches: false, addEventListener() {} } : askSystem(q));

const hub = (() => {
  const KEY = 'owens-game-hub', on = {}, tell = (name, data) => on[name]?.(data);
  const nap = (ms) => new Promise((r) => setTimeout(r, ms));
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { /* the first time, or saving isn't allowed */ }
  const data = { last: GAMES.list[0].id, stats: {}, ...saved, settings: { worlds: 'all', effects: true, sound: true, volume: 0.6, makers: {}, hidden: [], ...saved.settings, fullscreen: false } };
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(data)); } catch { /* carry on without */ } };
  let playing = null; // { id, since }

  const view = (g) => ({
    ...g, by: data.settings.makers[g.id] || g.by, shots: Array.from({ length: g.shots }, (_, i) => `${g.id}-${i + 1}.jpg`),
    ready: true, how: g.online ? null : 'inside', inBrowser: false, canInstall: false, installing: false,
    stats: data.stats[g.id] || null, running: playing?.id === g.id ? playing.since : null, hidden: data.settings.hidden.includes(g.id),
  });
  const state = () => ({ os: true, version: GAMES.version, more: GAMES.more, update: null, scanning: false, last: data.last, settings: { ...data.settings, folders: [] }, games: GAMES.list.map(view) });
  const changed = () => { save(); tell('state', state()); };
  const played = (id, seconds) => { const s = data.stats[id] ||= { plays: 0, seconds: 0 }; s.plays++; s.seconds += seconds; s.last = Date.now(); };
  const hint = (text) => { const p = document.createElement('p'); p.className = 'hint'; p.textContent = text; document.getElementById('starting').append(p); return () => p.remove(); };

  // Every web game says when it's done loading: ours by taking a mark off its page, the Unity ones by removing their loading screen.
  const loaded = (page) => { const d = page.document; return d.readyState === 'complete' && !!d.body && d.body.dataset.hub !== 'wait' && (d.body.classList.contains('ready') || !d.getElementById('load')); };

  /** A game that's inside the app. It opens over the menu, and going back takes it away again. */
  async function open(g) {
    const frame = Object.assign(document.createElement('iframe'), { id: 'game', title: g.title, allow: 'autoplay; fullscreen; gamepad', src: g.page });
    const back = Object.assign(document.createElement('button'), { id: 'back', textContent: 'Back to the hub (F10)' });
    let leave, timer;
    const over = new Promise((r) => { leave = r; });
    const peek = (ms) => { back.classList.add('show'); clearTimeout(timer); timer = setTimeout(() => back.classList.remove('show'), ms); };
    const key = (e) => { if (e.key === 'F10') { e.preventDefault(); e.stopPropagation(); leave(); } };
    const near = (e) => { if (e.clientY < 10) peek(2500); };
    const unhint = hint('To come back: move the mouse to the top, or press F10');
    frame.addEventListener('load', () => {
      const page = frame.contentWindow;
      page.addEventListener('keydown', key, true);
      page.addEventListener('pointermove', near, true);
      page.close = leave; // a game's own Quit
    });
    addEventListener('keydown', key, true);
    back.addEventListener('click', leave);
    document.body.append(frame, back);

    const began = Date.now();
    let left = false;
    over.then(() => { left = true; });
    while (!left && Date.now() - began < 90000) { await nap(150); if (Date.now() - began > 1600 && loaded(frame.contentWindow)) break; }
    unhint();
    if (!left) {
      playing = { id: g.id, since: Date.now() };
      changed();
      const grow = [{ clipPath: 'circle(0% at 50% 46%)' }, { clipPath: 'circle(80% at 50% 46%)' }];
      frame.classList.add('open');
      await frame.animate(grow, { duration: 700, easing: 'cubic-bezier(.5, 0, .3, 1)' }).finished;
      tell('covered', true); // nothing behind the game needs to move
      for (const v of document.querySelectorAll('video')) v.pause();
      frame.focus();
      frame.contentWindow.focus();
      peek(4000);
      await over;
      played(g.id, (Date.now() - playing.since) / 1000);
      playing = null;
      for (const v of document.querySelectorAll('video')) if (v.seen !== false) v.play().catch(() => {});
      await frame.animate(grow.reverse(), { duration: 380, easing: 'cubic-bezier(.6, 0, .8, .4)' }).finished;
    }
    clearTimeout(timer);
    removeEventListener('keydown', key, true);
    frame.remove();
    back.remove();
    window.focus();
    changed();
    return { ok: true };
  }

  /** A game on a website. It opens in a tab of its own, because Ctrl+W is a key no website can take over. */
  async function visit(g) {
    const none = { ok: false, message: `${g.title} needs the internet, and there's none right now.` };
    if (!navigator.onLine) return none;
    const unhint = hint('To come back: hold Ctrl and press W');
    const there = fetch(g.online, { mode: 'no-cors', signal: AbortSignal.timeout(6000) }).then(() => true, (e) => e.name === 'TimeoutError'); // slow to wake up is fine
    const [ok] = await Promise.all([there, nap(2600)]);
    unhint();
    if (!ok) return none;
    played(g.id, 0);
    save();
    if (!window.open(g.online, '_blank')) location.href = g.online; // no new tab allowed: go there in this one
    await new Promise((r) => { // until the hub is the one you see again
      const back = () => { if (!document.hidden) { document.removeEventListener('visibilitychange', back); r(); } };
      document.addEventListener('visibilitychange', back);
      addEventListener('pageshow', r, { once: true });
    });
    changed();
    return { ok: true };
  }

  document.addEventListener('fullscreenchange', () => { data.settings.fullscreen = !!document.fullscreenElement; tell('state', state()); });
  const nothing = async () => ({ ok: false });
  return {
    on: (name, fn) => { on[name] = fn; },
    state: async () => state(),
    launch: (id) => { const g = GAMES.list.find((x) => x.id === id); return g.online ? visit(g) : open(g); },
    remember: (id) => { data.last = id; save(); },
    maker: (id, who) => { data.settings.makers[id] = who; changed(); },
    hide: (id, yes) => { data.settings.hidden = data.settings.hidden.filter((x) => x !== id).concat(yes ? id : []); changed(); },
    set: async (k, v) => {
      if (k === 'fullscreen') return void (v ? document.documentElement.requestFullscreen() : document.exitFullscreen()).catch(() => {});
      data.settings[k] = v;
      changed();
    },
    resetStats: () => { data.stats = {}; changed(); },
    ink: () => {}, installInfo: async () => null,
    // only Windows has these
    addons: nothing, addFolder: nothing, cancelInstall: nothing, checkUpdate: nothing, gamesDir: nothing, getRoblox: nothing, install: nothing,
    locate: nothing, openFolder: nothing, python: nothing, removeFolder: nothing, rescan: nothing, restartUpdate: nothing,
  };
})();
