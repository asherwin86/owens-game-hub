'use strict';
// Settings, play times and remembered game locations, saved as one small file.
const fs = require('fs');
const path = require('path');

const DEFAULTS = {
  settings: {
    worlds: 'all',            // 'all' | 'picked' | 'off': which little worlds move
    effects: true,            // floating bits and colour splashes
    sound: true,
    volume: 0.6,
    onLaunch: 'minimise',     // 'minimise' | 'stay' | 'close'
    fullscreen: false,        // the hub itself
    fullGames: false,         // every game, once it has loaded
    startWithWindows: false,
    updates: true,            // keep the hub itself up to date
    gamesDir: '',             // where Install puts games
    folders: [],              // extra places to look
    paths: {},                // game id -> place you picked yourself
    makers: {},               // game id -> 'owen' | 'jack' | 'both'
    hidden: [],
    python: '',
  },
  stats: {},                  // game id -> { plays, seconds, last }
  found: {},                  // game id -> where it was last time
  last: 'traffic',
  bounds: null,
};

class Store {
  constructor(dir) {
    this.file = path.join(dir, 'hub.json');
    let saved = {};
    try { saved = JSON.parse(fs.readFileSync(this.file, 'utf8')); } catch { /* first run, or a damaged file */ }
    this.data = { ...structuredClone(DEFAULTS), ...saved, settings: { ...structuredClone(DEFAULTS.settings), ...(saved.settings || {}) } };
  }

  save() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), 250);
  }

  flush() {
    clearTimeout(this.timer);
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    fs.writeFileSync(this.file + '.tmp', JSON.stringify(this.data, null, 2));
    fs.renameSync(this.file + '.tmp', this.file);
  }

  played(id, seconds) {
    const s = (this.data.stats[id] ||= { plays: 0, seconds: 0, last: 0 });
    if (seconds === undefined) { s.plays++; s.last = Date.now(); } else s.seconds += Math.round(seconds);
    this.save();
    return s;
  }
}

module.exports = { Store, DEFAULTS };
