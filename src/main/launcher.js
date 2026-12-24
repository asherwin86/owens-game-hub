'use strict';
// Starts games and keeps track of how long they've been played.
const fs = require('fs');
const path = require('path');
const http = require('http');
const { spawn } = require('child_process');
const { exists, run, unrealEditor } = require('./detect');

const CREATE = { detached: true, windowsHide: false };

function cleanEnv() {
  const env = { ...process.env };
  for (const k of Object.keys(env)) if (/^(ELECTRON_|PORTABLE_EXECUTABLE|_MEI|_PYI|PYTHONHOME)/i.test(k)) delete env[k];
  if (!process.defaultApp) env.OWENS_GAME_HUB = process.execPath; // so a game's Quit can bring the hub back to the front
  return env;
}

// ---- Python: use the game's own .venv, the one from Settings, or whatever Windows finds
async function findPython(dir, chosen, modules) {
  const local = path.join(dir, '.venv', 'Scripts', 'python.exe');
  const tries = [];
  if (await exists(local)) tries.push([local, []]);
  if (chosen) tries.push([chosen, []]);
  tries.push(['python', []], ['py', ['-3']]);
  let works = null;
  const check = `import importlib.util as u,sys;print(sys.executable);print(','.join(m for m in ${JSON.stringify(modules)} if not u.find_spec(m)))`;
  for (const [cmd, pre] of tries) {
    const out = await run(cmd, [...pre, '-c', check]);
    if (!out) continue;
    const [exe, lacking = ''] = out.split(/\r?\n/);
    const hit = { exe: exe.trim(), missing: lacking.trim().split(',').filter(Boolean) };
    if (!hit.missing.length) return hit;
    works = works || hit;
  }
  return works;
}

// ---- web builds: a tiny server on this computer only
const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.wasm': 'application/wasm',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.glb': 'model/gltf-binary', '.txt': 'text/plain; charset=utf-8', '.data': 'application/octet-stream',
};
function serve(folder, port) {
  const root = path.resolve(folder);
  const server = http.createServer((req, res) => {
    let rel;
    try { rel = decodeURIComponent(new URL(req.url, 'http://x').pathname); } catch { res.writeHead(400).end(); return; }
    const file = path.resolve(path.join(root, rel === '/' ? 'index.html' : rel));
    if (file !== root && !file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
    fs.stat(file, (err, st) => {
      if (err || !st.isFile()) { res.writeHead(404).end(); return; }
      res.writeHead(200, { 'Content-Type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Content-Length': st.size, 'Cache-Control': 'no-cache' });
      fs.createReadStream(file).on('error', () => res.destroy()).pipe(res);
    });
  });
  const listen = (p) => new Promise((ok, no) => { server.once('error', no); server.listen(p, '127.0.0.1', () => { server.off('error', no); ok(server); }); });
  // A fixed port keeps each game's saves (browsers store them per address).
  return listen(port).catch(() => listen(0));
}

const FILL = `
  html,body{margin:0!important;height:100%!important;overflow:hidden!important;background:#111!important}
  #unity-container{position:fixed!important;inset:0!important;width:100%!important;height:100%!important;transform:none!important;left:0!important;top:0!important}
  #unity-canvas{width:100%!important;height:100%!important;display:block!important}
  #unity-footer{display:none!important}`;

async function openWeb(game, file, { BrowserWindow, shell, port, icon, saves }) {
  const server = await serve(path.dirname(file), port);
  const origin = `http://127.0.0.1:${server.address().port}`;
  const mine = game.inside && saves; // it comes with the hub, so it knows how to use a save file
  if (mine) saves.begin(game.id);
  const win = new BrowserWindow({
    width: 1280, height: 760, minWidth: 640, minHeight: 400, title: game.title, backgroundColor: '#111111', icon, autoHideMenuBar: true,
    webPreferences: { partition: 'persist:web-games', contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: false, ...(mine && { preload: path.join(__dirname, 'game-preload.js') }) },
  });
  win.setMenu(null);
  if (mine) {
    win.webContents.ipc.on('save:load', (e) => { e.returnValue = saves.load(game.id); });
    win.webContents.ipc.on('save:keep', (e, text) => { e.returnValue = saves.keep(game.id, text); });
  }
  win.on('close', () => win.webContents.session.flushStorageData()); // write down what the game's own browser copy still has waiting
  win.on('page-title-updated', (e) => e.preventDefault());
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(origin)) e.preventDefault(); });
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('dom-ready', () => win.webContents.insertCSS(FILL).catch(() => {}));
  win.webContents.on('before-input-event', (e, i) => {
    if (i.type === 'keyDown' && i.key === 'F11') { win.setFullScreen(!win.isFullScreen()); e.preventDefault(); }
  });
  win.loadURL(origin + '/');
  win.maximize();
  return { page: win, done: new Promise((r) => win.once('closed', () => { server.closeAllConnections?.(); server.close(); r({ code: 0 }); })) };
}

const PORTS = { 'island-kart-rush': 47911, 'kart-circuit': 47912, 'cleared-to-land': 47913 };

// Some games share one save folder, and Windows only lets one of them be open at a time.
const clash = (game, games, isRunning) => (game.shares ? games.find((g) => g !== game && g.shares === game.shares && isRunning(g.id)) : null) || null;

/**
 * Starts a game. Resolves once it has started with { done, pid | page | exe | browser }: `done` settles when the
 * game closes (null if Windows doesn't let us know), and the rest says how to find its window. Throws an Error with a plain message (and .fix) if it can't start.
 */
async function launch(game, file, ctx) {
  const { settings, logDir, shell } = ctx;
  const fail = (msg, fix) => Object.assign(new Error(msg), { fix });

  if (game.kind === 'roblox') {
    if (ctx.roblox === false) { // no Roblox app: the same game runs on Roblox's own site
      await shell.openExternal(`https://play.roblox.com/games/start?placeId=${game.place}`);
      return { done: null, browser: true };
    }
    await shell.openExternal(`roblox://experiences/start?placeId=${game.place}`);
    return { done: null, exe: 'robloxplayerbeta.exe' };
  }
  if (!file || !(await exists(file))) throw fail(`${game.title} isn't where it used to be. Look for games again, or show the hub where it is.`, 'locate');
  if (game.kind === 'web') return openWeb(game, file, { ...ctx, port: PORTS[game.id] || 0 });

  let cmd = file, args = [], cwd = path.dirname(file), opts = { ...CREATE, stdio: 'ignore' }, log = null;
  if (game.kind === 'python') {
    const py = await findPython(cwd, settings.python, game.python.needs);
    if (!py) throw fail(`${game.title} needs Python, and it isn't on this computer. Install it from python.org, then try again.`, 'python');
    if (py.missing.length) throw fail(`${game.title} needs a few Python add-ons first (${py.missing.join(', ')}).`, 'addons');
    fs.mkdirSync(logDir, { recursive: true });
    log = path.join(logDir, `${game.id}.log`);
    const out = fs.openSync(log, 'w');
    cmd = py.exe;
    args = [game.python.script];
    opts = { detached: true, windowsHide: true, stdio: ['ignore', out, out] };
  } else if (game.kind === 'unreal') { // either the finished game (.exe) or the project, which the Unreal editor plays
    const project = /\.uproject$/i.test(file);
    if (project) cmd = await unrealEditor(file);
    if (!cmd) throw fail(`${game.title} runs through Unreal Engine 5, which isn't on this computer. You can get it free from the Epic Games Launcher.`, null);
    args = [...(project ? [file, '-game', '-nosplash'] : []), '-windowed', `-ResX=${ctx.size?.width || 1600}`, `-ResY=${ctx.size?.height || 900}`]; // a window, so there's a close button
  }

  let child, problem;
  try { // Node reports some refusals by throwing and others through the 'error' event
    child = spawn(cmd, args, { ...opts, cwd, env: cleanEnv() });
    problem = await new Promise((ok) => { child.once('spawn', () => ok(null)); child.once('error', ok); });
  } catch (e) { problem = e; }
  if (problem) {
    // Games marked "Run as administrator" in Windows can't be started directly, so open them the way a double-click does.
    if (cmd === file && /^(EACCES|EPERM|UNKNOWN)$/.test(problem.code)) {
      const said = await shell.openPath(file);
      if (!said) return { done: null, exe: path.basename(file).toLowerCase() };
      throw fail(`Windows wouldn't let ${game.title} start. Try opening it once from its folder.`, 'folder');
    }
    throw fail(`${game.title} couldn't start (${problem.code || problem.message}).`, 'folder');
  }
  child.unref();
  const began = Date.now();
  const done = new Promise((r) => child.once('exit', (code) => {
    const early = Date.now() - began < 12000;
    let tail = '';
    if (log && code) { try { tail = fs.readFileSync(log, 'utf8').trim().split(/\r?\n/).slice(-1)[0].slice(0, 200); } catch { /* no log */ } }
    r({ code, crashed: !!code && early, tail });
  }));
  return { done, pid: child.pid };
}

async function installAddons(game, file, settings) {
  const dir = path.dirname(file);
  const py = await findPython(dir, settings.python, []);
  if (!py) return false;
  await new Promise((done) => {
    const c = spawn(py.exe, ['-m', 'pip', 'install', '-r', 'requirements.txt'], { cwd: dir, windowsHide: true, stdio: 'ignore', env: cleanEnv() });
    c.once('exit', done);
    c.once('error', done);
  });
  const again = await findPython(dir, settings.python, game.python.needs);
  return !!again && !again.missing.length;
}

module.exports = { launch, clash, serve, findPython, installAddons, cleanEnv };
