'use strict';
// Downloads a missing game from its GitHub page. Only ever runs when someone presses Install.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { Readable } = require('stream');
const { execFile } = require('child_process');

const API = 'https://api.github.com/repos/';
const HEADERS = { 'User-Agent': 'game-hub', Accept: 'application/vnd.github+json' };
const cache = new Map();

/** What would be downloaded: { name, url, size, sha256, version }. */
async function lookup(game) {
  if (!game.get) return null;
  if (cache.has(game.id)) return cache.get(game.id);
  const ask = async (p) => {
    const r = await fetch(API + p, { headers: HEADERS, signal: AbortSignal.timeout(15000) });
    if (r.status === 403 || r.status === 429) throw new Error('GitHub is busy. Try again in a little while.');
    if (!r.ok) throw new Error(`GitHub couldn't find ${game.title} (${r.status}).`);
    return r.json();
  };
  let info;
  if (game.get.source) {
    const repo = await ask(game.get.repo);
    info = { name: 'source.zip', url: `https://codeload.github.com/${game.get.repo}/zip/refs/heads/${repo.default_branch}`, size: 0, sha256: null, version: '' };
  } else {
    const rel = await ask(`${game.get.repo}/releases/${game.get.tag ? 'tags/' + game.get.tag : 'latest'}`);
    const a = (rel.assets || []).find((x) => game.get.asset.test(x.name));
    if (!a) throw new Error(`There's no Windows download for ${game.title} yet.`);
    info = { name: path.basename(a.name), url: a.browser_download_url, size: a.size, sha256: /^sha256:([0-9a-f]{64})$/.exec(a.digest || '')?.[1] || null, version: rel.tag_name };
  }
  if (!/^https:\/\/(github\.com|codeload\.github\.com)\//.test(info.url)) throw new Error('That download isn\'t from GitHub, so it was stopped.');
  cache.set(game.id, info);
  return info;
}

/** Downloads (and unpacks) into <gamesDir>/<id>. Returns { dir, setup } where setup is an installer to run. */
async function install(game, gamesDir, onProgress, signal) {
  const info = await lookup(game);
  const dir = path.join(gamesDir, game.id);
  fs.mkdirSync(dir, { recursive: true });
  const part = path.join(dir, info.name + '.part');
  const file = path.join(dir, info.name);
  try {
    const res = await fetch(info.url, { headers: { 'User-Agent': 'game-hub' }, signal });
    if (!res.ok) throw new Error(`The download didn't start (${res.status}).`);
    const total = Number(res.headers.get('content-length')) || info.size || 0;
    const hash = crypto.createHash('sha256');
    let got = 0, last = 0;
    const out = fs.createWriteStream(part);
    for await (const chunk of Readable.fromWeb(res.body)) {
      hash.update(chunk);
      got += chunk.length;
      if (!out.write(chunk)) await new Promise((r) => out.once('drain', r));
      if (Date.now() - last > 120) { last = Date.now(); onProgress({ got, total, step: 'download' }); }
    }
    await new Promise((ok, no) => out.end((e) => (e ? no(e) : ok())));
    if (info.size && got !== info.size) throw new Error('The download stopped early. Try again.');
    if (info.sha256 && hash.digest('hex') !== info.sha256) throw new Error('The download was damaged, so it wasn\'t used. Try again.');
    fs.renameSync(part, file);
  } catch (e) {
    fs.rmSync(part, { force: true });
    if (e.name === 'AbortError') throw new Error('cancelled');
    throw e;
  }
  if (/\.zip$/i.test(file)) {
    onProgress({ got: 1, total: 1, step: 'unpack' });
    await new Promise((ok, no) => execFile(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'tar.exe'), ['-xf', file, '-C', dir],
      { windowsHide: true }, (e) => (e ? no(new Error('The download couldn\'t be unpacked.')) : ok())));
    fs.rmSync(file, { force: true });
  }
  return { dir, setup: game.get.setup ? file : null };
}

module.exports = { lookup, install };
