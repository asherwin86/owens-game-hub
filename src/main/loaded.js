'use strict';
// Waits until a game has really loaded: its window is open and there's a proper picture in it.
// While they load, games show one flat colour, or a small logo on one (over 90% the same colour).
const drawn = (m) => !!m && m.flat < 0.9 && m.colours >= 40 && m.spread >= 4;
const nap = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * pid: the program the hub started (its children count too). exe: or find it by file name.
 * hwnd: or one exact window. ignore: windows that were already open. ready: an extra check.
 * onWindow: told about each window the game opens, long before it has loaded.
 * Resolves with { step: 'loaded' | 'late' | 'stopped', window }.
 */
async function untilLoaded({ pid, exe, hwnd, ignore = new Set(), ready, eyes, signal, onWindow, note, every = 180, hold = 550, limit = 60000 }) {
  const mine = new Set(pid ? [pid] : []);
  const began = Date.now();
  let window = null, since = 0;
  const stopped = new Promise((r) => { if (signal?.aborted) r(); else signal?.addEventListener('abort', r, { once: true }); }).then(() => 'stopped');
  const late = nap(limit).then(() => 'late');
  const watch = (async () => {
    while (!signal?.aborted && Date.now() - began < limit) {
      if (!hwnd) {
        const all = eyes.programs();
        if (exe) for (const [p, x] of all) if (x.exe === exe) mine.add(p);
        for (let more = true; more;) { // a starter program often opens the real game and leaves
          more = false;
          for (const [p, x] of all) if (!mine.has(p) && mine.has(x.parent)) { mine.add(p); more = true; }
        }
      }
      const w = eyes.windowsOf(mine).find((x) => (hwnd ? x.hwnd === hwnd : !ignore.has(x.hwnd)));
      if (w) {
        if (window?.hwnd !== w.hwnd) { since = 0; onWindow?.(w); }
        window = w;
        const px = await eyes.glimpse(w), m = px && eyes.measure(px);
        note?.(w, m, Date.now() - began, px);
        if (drawn(m) && (!ready || await ready(w))) {
          since ||= Date.now();
          if (Date.now() - since >= hold) return 'loaded'; // still there a moment later, so it wasn't a flicker
        } else since = 0;
      }
      await nap(every);
    }
    return 'late';
  })();
  const step = await Promise.race([watch, stopped, late]);
  return { step, window };
}

module.exports = { untilLoaded, drawn };
