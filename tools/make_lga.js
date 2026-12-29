// Makes Owen's Game Hub as an app for Little Games OS: one .lga file with the games that run there inside it.
//   node tools/make_lga.js [the SDK's folder]      it ends up in that folder too
// Needs ffmpeg on the PATH, the kart games' zips in E:/owen-itch-uploads, and Sky Hop Party on the gh-pages branch.
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { execFileSync, execFile } = require('child_process');
const games = require('../src/main/catalog');

const root = path.join(__dirname, '..'), sdk = path.resolve(process.argv[2] || 'E:/little games os/sdk');
const NAME = 'Owen\'s Game Hub', out = path.join(root, 'dist', 'lga', NAME), worlds = path.join(root, 'dist', 'lga', 'worlds');
const ZIPS = 'E:/owen-itch-uploads';

// What can run there, in the order it's shown. Without a website, the game goes inside.
const LIST = [
  ['cleared-to-land', (to) => fs.cpSync(path.join(root, 'assets/games/cleared-to-land'), to, { recursive: true })],
  ['kart-circuit', (to) => unzip(`${ZIPS}/Kart Circuit/kart-circuit-web.zip`, to)],
  ['sky-hop-party', (to) => branch('sky-hop-party', to)],
  ['island-kart-rush', (to) => unzip(`${ZIPS}/Island Kart Rush/island-kart-rush-web.zip`, to)],
  ['tag-game', 'https://owen-tag-game.onrender.com/#play'],
  ['mimi-51', 'https://www.lightningreward.com/'],
  ['mimi-100', 'https://mimi-games-hzi0.onrender.com/'],
];
const tar = path.join(process.env.SystemRoot || 'C:/Windows', 'System32', 'tar.exe');
function unzip(file, to) { fs.mkdirSync(to, { recursive: true }); execFileSync(tar, ['-xf', file, '-C', to]); }
function branch(folder, to) {
  fs.mkdirSync(to, { recursive: true });
  const pack = path.join(to, 'site.tar');
  execFileSync('git', ['archive', '--format=tar', '-o', pack, `origin/gh-pages:${folder}`], { cwd: root });
  execFileSync(tar, ['-xf', pack, '-C', to]);
  fs.rmSync(pack);
  const page = path.join(to, 'index.html'); // it shares the site's font, icon and picture
  fs.writeFileSync(page, fs.readFileSync(page, 'utf8').replaceAll('../archivo.woff2', '../../assets/fonts/archivo.woff2').replaceAll('../icon.png', '../../icon.png').replaceAll('../worlds/', '../../assets/previews/'));
}

const read = (f) => fs.readFileSync(path.join(root, f), 'utf8');
const write = (f, text) => { const p = path.join(out, f); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, text); };
const copy = (from, to) => { const p = path.join(out, to); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.copyFileSync(path.join(root, from), p); };
const swap = (text, pairs) => pairs.reduce((t, [a, b]) => { if (!t.includes(a)) throw new Error('The page changed, so this can\'t be found any more: ' + a); return t.replaceAll(a, b); }, text);

// The home screen there is black and white pixels, so the icon is too: a picture with a play button, and three games under it.
const ICON = `
........................
..####################..
.######################.
.##..................##.
.##.....##...........##.
.##.....####.........##.
.##.....######.......##.
.##.....########.....##.
.##.....#########....##.
.##.....########.....##.
.##.....######.......##.
.##.....####.........##.
.##.....##...........##.
.##..................##.
.######################.
..####################..
........................
........................
.######..######..######.
.#....#..######..#....#.
.#....#..######..#....#.
.#....#..######..#....#.
.######..######..######.
........................`.trim().split('\n');
function png(rows, zoom) {
  const size = rows.length * zoom, dots = Buffer.concat(Array.from({ length: size }, (_, y) => Buffer.from([0, ...Array.from({ length: size }, (_, x) => (rows[y / zoom | 0][x / zoom | 0] === '#' ? 255 : 0))])));
  const part = (type, body) => { const b = Buffer.concat([Buffer.from(type), body]), n = Buffer.alloc(4), c = Buffer.alloc(4); n.writeUInt32BE(body.length); c.writeUInt32BE(zlib.crc32(b)); return Buffer.concat([n, b, c]); };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0); head.writeUInt32BE(size, 4); head[8] = 8;
  return Buffer.concat([Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'), part('IHDR', head), part('IDAT', zlib.deflateSync(dots)), part('IEND', Buffer.alloc(0))]);
}

// A PC inside a PC has to work harder, so the big worlds are smaller there and move 30 times a second.
const shrink = (id) => new Promise((ok, no) => {
  const from = path.join(root, 'assets/previews', id + '.webm'), to = path.join(worlds, id + '.webm');
  if (fs.existsSync(to) && fs.statSync(to).mtimeMs > fs.statSync(from).mtimeMs) return ok();
  execFile('ffmpeg', ['-v', 'error', '-y', '-c:v', 'libvpx-vp9', '-i', from, '-vf', 'fps=30,scale=1024:768:flags=lanczos', '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-auto-alt-ref', '0', '-b:v', '0', '-crf', '34', '-row-mt', '1', '-cpu-used', '2', '-threads', '4', '-an', to], (e) => (e ? no(e) : ok()));
});

(async () => {
  fs.mkdirSync(worlds, { recursive: true });
  fs.rmSync(out, { recursive: true, force: true });
  await Promise.all(LIST.map(([id]) => shrink(id)));

  const list = LIST.map(([id, how]) => {
    const { title, by, kind, genre, color, accent, fx, tagline, about, controls } = games.find((g) => g.id === id);
    copy(`assets/previews/${id}.webp`, `assets/previews/${id}.webp`);
    copy(`assets/previews/${id}-s.webm`, `assets/previews/${id}-s.webm`);
    copy(`dist/lga/worlds/${id}.webm`, `assets/previews/${id}.webm`);
    let shots = 0;
    while (fs.existsSync(path.join(root, `assets/shots/${id}-${shots + 1}.jpg`))) { shots++; copy(`assets/shots/${id}-${shots}.jpg`, `assets/shots/${id}-${shots}.jpg`); }
    if (typeof how !== 'string') how(path.join(out, 'games', id));
    return { id, title, by, kind, genre, color, accent, fx, tagline, about, controls, shots, ...(typeof how === 'string' ? { online: how } : { page: `games/${id}/index.html` }) };
  });
  for (const f of fs.readdirSync(path.join(root, 'assets/sfx'))) copy('assets/sfx/' + f, 'assets/sfx/' + f);
  for (const f of fs.readdirSync(path.join(root, 'assets/fonts'))) copy('assets/fonts/' + f, 'assets/fonts/' + f);

  const here = [['../../assets/', 'assets/']];
  write('index.html', swap(read('src/ui/index.html'), [
    ['font-src \'self\'', 'font-src \'self\'; frame-src \'self\'; connect-src https:'],
    ['<link rel="stylesheet" href="style.css">', '<link rel="stylesheet" href="style.css">\n<link rel="stylesheet" href="os.css">\n<link rel="icon" href="icon.png">'],
    ['<script src="effects.js"></script>', '<script src="games.js"></script>\n<script src="hub.js"></script>\n<script src="effects.js"></script>'],
  ]));
  write('style.css', swap(read('src/ui/style.css'), [...here, ['(prefers-reduced-motion: reduce)', 'not all']])); // see the top of src/os/hub.js
  write('app.js', swap(read('src/ui/app.js'), here));
  copy('src/ui/effects.js', 'effects.js');
  copy('src/os/hub.js', 'hub.js');
  copy('src/os/os.css', 'os.css');
  write('games.js', `'use strict';\nconst GAMES = ${JSON.stringify({ version: require('../package.json').version, more: games.length - list.length, list }, null, 1)};\n`);
  write('icon.png', png(ICON, 2));
  write('app.txt', `name = ${NAME}\nrun = index.html\nicon = icon.png\n`);

  // The SDK checks it and makes the file.
  const say = execFileSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path.join(sdk, 'tools', 'lga.ps1'), 'make', out], { encoding: 'utf8', maxBuffer: 1e7 });
  console.log(say.trim());
  const file = path.join(root, 'dist', 'lga', NAME + '.lga');
  fs.copyFileSync(file, path.join(sdk, NAME + '.lga'));
  console.log(`\n${path.join(sdk, NAME + '.lga')}, ${Math.round(fs.statSync(file).size / 1e6)} MB`);
})().catch((e) => { console.error(String(e.stdout || ''), e.message); process.exit(1); });
