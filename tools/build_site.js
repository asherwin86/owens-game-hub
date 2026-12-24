// Builds the "Play now" web page into dist/site from the hub's own list of games.
//   node tools/build_site.js [game=folder ...]      for example sky-hop-party="D:/SkyHopParty/WebBuild"
// Unity web builds aren't kept in this repo. Name a game and its build folder to pack it again.
// Leave it out and the copy that's already on the gh-pages branch stays as it is.
// Needs ffmpeg on the PATH: the page gets smaller copies of the hub's animations, so it loads quickly.
const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const games = require('../src/main/catalog');
const packUnity = require('./pack_unity');

const root = path.join(__dirname, '..'), out = path.join(root, 'dist', 'site');
const URL = 'https://asherwin86.github.io/owens-game-hub/';
const REPO = 'https://github.com/asherwin86/owens-game-hub';
const WHO = { owen: 'Owen', jack: 'Jack', both: 'Owen and Jack' };
const by = (id) => games.find((g) => g.id === id);

// The games that run on a web page, in the order they're shown. A Unity game that lives on this site has a tip for its loading screen.
// Low Orbit is live: it runs on Owen's PC, so page.js asks that PC if there's room before offering it. Until it answers, the panel offers the Windows game.
const BROWSER = [
  { id: 'cleared-to-land', url: 'cleared-to-land/', note: 'Best on a computer, with a keyboard or a controller', fresh: true },
  { id: 'low-orbit', url: 'https://orbit.lightningreward.com/', live: true, fresh: true },
  { id: 'tag-game', url: 'https://owen-tag-game.onrender.com/#play', note: 'Phone, tablet or computer. Press Play Tag Game on the next page' },
  { id: 'sky-hop-party', url: 'sky-hop-party/', note: 'Phone, tablet or computer', tip: 'Playing online? Use a nickname. Everyone in your race can see it.' },
  { id: 'mimi-51', url: 'https://www.lightningreward.com/', note: 'Phone, tablet or computer' },
  { id: 'kart-circuit', url: 'https://owen14246.itch.io/kart-circuit', note: 'Best on a computer. Press Run game on the next page' },
  { id: 'mimi-100', url: 'https://mimi-games-hzi0.onrender.com/', note: 'Phone, tablet or computer' },
  { id: 'island-kart-rush', url: 'https://owen14246.itch.io/island-kart-rush', note: 'Best on a computer. Press Run game on the next page' },
];
const first = ['sports-arena', 'crossfire-arena', 'apex-rush'];
const roblox = games.filter((g) => g.kind === 'roblox').sort((a, b) => (first.indexOf(a.id) + 99) % 99 - (first.indexOf(b.id) + 99) % 99);
const rest = games.filter((g) => g.kind !== 'roblox' && !BROWSER.some((b) => b.id === g.id));

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const lum = (h) => { const [r, g, b] = [1, 3, 5].map((i) => { const v = parseInt(h.slice(i, i + 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const inkOn = (h) => ((lum(h) + 0.05) / (lum('#14161C') + 0.05) > 1.05 / (lum(h) + 0.05) ? '#14161C' : '#FFFFFF');
const paint = (g) => `--c:${g.color};--k:${inkOn(g.color)}`;
const GET = 'M10.5 4h3v7h3.7L12 16.6 6.8 11h3.7zM5 18h14v2.4H5z';           // an arrow into a tray
const world = (g, eager) => `<span class="world"><img src="worlds/${g.id}.webp" data-video="worlds/${g.id}.webm" alt="" width="800" height="600"${eager ? '' : ' loading="lazy"'}></span>`;

const panel = ({ id, url, note, fresh, live }, i) => { const g = by(id); return `
      <a class="panel${fresh ? ' wide' : ''}" style="${paint(g)}" ${live ? `id="live" data-live="${esc(url)}" href="${REPO}/releases/latest"` : `href="${esc(url)}"`}>
        ${world(g, i < 3)}
        <span class="words">
          <small>${fresh ? 'New. ' : ''}${esc(g.genre)}, made by ${WHO[g.by]}</small>
          <strong>${esc(g.title)}</strong>
          <span>${esc(g.tagline)}</span>
          <b class="go"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${live ? GET : 'M7 4.5v15l12-7.5z'}" fill="currentColor"/></svg>${live ? '<span>Get it for Windows</span>' : 'Play'}</b>
          <em>${live ? "Free in Owen's Game Hub" : esc(note)}</em>
        </span>
      </a>`; };
const tile = (g) => `
      <li class="tile" style="${paint(g)}">
        ${world(g)}<strong>${esc(g.title)}</strong><span>${esc(g.tagline)}</span><small>Made by ${WHO[g.by]}</small>
        <a class="web" href="https://play.roblox.com/games/start?placeId=${g.place}" aria-label="Play ${esc(g.title)} in your browser">Play in browser</a>
        <a class="app" href="https://www.roblox.com/games/${g.place}" aria-label="Open ${esc(g.title)} on Roblox">Open on Roblox</a></li>`;
const chip = (g) => `
      <li style="${paint(g)}">${world(g)}<strong>${esc(g.title)}</strong></li>`;

const NUMBER = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve'];
const about = `${NUMBER[BROWSER.length]} games run right in your browser. Nothing to install and no account to make.`;
// How big the hub's installer is, to the nearest 10 MB. `npm run dist` writes it down.
const bytes = Number(/^\s+size: (\d+)/m.exec(fs.readFileSync(path.join(root, 'dist/latest.yml'), 'utf8'))[1]);
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Play games by Owen and Jack</title>
<meta name="description" content="${about}">
<meta property="og:type" content="website">
<meta property="og:title" content="Play games by Owen and Jack">
<meta property="og:description" content="${about}">
<meta property="og:url" content="${URL}">
<meta property="og:image" content="${URL}share.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#FFFDF8">
<link rel="icon" href="icon.png">
<link rel="preload" href="archivo.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="style.css">
</head>
<body>
  <header>
    <h1>Games by Owen and Jack</h1>
    <p>${about}</p>
    <button id="share" type="button">Send this page to a friend</button>
  </header>
  <main>
    <section class="panels" aria-label="Play in your browser">${BROWSER.map(panel).join('')}
    </section>

    <section class="block">
      <h2>On Roblox</h2>
      <p>${NUMBER[roblox.length]} more, free to play with a Roblox account. <span class="computer">On a computer they run right in your browser, so you don't need the Roblox app.</span></p>
      <ul class="tiles">${roblox.map(tile).join('')}
      </ul>
    </section>

    <section class="block hub">
      <h2>All ${games.length} in one Windows app</h2>
      <p>Owen's Game Hub launches every game on this page, plus these ${rest.length}.</p>
      <ul class="chips">${rest.map(chip).join('')}
      </ul>
      <a class="button" id="download" href="${REPO}/releases/latest">Download for Windows</a>
      <p class="fine">About ${Math.round(bytes / 1e7) * 10} MB. The app isn't code-signed, so Windows may say "Windows protected your PC". Press <b>More info</b>, then <b>Run anyway</b>.</p>
    </section>
  </main>
  <footer><a href="${REPO}">See how the hub is made</a></footer>
  <script src="page.js"></script>
</body>
</html>
`;

fs.mkdirSync(out, { recursive: true });
for (const f of fs.readdirSync(out)) fs.rmSync(path.join(out, f), { recursive: true, force: true }); // start empty
fs.mkdirSync(path.join(out, 'worlds'));
fs.writeFileSync(path.join(out, 'index.html'), html);
fs.writeFileSync(path.join(out, '.nojekyll'), '');
for (const f of ['style.css', 'page.js', 'share.jpg']) if (fs.existsSync(path.join(root, 'site', f))) fs.copyFileSync(path.join(root, 'site', f), path.join(out, f));
fs.copyFileSync(path.join(root, 'assets/fonts/archivo.woff2'), path.join(out, 'archivo.woff2'));
fs.copyFileSync(path.join(root, 'assets/fonts/ARCHIVO-LICENSE.txt'), path.join(out, 'ARCHIVO-LICENSE.txt'));
fs.copyFileSync(path.join(root, 'build/icon.png'), path.join(out, 'icon.png'));
for (const g of games) if (g.inside && BROWSER.some((b) => b.id === g.id)) fs.cpSync(path.dirname(path.join(root, 'assets', g.inside)), path.join(out, g.id), { recursive: true });

// ---- smaller copies of the animations, kept in dist/site-worlds so they're only made once
const keep = path.join(root, 'dist', 'site-worlds');
fs.mkdirSync(keep, { recursive: true });
const ff = (...a) => new Promise((ok, no) => execFile('ffmpeg', ['-v', 'error', '-y', ...a], (e, o, err) => (e ? no(new Error(err || e.message)) : ok())));
async function shrink(g) {
  const b = BROWSER.find((x) => x.id === g.id), [w, crf] = b?.fresh ? [1200, 34] : b ? [960, 34] : [480, 32]; // wide panel, panel, tile
  const from = path.join(root, 'assets/previews', g.id), vid = path.join(keep, `${g.id}-${w}.webm`), pic = path.join(keep, `${g.id}-${w}.webp`), size = `scale=${w}:${w * 0.75}:flags=lanczos`;
  const old = (f, src) => !fs.existsSync(f) || fs.statSync(f).mtimeMs < fs.statSync(src).mtimeMs;
  if (old(vid, from + '.webm')) await ff('-c:v', 'libvpx-vp9', '-i', from + '.webm', '-vf', `fps=30,${size}`, '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-auto-alt-ref', '0', '-b:v', '0', '-crf', String(crf), '-row-mt', '1', '-cpu-used', '3', '-threads', '3', '-an', vid);
  if (old(pic, from + '.webp')) await ff('-i', from + '.webp', '-vf', `scale=${Math.max(w, 640)}:-1:flags=lanczos`, '-c:v', 'libwebp', '-quality', '84', pic);
  fs.copyFileSync(vid, path.join(out, 'worlds', `${g.id}.webm`)); fs.copyFileSync(pic, path.join(out, 'worlds', `${g.id}.webp`));
}

(async () => {
  const todo = [...games];
  await Promise.all(Array.from({ length: 4 }, async () => { for (let g; (g = todo.shift());) await shrink(g); }));
  const given = new Map(process.argv.slice(2).map((a) => a.split(/=(.*)/s)));
  for (const { id, tip } of BROWSER.filter((b) => b.tip)) {
    if (!given.has(id)) { console.log(`${by(id).title}: no folder given, so keep the copy that's online.`); continue; }
    const g = by(id);
    const size = packUnity(given.get(id), path.join(out, id), { ID: id, TITLE: esc(g.title), WHO: WHO[g.by], TAGLINE: esc(g.tagline), TIP: esc(tip), COLOR: g.color, INK: inkOn(g.color), ACCENT: g.accent, URL: `${URL}${id}/`, SHARE: `${URL}share.jpg` });
    console.log(`${g.title}: packed, ${(size / 1e6).toFixed(1)} MB to download.`);
  }
  const size = (d) => fs.readdirSync(d, { withFileTypes: true }).reduce((n, f) => n + (f.isDirectory() ? size(path.join(d, f.name)) : fs.statSync(path.join(d, f.name)).size), 0);
  console.log('Built', out, `(animations ${(size(path.join(out, 'worlds')) / 1e6).toFixed(1)} MB)`);
})().catch((e) => { console.error(e.message); process.exit(1); });
