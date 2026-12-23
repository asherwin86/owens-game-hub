// Turns a Unity web build into a page that works on GitHub Pages. Used by build_site.js.
// GitHub can't tell a browser that a file is squeezed, so the page (site/unity.html) downloads the squeezed files and unpacks them itself.
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const raw = (file) => {
  const d = fs.readFileSync(file);
  if (file.endsWith('.br')) return zlib.brotliDecompressSync(d);
  return d[0] === 0x1f && d[1] === 0x8b ? zlib.gunzipSync(d) : d;
};

// folder: Unity's build folder. out: where the page goes. fill: the words and colours for site/unity.html.
module.exports = function pack(folder, out, fill) {
  const page = fs.readFileSync(path.join(folder, 'index.html'), 'utf8');
  const setting = (key) => new RegExp(`${key}: "([^"]*)"`).exec(page)?.[1] ?? '';
  const file = (key) => path.join(folder, 'Build', new RegExp(`${key}: buildUrl \\+ "/([^"]+)"`).exec(page)[1]);

  fs.mkdirSync(path.join(out, 'Build'), { recursive: true });
  let size = 0;
  for (const [key, name] of [['dataUrl', 'game.data.bin'], ['frameworkUrl', 'game.framework.bin'], ['codeUrl', 'game.wasm.bin']]) {
    const small = zlib.gzipSync(raw(file(key)), { level: 9 });
    size += small.length;
    fs.writeFileSync(path.join(out, 'Build', name), small);
  }
  const loader = fs.readdirSync(path.join(folder, 'Build')).find((f) => f.endsWith('.loader.js'));
  fs.copyFileSync(path.join(folder, 'Build', loader), path.join(out, 'Build', 'game.loader.js'));

  const words = { ...fill, SIZE: size, COMPANY: setting('companyName'), PRODUCT: setting('productName'), VERSION: setting('productVersion') };
  const html = fs.readFileSync(path.join(__dirname, '../site/unity.html'), 'utf8').replace(/%([A-Z]+)%/g, (all, k) => { if (!(k in words)) throw new Error(`site/unity.html needs ${all}`); return words[k]; });
  fs.writeFileSync(path.join(out, 'index.html'), html);
  return size;
};
