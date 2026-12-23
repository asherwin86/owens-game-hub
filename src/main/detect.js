'use strict';
// Works out which games are already on this computer, so nobody installs one twice.
// It looks in this order and stops at the first hit for each game:
//   1. the place you pointed the hub at yourself   2. where it was last time
//   3. Windows' list of installed apps             4. desktop and Start menu shortcuts
//   5. a quick look through the drives
const fs = require('fs');
const fsp = fs.promises;
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');

const SKIP = new Set([
  'node_modules', 'library', 'intermediate', 'deriveddatacache', 'saved', 'windows', 'programdata', '$recycle.bin',
  'system volume information', 'windowsapps', 'steamlibrary', 'steamapps', 'epic games', 'epic', 'xbox', 'xboxgames',
  'battle.net', 'ubisoft', 'gog', 'unrealcache', 'ollama-models', 'docker', 'wsl', 'wudownloadcache', 'wpsystem',
  'deliveryoptimization', 'recovery', 'perflogs', 'msocache', '__pycache__', 'site-packages', 'ue_5.8', 'unity hub',
  'multimc', 'appdata', 'roms', 'movies', 'music', 'pictures', 'videos', 'blender', 'locales', 'd3d12', 'monobleedingedge',
  '__externalactors__', '__externalobjects__', 'temp', 'tmp', 'android', 'server', 'packages', 'projectsettings', 'usersettings',
]);
const MAX_DEPTH = 5;
const MAX_FOLDERS = 40000;
const TIME_LIMIT = 15000;

const run = (cmd, args) => new Promise((done) => {
  execFile(cmd, args, { windowsHide: true, maxBuffer: 32e6, timeout: 15000 }, (err, out) => done(err ? '' : String(out)));
});
const exists = async (p) => !!p && fsp.access(p).then(() => true, () => false);

// ---- does this file belong to this game?
async function fits(game, file) {
  const f = game.find;
  const name = path.basename(file).toLowerCase();
  if (f.exe?.some((e) => e.toLowerCase() === name)) return true;
  if (name !== f.file?.toLowerCase()) return false;
  for (const other of f.beside || []) if (!(await exists(path.join(path.dirname(file), other)))) return false;
  if (f.contains) {
    const info = await fsp.stat(file).catch(() => null);
    if (!info || info.size > 40000) return false;
    const text = await fsp.readFile(file, 'utf8').catch(() => '');
    return text.includes(f.contains);
  }
  return true;
}

// ---- 3. installed apps
async function installedApps() {
  const keys = [
    'HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall',
    'HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall',
    'HKCU\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall',
  ];
  const outs = await Promise.all(keys.map((k) => run('reg', ['query', k, '/s'])));
  return parseUninstall(outs.join('\r\n'));
}
function parseUninstall(text) {
  const apps = [];
  let app = null;
  for (const line of text.split(/\r?\n/)) {
    if (/^HKEY_/.test(line)) apps.push((app = {}));
    const m = /^\s{4}(DisplayName|DisplayIcon|InstallLocation|DisplayVersion)\s+REG_\w+\s+(.*)$/.exec(line);
    if (m && app) app[m[1]] = m[2].trim();
  }
  return apps.filter((a) => a.DisplayName);
}

// ---- 4. shortcuts
async function shortcuts(readLink) {
  const roots = [
    [path.join(os.homedir(), 'Desktop'), 0],
    ['C:\\Users\\Public\\Desktop', 0],
    [path.join(process.env.APPDATA || '', 'Microsoft\\Windows\\Start Menu\\Programs'), 2],
    [path.join(process.env.ProgramData || 'C:\\ProgramData', 'Microsoft\\Windows\\Start Menu\\Programs'), 2],
  ];
  const targets = [];
  const walk = async (dir, depth) => {
    const items = await fsp.readdir(dir, { withFileTypes: true }).catch(() => []);
    for (const it of items) {
      const p = path.join(dir, it.name);
      if (it.isDirectory() && depth > 0) await walk(p, depth - 1);
      else if (/\.lnk$/i.test(it.name)) {
        try { const t = readLink(p).target; if (t) targets.push(t); } catch { /* not a normal shortcut */ }
      }
    }
  };
  await Promise.all(roots.map(([d, n]) => walk(d, n)));
  return targets;
}

// ---- 5. look through the drives
async function drives() {
  const out = await run('powershell', ['-NoProfile', '-NonInteractive', '-Command',
    "(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3').DeviceID -join ','"]);
  const list = out.trim().split(',').filter((d) => /^[A-Z]:$/i.test(d));
  return list.length ? list.map((d) => d + '\\') : ['C:\\'];
}

async function scan(games, roots, seen = () => {}) {
  const hits = new Map(games.map((g) => [g.id, []]));
  const names = new Map();
  for (const g of games) for (const n of [...(g.find.exe || []), g.find.file].filter(Boolean)) {
    const k = n.toLowerCase();
    names.set(k, [...(names.get(k) || []), g]);
  }
  const started = Date.now();
  const visited = new Set();
  let level = roots.map((r) => ({ dir: r.dir, depth: r.depth ?? MAX_DEPTH }));
  let folders = 0;
  while (level.length && folders < MAX_FOLDERS && Date.now() - started < TIME_LIMIT) {
    const next = [];
    for (let i = 0; i < level.length; i += 48) {
      if (Date.now() - started > TIME_LIMIT) break;
      await Promise.all(level.slice(i, i + 48).map(async ({ dir, depth }) => {
        const key = path.resolve(dir).toLowerCase();
        if (visited.has(key)) return;
        visited.add(key);
        folders++;
        const items = await fsp.readdir(dir, { withFileTypes: true }).catch(() => []);
        for (const it of items) {
          const low = it.name.toLowerCase();
          if (it.isDirectory()) {
            if (depth > 0 && !low.startsWith('.') && !SKIP.has(low) && !/_data$|donotship|backupthisfolder/.test(low)) {
              next.push({ dir: path.join(dir, it.name), depth: depth - 1 });
            }
          } else if (names.has(low)) {
            const file = path.join(dir, it.name);
            for (const g of names.get(low)) if (await fits(g, file)) hits.get(g.id).push(file);
          }
        }
      }));
    }
    seen(folders);
    level = next;
  }
  const found = {};
  for (const g of games) {
    const best = await pick(g, hits.get(g.id));
    if (best) found[g.id] = best;
  }
  return { found, folders, ms: Date.now() - started };
}

// Several copies? Skip leftovers from building the game, then take the newest.
async function pick(game, files) {
  const rows = await Promise.all(files.map(async (file) => {
    const st = await fsp.stat(file).catch(() => null);
    let score = 0;
    if (/win-unpacked|\\backup|\\old\\|debug/i.test(file)) score -= 10;
    if (/\\build\\/i.test(file)) score -= 2;
    if (game.find.prefer && !file.toLowerCase().includes(game.find.prefer)) score -= 1;
    return { file, score, when: st ? st.mtimeMs : 0 };
  }));
  rows.sort((a, b) => b.score - a.score || b.when - a.when || a.file.length - b.file.length);
  return rows[0]?.file || null;
}

function scanRoots(driveList, settings) {
  const home = os.homedir();
  const system = (process.env.SystemDrive || 'C:').toLowerCase();
  const roots = [];
  if (settings.gamesDir) roots.push({ dir: settings.gamesDir });
  for (const f of settings.folders || []) roots.push({ dir: f });
  for (const d of driveList) if (!d.toLowerCase().startsWith(system)) roots.push({ dir: d });
  for (const d of ['Desktop', 'Documents', 'Downloads']) roots.push({ dir: path.join(home, d), depth: 3 });
  for (const d of [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], path.join(process.env.LOCALAPPDATA || '', 'Programs')]) {
    if (d) roots.push({ dir: d, depth: 1 });
  }
  roots.push({ dir: home, depth: 1 });
  return roots;
}

// ---- things other than files
async function robloxReady() {
  if (process.env.HUB_NO_ROBLOX && await exists(process.env.HUB_NO_ROBLOX)) return false; // for testing: acts as if it isn't here while this file is
  const out = await run('reg', ['query', 'HKCU\\Software\\Classes\\roblox-player\\shell\\open\\command', '/ve']);
  const m = /"([^"]+\.exe)"/i.exec(out);
  return !!m && exists(m[1]);
}

async function unrealEditor(project) {
  const text = await fsp.readFile(project, 'utf8').catch(() => '{}');
  let wanted = '';
  try { wanted = JSON.parse(text).EngineAssociation || ''; } catch { /* leave empty */ }
  const engines = []; // [name, folder]: the ones from the Epic launcher, then any added by hand
  const std = await run('reg', ['query', 'HKLM\\SOFTWARE\\EpicGames\\Unreal Engine', '/s', '/v', 'InstalledDirectory']);
  for (const m of std.matchAll(/Unreal Engine\\([^\\\r\n]+)\r?\n\s+InstalledDirectory\s+REG_SZ\s+(.*)/g)) engines.push([m[1].trim(), m[2].trim()]);
  const own = await run('reg', ['query', 'HKCU\\Software\\Epic Games\\Unreal Engine\\Builds']);
  for (const line of own.split(/\r?\n/)) {
    const m = /^\s{4}(\S+)\s+REG_SZ\s+(.*)$/.exec(line);
    if (m) engines.push([m[1], m[2].trim()]);
  }
  // The project's own engine if it's here, or else the first Unreal 5 that is new enough to open it.
  const same = engines.filter(([n]) => n.toLowerCase() === wanted.toLowerCase());
  const need = Number(/^5\.(\d+)$/.exec(wanted)?.[1] ?? 0);
  const close = [];
  for (const e of engines) {
    if (same.includes(e)) continue;
    let v = {};
    try { v = JSON.parse(await fsp.readFile(path.join(e[1], 'Engine', 'Build', 'Build.version'), 'utf8')); } catch { /* not a full engine */ }
    if (v.MajorVersion === 5 && v.MinorVersion >= need) close.push(e);
  }
  for (const [, d] of [...same, ...close]) {
    const exe = path.join(d, 'Engine', 'Binaries', 'Win64', 'UnrealEditor.exe');
    if (await exists(exe)) return exe;
  }
  return null;
}

/** Where a game that comes with the hub lives. In the installed app those files sit beside the packed ones, so they're real files. */
const insidePath = (g) => path.join(__dirname, '../../assets', g.inside).replace(/app\.asar(?=[\\/])/, 'app.asar.unpacked');

/**
 * Finds every game. `report` gets partial results as each step finishes, so the hub fills in quickly.
 * Returns { id: { path, how } }.
 */
async function detectAll({ games, settings, cache = {}, readLink, report = () => {}, deep = true }) {
  const result = {};
  const local = games.filter((g) => g.find);
  const missing = () => local.filter((g) => !result[g.id]);
  for (const g of games) if (g.inside && await exists(insidePath(g))) result[g.id] = { path: insidePath(g), how: 'inside' };

  await Promise.all(local.map(async (g) => {
    const mine = settings.paths?.[g.id];
    if (mine && await exists(mine)) result[g.id] = { path: mine, how: 'chosen' };
    else if (cache[g.id] && await exists(cache[g.id])) result[g.id] = { path: cache[g.id], how: 'remembered' };
  }));
  report({ ...result });

  if (missing().length) {
    const [apps, links] = await Promise.all([installedApps(), shortcuts(readLink)]);
    for (const g of missing()) {
      const app = g.find.installed && apps.find((a) => g.find.installed.test(a.DisplayName));
      const icon = app?.DisplayIcon?.replace(/,-?\d+$/, '').replace(/"/g, '');
      if (icon && /\.exe$/i.test(icon) && await exists(icon)) { result[g.id] = { path: icon, how: 'installed' }; continue; }
      const own = [];
      for (const t of links) if (await fits(g, t) && await exists(t)) own.push(t);
      const link = await pick(g, own);
      if (link) result[g.id] = { path: link, how: 'shortcut' };
    }
    report({ ...result });
  }

  let stats = null;
  if (deep && missing().length) {
    stats = await scan(missing(), scanRoots(await drives(), settings));
    for (const [id, p] of Object.entries(stats.found)) result[id] = { path: p, how: 'found' };
    report({ ...result });
  }
  return { result, stats };
}

module.exports = { insidePath, detectAll, scan, pick, fits, parseUninstall, robloxReady, unrealEditor, exists, run };
