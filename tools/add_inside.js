// Copies a finished web game into the hub, for games that come with it.
//   node tools/add_inside.js <game id> <folder with its index.html>
const fs = require('fs'), path = require('path');
const [id, from] = process.argv.slice(2), games = require('../src/main/catalog');
const g = games.find((x) => x.id === id && x.inside);
if (!g || !from || !fs.existsSync(path.join(from, 'index.html'))) { console.error('Usage: node tools/add_inside.js <game id> <folder with its index.html>'); process.exit(1); }
const to = path.dirname(path.join(__dirname, '../assets', g.inside));
fs.rmSync(to, { recursive: true, force: true }); // the old copy, so nothing is left behind
fs.cpSync(from, to, { recursive: true, filter: (f) => path.basename(f) !== 'build.txt' });
console.log(`${g.title} is in ${path.relative(process.cwd(), to)}`);
