'use strict';
// One small file per game that comes with the hub. The game's window keeps its own copy too, but that one can get lost:
// it's tied to an address, and Chromium takes its time writing it down.
const fs = require('fs');
const path = require('path');

const LIMIT = 2e6; // far more than any save needs
const whole = (text) => { try { return typeof text === 'string' && text.length <= LIMIT && JSON.parse(text) !== null; } catch { return false; } };

class Saves {
  constructor(dir) { this.dir = dir; }
  file(id, old) { return path.join(this.dir, `${id}${old ? '.old' : ''}.json`); }
  read(file) { try { const text = fs.readFileSync(file, 'utf8'); return whole(text) ? text : null; } catch { return null; } }

  /** The save, or the one from last time if this one is damaged. */
  load(id) { return this.read(this.file(id)) ?? this.read(this.file(id, true)); }

  /** The game is opening: put a copy of the save aside. */
  begin(id) { const text = this.read(this.file(id)); if (text) this.write(this.file(id, true), text); }

  /** Writes a save. The old one stays until the new one is safely on the disk. */
  keep(id, text) { return whole(text) && this.write(this.file(id), text); }

  write(file, text) {
    try {
      fs.mkdirSync(this.dir, { recursive: true });
      const fd = fs.openSync(file + '.tmp', 'w');
      try { fs.writeSync(fd, text); fs.fsyncSync(fd); } finally { fs.closeSync(fd); }
      fs.renameSync(file + '.tmp', file);
      return true;
    } catch (e) { console.warn(`Couldn't write ${file}:`, e.message); return false; }
  }
}

module.exports = { Saves };
