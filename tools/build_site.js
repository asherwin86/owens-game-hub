// Builds the "Play now" web page into dist/site from the hub's own list of games.
//   node tools/build_site.js [folder with Island Kart Rush's web build]
const fs = require('fs');
const path = require('path');
const games = require('../src/main/catalog');

const root = path.join(__dirname, '..'), out = path.join(root, 'dist', 'site');
const URL = 'https://asherwin86.github.io/owens-game-hub/';
const REPO = 'https://github.com/asherwin86/owens-game-hub';
const WHO = { owen: 'Owen', jack: 'Jack', both: 'Owen and Jack' };
const by = (id) => games.find((g) => g.id === id);

// The games that run on a web page, in the order they're shown.
const BROWSER = [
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
const world = (g, big, eager) => `<span class="world"><img src="worlds/${g.id}.webp" data-video="worlds/${g.id}${big ? '' : '-s'}.webm" alt="" width="800" height="600"${eager ? '' : ' loading="lazy"'}></span>`;

const panel = ({ id, url, note }, i) => { const g = by(id); return `
      <a class="panel" style="${paint(g)}" href="${esc(url)}">
        ${world(g, true, i < 2)}
        <span class="words">
          <small>${esc(g.genre)}, made by ${WHO[g.by]}</small>
          <strong>${esc(g.title)}</strong>
          <span>${esc(g.tagline)}</span>
          <b class="go"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" fill="currentColor"/></svg>Play</b>
          <em>${esc(note)}</em>
        </span>
      </a>`; };
const tile = (g) => `
      <li class="tile" style="${paint(g)}">
        ${world(g)}<strong>${esc(g.title)}</strong><span>${esc(g.tagline)}</span><small>Made by ${WHO[g.by]}</small>
        <a class="web" href="https://play.roblox.com/games/start?placeId=${g.place}" aria-label="Play ${esc(g.title)} in your browser">Play in browser</a>
        <a class="app" href="https://www.roblox.com/games/${g.place}" aria-label="Open ${esc(g.title)} on Roblox">Open on Roblox</a></li>`;
const chip = (g) => `
      <li style="${paint(g)}">${world(g)}<strong>${esc(g.title)}</strong></li>`;

const about = 'Four games run right in your browser. Nothing to install and no account to make.';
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
      <p>Eight more, free to play with a Roblox account. <span class="computer">On a computer they run right in your browser, so you don't need the Roblox app.</span></p>
      <ul class="tiles">${roblox.map(tile).join('')}
      </ul>
    </section>

    <section class="block hub">
      <h2>All ${games.length} in one Windows app</h2>
      <p>Owen's Game Hub launches every game on this page, plus these ${rest.length}.</p>
      <ul class="chips">${rest.map(chip).join('')}
      </ul>
      <a class="button" id="download" href="${REPO}/releases/latest">Download for Windows</a>
      <p class="fine">About 130 MB. The app isn't code-signed, so Windows may say "Windows protected your PC". Press <b>More info</b>, then <b>Run anyway</b>.</p>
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
const big = new Set(BROWSER.map((b) => b.id));
for (const g of games) for (const f of [`${g.id}.webp`, big.has(g.id) ? `${g.id}.webm` : `${g.id}-s.webm`]) fs.copyFileSync(path.join(root, 'assets/previews', f), path.join(out, 'worlds', f));

const kart = process.argv[2];
if (kart) for (const f of ['index.html', 'Build', 'TemplateData']) fs.cpSync(path.join(kart, f), path.join(out, 'island-kart-rush', f), { recursive: true });
else console.log('No folder given, so Island Kart Rush was left out.');
console.log('Built', out);
