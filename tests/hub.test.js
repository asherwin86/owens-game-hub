// npm test
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const crypto = require('crypto');
const { execFileSync } = require('child_process');
const games = require('../src/main/catalog');
const { insidePath, detectAll, scan, pick, fits, parseUninstall } = require('../src/main/detect');
const { serve, launch, clash, findPython, cleanEnv } = require('../src/main/launcher');
const { Store } = require('../src/main/store');
const { Saves } = require('../src/main/saves');
const { install, lookup } = require('../src/main/installer');
const { makeUpdater } = require('../src/main/updater');
const { EventEmitter } = require('events');

const made = [];
const tmp = () => { const d = fs.mkdtempSync(path.join(os.tmpdir(), 'hub-test-')); made.push(d); return d; };
test.after(() => { for (const d of made) fs.rmSync(d, { recursive: true, force: true }); });
const put = (root, rel, text = 'x') => { const f = path.join(root, rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, text); return f; };
const G = (id) => games.find((g) => g.id === id);

test('every game has everything the hub needs', () => {
  const ids = new Set();
  for (const g of games) {
    assert.ok(!ids.has(g.id), g.id + ' is listed twice'); ids.add(g.id);
    for (const k of ['title', 'tagline', 'about', 'genre']) assert.ok(g[k], `${g.id}.${k}`);
    for (const k of ['color', 'accent']) assert.match(g[k], /^#[0-9A-F]{6}$/i);
    assert.ok(['owen', 'jack'].includes(g.by));
    assert.ok(g.controls.length && g.controls.every((c) => c.length === 2));
    assert.ok(g.kind === 'roblox' ? /^\d+$/.test(g.place) : g.inside ? fs.existsSync(insidePath(g)) : g.find, g.id + ' needs a way to be found');
    for (const f of [`${g.id}.webm`, `${g.id}-s.webm`, `${g.id}.webp`]) assert.ok(fs.existsSync(path.join(__dirname, '../assets/previews', f)), f);
    if (g.find?.exe && g.get && !g.get.source) assert.ok(g.get.asset instanceof RegExp);
  }
});

test('finds games in folders and ignores lookalikes', async () => {
  const root = tmp();
  const traffic = put(root, 'a/traffic/traffic.py'); put(root, 'a/traffic/game/app.py'); put(root, 'a/traffic/requirements.txt');
  put(root, 'b/not the game/traffic.py');
  put(root, 'c/node_modules/BinDay.exe'); const bin = put(root, 'c/dist/BinDay.exe');
  put(root, 'k1/index.html', '<title>Unity Web Player | SkyHopParty</title>');
  const kart = put(root, 'k2/index.html', '<title>Unity Web Player | KartRacer</title>');
  const r = await scan([G('traffic'), G('bin-day'), G('island-kart-rush'), G('drone-sim')], [{ dir: root }]);
  assert.deepStrictEqual(r.found, { traffic, 'bin-day': bin, 'island-kart-rush': kart });
});

test('prefers the finished, newest copy', async () => {
  const root = tmp();
  const raw = put(root, 'dist/win-unpacked/Drone Sim.exe'); const old = put(root, 'one/DroneSim.exe'); const good = put(root, 'two/DroneSim.exe');
  fs.utimesSync(old, 1000, 1000); fs.utimesSync(raw, 9e8, 9e8 + 9999); fs.utimesSync(good, 9e8, 9e8);
  assert.strictEqual(await pick(G('drone-sim'), [raw, old, good]), good);
});

test('uses a remembered place, and looks again when the game has moved', async () => {
  const root = tmp();
  const f = put(root, 'x/BinDay.exe');
  const settings = { paths: {}, folders: [], gamesDir: root };
  const a = await detectAll({ games: [G('bin-day')], settings, cache: { 'bin-day': f }, readLink: () => ({}), deep: false });
  assert.deepStrictEqual(a.result['bin-day'], { path: f, how: 'remembered' });
  const b = await detectAll({ games: [G('bin-day')], settings, cache: { 'bin-day': f + '.gone' }, readLink: () => ({}), deep: false });
  assert.notStrictEqual(b.result['bin-day']?.how, 'remembered');
  const c = await detectAll({ games: [G('bin-day')], settings: { ...settings, paths: { 'bin-day': f } }, cache: {}, readLink: () => ({}), deep: false });
  assert.strictEqual(c.result['bin-day'].how, 'chosen');
});

test('a game that comes with the hub is always ready, and runs from its own folder', async () => {
  const g = G('cleared-to-land');
  const r = await detectAll({ games: [g], settings: { paths: {}, folders: [] }, cache: {}, readLink: () => ({}), deep: false });
  assert.deepStrictEqual(r.result[g.id], { path: insidePath(g), how: 'inside' });
  const page = fs.readFileSync(insidePath(g), 'utf8');
  for (const m of page.matchAll(/(?:src|href)="([\w./-]+)"/g)) assert.ok(fs.existsSync(path.join(path.dirname(insidePath(g)), m[1])), m[1]);
  assert.match(page, /data-hub="wait"/, 'so the hub can tell when it has loaded');
  assert.ok(fs.existsSync(path.join(path.dirname(insidePath(g)), 'LICENSES.txt')));
  const s = await serve(path.dirname(insidePath(g)), 0);
  const head = (p) => new Promise((ok) => http.get({ host: '127.0.0.1', port: s.address().port, path: p }, (q) => { q.resume(); q.on('end', () => ok([q.statusCode, q.headers['content-type']])); }));
  assert.deepStrictEqual(await head('/models/skipper.glb'), [200, 'model/gltf-binary']);
  s.close();
});

test('reads Windows\' installed apps list', () => {
  const apps = parseUninstall('\r\nHKEY_LOCAL_MACHINE\\SOFTWARE\\X\\abc\r\n    DisplayName    REG_SZ    51 Mimi Games 1.0.65\r\n    DisplayIcon    REG_SZ    E:\\51 mimi games\\51 Mimi Games.exe,0\r\n\r\nHKEY_LOCAL_MACHINE\\SOFTWARE\\X\\nothing\r\n');
  assert.strictEqual(apps.length, 1);
  assert.ok(G('mimi-51').find.installed.test(apps[0].DisplayName));
  assert.ok(!G('mimi-51').find.installed.test('151 Mimi Games'));
  assert.strictEqual(apps[0].DisplayIcon, 'E:\\51 mimi games\\51 Mimi Games.exe,0');
});

test('the web game server only serves the game folder', async () => {
  const root = tmp();
  put(root, 'secret.txt', 'secret'); put(root, 'game/index.html', '<b>hi</b>'); put(root, 'game-2/x.txt', 'other');
  const s = await serve(path.join(root, 'game'), 0);
  const get = (p) => new Promise((ok) => http.get({ host: '127.0.0.1', port: s.address().port, path: p }, (r) => { let t = ''; r.on('data', (d) => (t += d)); r.on('end', () => ok([r.statusCode, t])); }));
  assert.deepStrictEqual(await get('/'), [200, '<b>hi</b>']);
  for (const p of ['/../secret.txt', '/..%2fsecret.txt', '/..%5csecret.txt', '/..%2fgame-2%2fx.txt', '/%', '/nope']) {
    const [code, body] = await get(p);
    assert.ok(code >= 400, `${p} gave ${code}`); assert.ok(!/secret|other/.test(body));
  }
  assert.strictEqual(s.address().address, '127.0.0.1');
  s.close();
});

test('runs a Python game with its own command, and reports how it ended', async () => {
  const dir = tmp();
  const py = put(dir, 'traffic.py', 'import sys\nopen("ran.txt","w").write("yes")\nprint("oh no")\nsys.exit(3)');
  const g = { ...G('traffic'), python: { script: 'traffic.py', needs: [] } };
  const { done } = await launch(g, py, { settings: {}, logDir: path.join(dir, 'logs') });
  const end = await done;
  assert.strictEqual(fs.readFileSync(path.join(dir, 'ran.txt'), 'utf8'), 'yes');
  assert.deepStrictEqual(end, { code: 3, crashed: true, tail: 'oh no' });
});

test('says what is wrong when a game cannot start', async () => {
  await assert.rejects(launch(G('bin-day'), 'C:\\nope\\BinDay.exe', { settings: {} }), (e) => e.fix === 'locate');
  const dir = tmp(); const f = put(dir, 'traffic.py');
  await assert.rejects(launch({ ...G('traffic'), python: { script: 'traffic.py', needs: ['no_such_addon_xyz'] } }, f, { settings: {}, logDir: dir }), (e) => e.fix === 'addons' && /no_such_addon_xyz/.test(e.message));
});

test('settings survive a restart and a damaged file', () => {
  const dir = tmp();
  const s = new Store(dir);
  s.data.settings.volume = 0.2; s.played('traffic'); s.played('traffic', 61.4); s.flush();
  const again = new Store(dir);
  assert.strictEqual(again.data.settings.volume, 0.2);
  assert.strictEqual(again.data.settings.worlds, 'all');
  assert.deepStrictEqual([again.data.stats.traffic.plays, again.data.stats.traffic.seconds], [1, 61]);
  fs.writeFileSync(path.join(dir, 'hub.json'), '{oops');
  assert.strictEqual(new Store(dir).data.settings.volume, 0.6);
});

test('games do not inherit the hub\'s own Electron settings', () => {
  process.env.ELECTRON_RUN_AS_NODE = '1';
  assert.ok(!('ELECTRON_RUN_AS_NODE' in cleanEnv())); assert.ok('PATH' in cleanEnv() || 'Path' in cleanEnv());
  delete process.env.ELECTRON_RUN_AS_NODE;
});

test('a game Windows won\'t start directly is opened like a double-click', async () => {
  const exe = put(tmp(), 'TagGame.exe', 'not really a program');
  const opened = [];
  const ctx = (said) => ({ settings: {}, logDir: tmp(), shell: { openPath: async (f) => { opened.push(f); return said; } } });
  assert.deepStrictEqual(await launch(G('tag-game'), exe, ctx('')), { done: null, exe: path.basename(exe).toLowerCase() });
  assert.deepStrictEqual(opened, [exe]);
  await assert.rejects(launch(G('tag-game'), exe, ctx('refused')), (e) => e.fix === 'folder' && /Tag Game/.test(e.message));
});

test('100 and 200 Mimi Games can\'t be open together', () => {
  const open = new Set(['mimi-100']);
  assert.strictEqual(clash(G('mimi-200'), games, (id) => open.has(id)).id, 'mimi-100');
  assert.strictEqual(clash(G('mimi-100'), games, (id) => open.has(id)), null);
  assert.strictEqual(clash(G('traffic'), games, (id) => open.has(id)), null);
});

test('installs a missing game from GitHub, then finds it', async (t) => {
  const src = tmp(), root = tmp();
  put(src, 'TagGame.exe', 'a game'); fs.mkdirSync(path.join(src, 'TagGame_Data'));
  const zip = path.join(root, 'made.zip');
  execFileSync(path.join(process.env.SystemRoot, 'System32', 'tar.exe'), ['-a', '-cf', zip, '-C', src, 'TagGame.exe', 'TagGame_Data']);
  const bytes = fs.readFileSync(zip);
  let sum = crypto.createHash('sha256').update(bytes).digest('hex');
  t.mock.method(global, 'fetch', async (url) => (/releases\/latest$/.test(url)
    ? Response.json({ tag_name: 'v1', assets: [{ name: 'TagGame-Windows.zip', size: bytes.length, digest: 'sha256:' + sum, browser_download_url: 'https://github.com/x/y/TagGame-Windows.zip' }] })
    : new Response(bytes, { headers: { 'content-length': String(bytes.length) } })));
  const steps = [];
  const { dir, setup } = await install(G('tag-game'), path.join(root, 'games'), (p) => steps.push(p.step));
  assert.strictEqual(setup, null);
  assert.strictEqual(steps.at(-1), 'unpack');
  assert.deepStrictEqual(fs.readdirSync(dir).sort(), ['TagGame.exe', 'TagGame_Data']);
  assert.strictEqual((await scan([G('tag-game')], [{ dir: path.join(root, 'games') }])).found['tag-game'], path.join(dir, 'TagGame.exe'));
  sum = '0'.repeat(64); // a download that doesn't match what GitHub promised is thrown away
  const copy = { ...G('tag-game'), id: 'tag-game-2' };
  await assert.rejects(install(copy, path.join(root, 'games'), () => {}), /damaged/);
  assert.deepStrictEqual(fs.readdirSync(path.join(root, 'games', 'tag-game-2')), []);
});

test('games in the shared downloads release are looked up there', async (t) => {
  const asked = [];
  const names = ['Traffic-Windows.zip', 'Cash-Grab-Getaway-Windows.zip', 'Island-Kart-Rush-Web.zip', 'Low-Orbit-Windows.zip', 'Loose-Cable-Windows.zip'];
  t.mock.method(global, 'fetch', async (url) => { asked.push(url); return Response.json({ tag_name: 'game-downloads', assets: names.map((name) => ({ name, size: 1, browser_download_url: 'https://github.com/x/' + name })) }); });
  const got = [];
  for (const id of ['traffic', 'cash-grab-getaway', 'island-kart-rush', 'low-orbit', 'loose-cable']) got.push((await lookup(G(id))).name);
  assert.deepStrictEqual(got, names);
  assert.ok(asked.every((u) => u.endsWith('/owens-game-hub/releases/tags/game-downloads')));
  assert.ok(games.every((g) => g.kind === 'roblox' || g.get || g.inside), 'every PC game has a download');
});

test('the updater downloads quietly, installs on close, and respects the switch', async () => {
  const engine = Object.assign(new EventEmitter(), {
    checks: 0, async checkForUpdates() { this.checks++; this.emit('checking-for-update'); this.emit('update-available', { version: '9.9.9' }); this.emit('download-progress', { percent: 41.7 }); this.emit('update-downloaded', { version: '9.9.9' }); },
    quitAndInstall(...a) { this.quit = a; },
  });
  const seen = [];
  let on = false;
  const u = makeUpdater(engine, { onChange: (s) => seen.push(s.step + (s.percent ?? '')), isOn: () => on });
  u.schedule();
  assert.strictEqual(engine.checks, 0, 'switched off means no checks');
  assert.strictEqual(engine.autoInstallOnAppQuit, false);
  u.restart();
  assert.strictEqual(engine.quit, undefined, 'nothing to restart into yet');
  await u.check('you');
  assert.deepStrictEqual(seen, ['checking', 'downloading0', 'downloading42', 'ready']);
  assert.strictEqual(engine.autoInstallOnAppQuit, true);
  await u.check();
  assert.strictEqual(engine.checks, 1, 'no second download once one is ready');
  u.restart();
  assert.deepStrictEqual(engine.quit, [true, true]);
  const broken = Object.assign(new EventEmitter(), { async checkForUpdates() { throw new Error('offline'); } });
  assert.strictEqual((await makeUpdater(broken, { onChange() {}, isOn: () => true }).check()).step, 'failed');
});

test('an Unreal game runs as a project or as a finished game', async () => {
  const root = tmp(), g = { id: 'made-in-unreal', title: 'Made in Unreal', kind: 'unreal', find: { file: 'MadeInUnreal.uproject', exe: ['MadeInUnreal.exe'], prefer: '.uproject' } };
  const exe = put(root, 'game/MadeInUnreal.exe', 'not really a program');
  assert.strictEqual((await scan([g], [{ dir: root }])).found[g.id], exe);
  const opened = [];
  await launch(g, exe, { settings: {}, logDir: tmp(), shell: { openPath: async (f) => { opened.push(f); return ''; } } });
  assert.deepStrictEqual(opened, [exe], 'the finished game starts without looking for Unreal');
  const project = put(root, 'dev/MadeInUnreal.uproject', '{}');
  fs.utimesSync(project, 1, 1);
  assert.strictEqual((await scan([g], [{ dir: root }])).found[g.id], project, 'the project wins, even when it is older');
  assert.strictEqual(await fits(g, put(root, 'x/Other.exe')), false);
});

// ---- waiting for a game to load
const { untilLoaded, drawn } = require('../src/main/loaded');
const BLANK = { flat: 1, colours: 1, spread: 0 }, LOGO = { flat: 0.95, colours: 62, spread: 23 }, HALF = { flat: 0.75, colours: 8, spread: 0.4 }, MENU = { flat: 0.83, colours: 128, spread: 21 };
/** A pretend computer: programs and windows come and go as the given function says, by the moment. */
const pretend = (at) => { const t0 = Date.now(); const now = () => at(Date.now() - t0); return { programs: () => new Map(now().programs), windowsOf: (pids) => now().windows.filter((w) => pids.has(w.pid)), glimpse: async (w) => w.shows, measure: (m) => m }; };
const quick = { every: 10, hold: 60, limit: 1500 };

test('a game counts as loaded once there\'s a real picture in it', () => {
  assert.deepStrictEqual([BLANK, LOGO, HALF, MENU, null].map(drawn), [false, false, false, true, false]);
});
test('waits past a blank window and a logo, in a program the first one opened', async () => {
  const steps = [];
  const eyes = pretend((ms) => ({
    programs: ms < 80 ? [[10, { parent: 1, exe: 'start.exe' }], [11, { parent: 10, exe: 'game.exe' }]] : [[11, { parent: 1, exe: 'game.exe' }]], // the starter leaves
    windows: ms < 50 ? [] : [{ hwnd: 7, pid: 11, w: 800, h: 600, shows: ms < 150 ? BLANK : ms < 300 ? LOGO : MENU }, { hwnd: 8, pid: 99, w: 900, h: 700, shows: MENU }],
  }));
  const t = Date.now();
  const r = await untilLoaded({ ...quick, pid: 10, eyes, onWindow: (w) => steps.push(w.hwnd) });
  assert.strictEqual(r.step, 'loaded');
  assert.strictEqual(r.window.hwnd, 7, 'and never looks at somebody else\'s window');
  assert.deepStrictEqual(steps, [7]);
  assert.ok(Date.now() - t >= 350, 'not before the menu had been there a moment');
});
test('a flicker doesn\'t count, and a window that was already open is ignored', async () => {
  const eyes = pretend((ms) => ({ programs: [[5, { parent: 1, exe: 'robloxplayerbeta.exe' }]], windows: [{ hwnd: 1, pid: 5, shows: MENU }, { hwnd: 2, pid: 5, shows: ms > 40 && ms < 70 ? MENU : BLANK }] }));
  const r = await untilLoaded({ ...quick, limit: 300, exe: 'robloxplayerbeta.exe', ignore: new Set([1]), eyes });
  assert.deepStrictEqual([r.step, r.window.hwnd], ['late', 2]);
});
test('stops waiting straight away when told to, even if the game has frozen', async () => {
  const stop = new AbortController(), t = Date.now();
  const eyes = { ...pretend(() => ({ programs: [[3, { parent: 1, exe: 'a.exe' }]], windows: [{ hwnd: 4, pid: 3 }] })), glimpse: () => new Promise(() => {}) };
  setTimeout(() => stop.abort(), 60);
  const r = await untilLoaded({ ...quick, pid: 3, eyes, signal: stop.signal });
  assert.strictEqual(r.step, 'stopped');
  assert.ok(Date.now() - t < 400);
});
test('the hub can see real windows on this computer', () => {
  const eyes = require('../src/main/windows');
  assert.ok(eyes.programs().get(process.pid)?.exe.includes('node'));
  const full = { x: 0, y: 0, width: 2560, height: 1440 };
  assert.strictEqual(eyes.fills({ x: -8, y: -31, w: 2576, h: 1479 }, full), true);
  assert.strictEqual(eyes.fills({ x: 0, y: 0, w: 2560, h: 1392 }, full), false, 'the taskbar still shows');
});

test('Roblox games open in the app, or in the browser when there\'s no app', async () => {
  const opened = [];
  const ctx = (roblox) => ({ settings: {}, logDir: tmp(), roblox, shell: { openExternal: async (u) => { opened.push(u); } } });
  assert.deepStrictEqual(await launch(G('blockcraft'), undefined, ctx(true)), { done: null, exe: 'robloxplayerbeta.exe' });
  assert.deepStrictEqual(await launch(G('blockcraft'), undefined, ctx(false)), { done: null, browser: true });
  assert.deepStrictEqual(opened, ['roblox://experiences/start?placeId=116702321774247', 'https://play.roblox.com/games/start?placeId=116702321774247']);
});

test('a game that comes with the hub never loses its save', () => {
  const dir = path.join(tmp(), 'saves'), s = new Saves(dir), file = path.join(dir, 'g.json');
  assert.strictEqual(s.load('g'), null);
  s.begin('g'); // nothing to put aside the first time
  assert.ok(s.keep('g', '{"stars":3}')); assert.ok(s.keep('g', '{"stars":6}'));
  assert.strictEqual(s.load('g'), '{"stars":6}');
  s.begin('g'); assert.ok(s.keep('g', '{"stars":9}'));
  assert.strictEqual(s.load('g'), '{"stars":9}');
  fs.writeFileSync(file, '{"stars":'); assert.strictEqual(s.load('g'), '{"stars":6}', 'a damaged file means the one from last time');
  s.begin('g'); assert.strictEqual(s.load('g'), '{"stars":6}', 'a damaged file is never put aside over a good one');
  fs.rmSync(file); assert.strictEqual(s.load('g'), '{"stars":6}');
  for (const bad of ['', 'nonsense', 'null', undefined, 7, '"' + 'x'.repeat(3e6) + '"']) assert.ok(!s.keep('g', bad));
  assert.strictEqual(s.load('g'), '{"stars":6}');
  assert.deepStrictEqual(fs.readdirSync(dir), ['g.old.json'], 'no leftovers');
  const stuck = put(tmp(), 'a-file'), full = new Saves(path.join(stuck, 'saves')); const warn = console.warn; console.warn = () => {}; assert.strictEqual(full.keep('g', '{}'), false, 'a folder it cannot write to is not a crash'); console.warn = warn;
});

test('the version for Little Games OS answers everything the page asks', () => {
  const page = fs.readFileSync(path.join(__dirname, '../src/ui/app.js'), 'utf8'), os = fs.readFileSync(path.join(__dirname, '../src/os/hub.js'), 'utf8');
  const asked = new Set([...page.matchAll(/\bhub\.(\w+)\(/g)].map((m) => m[1]));
  assert.ok(asked.size > 15);
  for (const name of asked) assert.match(os, new RegExp(`\\b${name}: `), `src/os/hub.js has no ${name}`);
});
