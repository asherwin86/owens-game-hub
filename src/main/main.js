'use strict';
const { app, BrowserWindow, ipcMain, shell, dialog, Menu } = require('electron');
const path = require('path');
const fs = require('fs');
const games = require('./catalog');
const { Store } = require('./store');
const { detectAll, robloxReady, fits } = require('./detect');
const { launch, clash, installAddons } = require('./launcher');
const installer = require('./installer');
const { makeUpdater } = require('./updater');

if (process.env.HUB_DATA) app.setPath('userData', path.resolve(process.env.HUB_DATA)); // used by the tests
if (!app.requestSingleInstanceLock()) app.quit();
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

const ICON = path.join(__dirname, '../../build/icon.ico');
const SHOTS = fs.readdirSync(path.join(__dirname, '../../assets/shots')).sort();
const byId = new Map(games.map((g) => [g.id, g]));
const running = new Map();     // id -> { since }
const installs = new Map();    // id -> AbortController
let store, win, places = {}, roblox = false, scanning = null, updater = null;

const send = (ch, data) => { if (win && !win.isDestroyed()) win.webContents.send(ch, data); };

function view(g) {
  const s = store.data;
  const at = places[g.id];
  return {
    id: g.id, title: g.title, kind: g.kind, genre: g.genre, color: g.color, accent: g.accent, fx: g.fx,
    tagline: g.tagline, about: g.about, controls: g.controls,
    by: s.settings.makers[g.id] || g.by,
    ready: g.kind === 'roblox' ? roblox : !!at,
    path: at?.path || null, how: at?.how || null,
    shots: SHOTS.filter((f) => f.startsWith(g.id + '-')),
    canInstall: !!g.get, needs: g.needs || null, place: g.place || null,
    stats: s.stats[g.id] || null,
    running: running.get(g.id)?.since || null,
    installing: installs.has(g.id),
    hidden: s.settings.hidden.includes(g.id),
  };
}
const snapshot = () => ({ games: games.map(view), settings: store.data.settings, last: store.data.last, version: app.getVersion(), update: updater?.state() || null, scanning: !!scanning });
const push = () => send('state', snapshot());

function look({ fresh = false } = {}) {
  if (scanning) return scanning;
  scanning = (async () => {
    push();
    const [r, rb] = await Promise.all([
      detectAll({
        games, settings: store.data.settings, cache: fresh ? {} : store.data.found,
        readLink: (p) => shell.readShortcutLink(p),
        report: (partial) => { places = fresh ? { ...places, ...partial } : partial; push(); },
      }),
      robloxReady(),
    ]);
    places = r.result;
    roblox = rb;
    store.data.found = Object.fromEntries(Object.entries(places).map(([id, v]) => [id, v.path]));
    store.save();
    return { found: Object.keys(places).length, stats: r.stats };
  })().finally(() => { scanning = null; push(); });
  return scanning;
}

async function start(id) {
  const g = byId.get(id);
  if (!g) return { ok: false, message: 'That game isn\'t in the hub.' };
  if (running.has(id)) return { ok: false, message: `${g.title} is already open.` };
  const other = clash(g, games, (x) => running.has(x));
  if (other) return { ok: false, message: `Close ${other.title} first. It shares its saves with ${g.title}, so only one can be open.` };
  if (g.kind === 'roblox' && !roblox) { shell.openExternal('https://www.roblox.com/download'); return { ok: false, message: 'Install Roblox from the page that just opened, then try again.' }; }
  try {
    const { done } = await launch(g, places[id]?.path, {
      settings: store.data.settings, logDir: path.join(app.getPath('userData'), 'logs'), shell, BrowserWindow, icon: ICON,
    });
    store.played(id);
    store.data.last = id;
    if (done) {
      const since = Date.now();
      running.set(id, { since });
      done.then(({ crashed, tail }) => {
        running.delete(id);
        const secs = (Date.now() - since) / 1000;
        store.played(id, secs);
        push();
        send('ended', { id, crashed, tail });
        if (store.data.settings.onLaunch === 'minimise' && win && win.isMinimized() && !running.size) win.restore();
        if (closing && !running.size) app.quit();
      });
    }
    push();
    afterLaunch(g, !!done);
    return { ok: true };
  } catch (e) {
    return { ok: false, message: e.message, fix: e.fix || null };
  }
}

let closing = false;
function afterLaunch(g, tracked) {
  const mode = store.data.settings.onLaunch;
  if (mode === 'stay' || process.env.HUB_TEST) return;
  setTimeout(() => {
    if (!win || win.isDestroyed()) return;
    if (mode === 'close') {
      // Stay alive in the background while a game window or play timer still needs us.
      if (tracked) { closing = true; win.hide(); } else app.quit();
    } else win.minimize();
  }, 2600);
}

function createWindow() {
  const s = store.data;
  win = new BrowserWindow({
    width: 1360, height: 840, minWidth: 980, minHeight: 620, ...(s.bounds || {}),
    title: 'Owen\'s Game Hub', icon: ICON, show: false, backgroundColor: '#FF8A3D',
    titleBarStyle: 'hidden', titleBarOverlay: { color: '#00000000', symbolColor: '#14161C', height: 52 },
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.loadFile(path.join(__dirname, '../ui/index.html'));
  win.once('ready-to-show', () => { if (!process.env.HUB_HIDDEN) win.show(); if (s.settings.fullscreen) win.setFullScreen(true); });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.on('close', () => { if (!win.isFullScreen() && !win.isMinimized()) { store.data.bounds = win.getNormalBounds(); } store.flush(); });
  win.on('closed', () => { win = null; });
  for (const ev of ['enter-full-screen', 'leave-full-screen']) win.on(ev, () => { store.data.settings.fullscreen = win.isFullScreen(); store.save(); push(); });
  if (process.env.HUB_DEVTOOLS) win.webContents.openDevTools({ mode: 'detach' });
}

// ---- what the page can ask for
const SETTING = {
  worlds: (v) => ['all', 'picked', 'off'].includes(v), effects: (v) => typeof v === 'boolean', sound: (v) => typeof v === 'boolean',
  volume: (v) => typeof v === 'number' && v >= 0 && v <= 1, onLaunch: (v) => ['minimise', 'stay', 'close'].includes(v),
  fullscreen: (v) => typeof v === 'boolean', startWithWindows: (v) => typeof v === 'boolean', updates: (v) => typeof v === 'boolean',
};
const pickFolder = async (title, defaultPath) => {
  const r = await dialog.showOpenDialog(win, { title, defaultPath, properties: ['openDirectory', 'createDirectory'] });
  return r.canceled ? null : r.filePaths[0];
};

const api = {
  state: () => snapshot(),
  launch: (id) => start(id),
  rescan: async () => { const r = await look({ fresh: true }); return { found: r.found }; },
  remember: (id) => { if (byId.has(id)) { store.data.last = id; store.save(); } },
  set: (key, value) => {
    if (!SETTING[key]?.(value)) return false;
    store.data.settings[key] = value;
    if (key === 'fullscreen') win.setFullScreen(value);
    if (key === 'startWithWindows' && app.isPackaged) app.setLoginItemSettings({ openAtLogin: value });
    if (key === 'updates') updater?.schedule();
    store.save();
    push();
    return true;
  },
  maker: (id, who) => {
    if (!byId.has(id) || !['owen', 'jack', 'both'].includes(who)) return;
    store.data.settings.makers[id] = who;
    store.save(); push();
  },
  hide: (id, on) => {
    if (!byId.has(id)) return;
    const s = store.data.settings;
    s.hidden = s.hidden.filter((x) => x !== id).concat(on ? id : []);
    store.save(); push();
  },
  locate: async (id) => {
    const g = byId.get(id);
    if (!g?.find) return { ok: false };
    const wants = [...(g.find.exe || []), g.find.file].filter(Boolean);
    const want = wants[0];
    const r = await dialog.showOpenDialog(win, {
      title: `Where is ${g.title}? Pick ${want}`, defaultPath: places[id]?.path, properties: ['openFile'],
      filters: [{ name: want, extensions: [...new Set(wants.map((w) => path.extname(w).slice(1)))] }],
    });
    if (r.canceled) return { ok: false };
    if (!(await fits(g, r.filePaths[0]))) return { ok: false, message: `That isn't ${g.title}. Look for a file called ${want}.` };
    store.data.settings.paths[id] = r.filePaths[0];
    places[id] = { path: r.filePaths[0], how: 'chosen' };
    store.data.found[id] = r.filePaths[0];
    store.save(); push();
    return { ok: true };
  },
  openFolder: (id) => { if (places[id]) shell.showItemInFolder(places[id].path); },
  addFolder: async () => {
    const f = await pickFolder('Pick a folder to look for games in');
    if (f && !store.data.settings.folders.includes(f)) { store.data.settings.folders.push(f); store.save(); push(); look(); }
  },
  removeFolder: (f) => { store.data.settings.folders = store.data.settings.folders.filter((x) => x !== f); store.save(); push(); },
  gamesDir: async () => {
    const f = await pickFolder('Where should new games go?', store.data.settings.gamesDir);
    if (f) { store.data.settings.gamesDir = f; store.save(); push(); }
  },
  python: async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Pick python.exe', properties: ['openFile'], filters: [{ name: 'Python', extensions: ['exe'] }] });
    if (!r.canceled && /^python\w*\.exe$/i.test(path.basename(r.filePaths[0]))) { store.data.settings.python = r.filePaths[0]; store.save(); push(); }
  },
  addons: async (id) => {
    const g = byId.get(id);
    return g?.kind === 'python' && places[id] ? installAddons(g, places[id].path, store.data.settings) : false;
  },
  installInfo: async (id) => {
    try { const i = await installer.lookup(byId.get(id)); return i ? { size: i.size, version: i.version } : null; } catch (e) { return { error: e.message }; }
  },
  install: async (id) => {
    const g = byId.get(id);
    if (!g?.get || installs.has(id)) return { ok: false };
    const stop = new AbortController();
    installs.set(id, stop);
    push();
    try {
      const { setup } = await installer.install(g, store.data.settings.gamesDir, (p) => send('progress', { id, ...p }), stop.signal);
      if (setup) {
        const err = await shell.openPath(setup);
        if (err) throw new Error('The installer didn\'t open: ' + err);
        for (let i = 0; i < 60 && !places[id]; i++) { await new Promise((r) => setTimeout(r, 3000)); await look(); }
      } else await look();
      if (!places[id]) return { ok: false, message: `${g.title} was downloaded, but the hub can't see it yet. If its installer is still open, finish that and press Look again in Settings.` };
      return { ok: true };
    } catch (e) {
      return { ok: false, message: e.message === 'cancelled' ? null : e.message };
    } finally { installs.delete(id); push(); }
  },
  cancelInstall: (id) => installs.get(id)?.abort(),
  resetStats: () => { store.data.stats = {}; store.save(); push(); },
  ink: (color) => { if (/^#[0-9a-f]{6}$/i.test(color)) win?.setTitleBarOverlay({ color: '#00000000', symbolColor: color, height: 52 }); },
  quit: () => win?.close(),
  checkUpdate: () => updater?.check('you') || null,
  restartUpdate: () => updater?.restart(),
};

app.on('second-instance', () => {
  closing = false;
  if (!win) return createWindow();
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
});
app.on('window-all-closed', () => app.quit());
app.on('before-quit', () => store?.flush());

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  store = new Store(app.getPath('userData'));
  if (!store.data.settings.gamesDir) store.data.settings.gamesDir = path.join(app.getPath('documents'), 'Owen\'s Game Hub games');
  for (const [name, fn] of Object.entries(api)) {
    ipcMain.handle(name, (e, ...args) => {
      if (!win || e.sender !== win.webContents) throw new Error('not allowed');
      return fn(...args);
    });
  }
  if (app.isPackaged) { // the installed app only; there's nothing to update when running from the code
    const { autoUpdater } = require('electron-updater');
    const port = Number(process.env.HUB_UPDATE_PORT); // the tests serve a pretend release from this computer
    if (port) autoUpdater.setFeedURL({ provider: 'generic', url: `http://127.0.0.1:${port}/` });
    updater = makeUpdater(autoUpdater, { onChange: (s) => send('update', s), isOn: () => store.data.settings.updates });
    setTimeout(() => updater.schedule(), 5000);
  }
  createWindow();
  look();
});
