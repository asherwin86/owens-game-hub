'use strict';
// Looks at other programs' windows, so the hub can tell when a game has really loaded.
// It only ever looks at windows belonging to the game it just started.
const koffi = require('koffi');
const user = koffi.load('user32.dll'), gdi = koffi.load('gdi32.dll'), kernel = koffi.load('kernel32.dll'), dwm = koffi.load('dwmapi.dll');

const RECT = koffi.struct('HubRect', { left: 'int32', top: 'int32', right: 'int32', bottom: 'int32' });
const ENTRY = koffi.struct('HubProcess', {
  size: 'uint32', usage: 'uint32', pid: 'uint32', heap: 'uintptr_t', module: 'uint32', threads: 'uint32', parent: 'uint32',
  priority: 'int32', flags: 'uint32', exe: koffi.array('char16_t', 260, 'String'),
});
const EACH = koffi.proto('bool __stdcall HubEachWindow(intptr_t hwnd, intptr_t data)');

const f = {
  snapshot: kernel.func('intptr_t __stdcall CreateToolhelp32Snapshot(uint32 flags, uint32 pid)'),
  first: kernel.func('bool __stdcall Process32FirstW(intptr_t snap, _Inout_ HubProcess *e)'),
  next: kernel.func('bool __stdcall Process32NextW(intptr_t snap, _Inout_ HubProcess *e)'),
  close: kernel.func('bool __stdcall CloseHandle(intptr_t h)'),
  each: user.func('EnumWindows', 'bool', [koffi.pointer(EACH), 'intptr_t']),
  owner: user.func('uint32 __stdcall GetWindowThreadProcessId(intptr_t hwnd, _Out_ uint32 *pid)'),
  visible: user.func('bool __stdcall IsWindowVisible(intptr_t hwnd)'),
  small: user.func('bool __stdcall IsIconic(intptr_t hwnd)'),
  stuck: user.func('bool __stdcall IsHungAppWindow(intptr_t hwnd)'),
  rect: user.func('bool __stdcall GetWindowRect(intptr_t hwnd, _Out_ HubRect *r)'),
  frame: dwm.func('int32 __stdcall DwmGetWindowAttribute(intptr_t hwnd, uint32 what, _Out_ HubRect *r, uint32 size)'),
  cloak: dwm.func('DwmGetWindowAttribute', 'int32', ['intptr_t', 'uint32', koffi.out(koffi.pointer('uint32')), 'uint32']),
  front: user.func('intptr_t __stdcall GetForegroundWindow()'),
  bring: user.func('bool __stdcall SetForegroundWindow(intptr_t hwnd)'),
  style: user.func('int32 __stdcall GetWindowLongW(intptr_t hwnd, int32 what)'),
  restyle: user.func('int32 __stdcall SetWindowLongW(intptr_t hwnd, int32 what, int32 value)'),
  show: user.func('bool __stdcall ShowWindowAsync(intptr_t hwnd, int32 how)'),
  place: user.func('bool __stdcall SetWindowPos(intptr_t hwnd, intptr_t after, int32 x, int32 y, int32 w, int32 h, uint32 flags)'),
  zoomed: user.func('bool __stdcall IsZoomed(intptr_t hwnd)'),
  kind: user.func('int32 __stdcall GetClassNameW(intptr_t hwnd, _Out_ uint16 *text, int32 n)'),
  dc: user.func('intptr_t __stdcall GetDC(intptr_t hwnd)'),
  undc: user.func('int32 __stdcall ReleaseDC(intptr_t hwnd, intptr_t dc)'),
  print: user.func('bool __stdcall PrintWindow(intptr_t hwnd, intptr_t dc, uint32 flags)'),
  memdc: gdi.func('intptr_t __stdcall CreateCompatibleDC(intptr_t dc)'),
  bitmap: gdi.func('intptr_t __stdcall CreateCompatibleBitmap(intptr_t dc, int32 w, int32 h)'),
  select: gdi.func('intptr_t __stdcall SelectObject(intptr_t dc, intptr_t o)'),
  mode: gdi.func('int32 __stdcall SetStretchBltMode(intptr_t dc, int32 mode)'),
  shrink: gdi.func('bool __stdcall StretchBlt(intptr_t to, int32 x, int32 y, int32 w, int32 h, intptr_t from, int32 sx, int32 sy, int32 sw, int32 sh, uint32 op)'),
  bits: gdi.func('int32 __stdcall GetDIBits(intptr_t dc, intptr_t bmp, uint32 from, uint32 lines, _Out_ uint8 *out, _Inout_ uint8 *info, uint32 use)'),
  drop: gdi.func('bool __stdcall DeleteObject(intptr_t o)'),
  dropdc: gdi.func('bool __stdcall DeleteDC(intptr_t dc)'),
};

/** Every running program: pid -> { parent, exe }. */
function programs() {
  const all = new Map();
  const snap = f.snapshot(2, 0);
  if (Number(snap) === -1) return all;
  const e = { size: koffi.sizeof(ENTRY), usage: 0, pid: 0, heap: 0, module: 0, threads: 0, parent: 0, priority: 0, flags: 0, exe: '' };
  for (let ok = f.first(snap, e); ok; ok = f.next(snap, e)) all.set(e.pid, { parent: e.parent, exe: e.exe.toLowerCase() });
  f.close(snap);
  return all;
}

const className = (hwnd) => { const b = new Uint16Array(64); const n = f.kind(hwnd, b, 64); return String.fromCharCode(...b.subarray(0, n)); };

/** Proper on-screen windows of the given programs, biggest first. */
function windowsOf(pids) {
  const list = [];
  f.each((hwnd) => {
    const pid = [0];
    f.owner(hwnd, pid);
    if (!pids.has(pid[0]) || !f.visible(hwnd) || f.small(hwnd)) return true;
    const cloaked = [0];
    if (f.cloak(hwnd, 14, cloaked, 4) === 0 && cloaked[0]) return true;
    const r = {}, whole = {};
    if (!f.rect(hwnd, whole)) return true;
    if (f.frame(hwnd, 9, r, 16) !== 0) Object.assign(r, whole); // without the invisible resize border
    const w = r.right - r.left, h = r.bottom - r.top;
    if (w < 300 || h < 200 || className(hwnd) === 'ConsoleWindowClass') return true;
    list.push({ hwnd, pid: pid[0], x: r.left, y: r.top, w, h, fullW: whole.right - whole.left, fullH: whole.bottom - whole.top });
    return true;
  }, 0);
  return list.sort((a, b) => b.w * b.h - a.w * a.h);
}

const W = 96, H = 54;
/** A tiny picture of a window (BGRA, 96x54), even while something covers it. */
async function glimpse({ hwnd, fullW, fullH }) {
  if (f.stuck(hwnd)) return null; // still busy loading: asking it to draw would only make us wait too
  const screen = f.dc(0), big = f.memdc(screen), tiny = f.memdc(screen);
  const bigBmp = f.bitmap(screen, fullW, fullH), tinyBmp = f.bitmap(screen, W, H);
  const old1 = f.select(big, bigBmp), old2 = f.select(tiny, tinyBmp);
  try {
    // On another thread, because a loading game can take its time to answer.
    const ok = await new Promise((yes) => f.print.async(hwnd, big, 2, (err, r) => yes(!err && r)));
    if (!ok) return null;
    f.mode(tiny, 4);
    const top = fullH > 300 ? Math.min(40, Math.round(fullH * 0.05)) : 0; // leave out the title bar
    f.shrink(tiny, 0, 0, W, H, big, 10, top, fullW - 20, fullH - top - 10, 0x00CC0020);
    const info = Buffer.alloc(44), out = Buffer.alloc(W * H * 4);
    info.writeInt32LE(40, 0); info.writeInt32LE(W, 4); info.writeInt32LE(-H, 8); info.writeInt16LE(1, 12); info.writeInt16LE(32, 14);
    f.select(tiny, old2);
    return f.bits(tiny, tinyBmp, 0, H, out, info, 0) ? out : null;
  } finally {
    f.select(big, old1); f.select(tiny, old2);
    f.drop(bigBmp); f.drop(tinyBmp); f.dropdc(big); f.dropdc(tiny); f.undc(0, screen);
  }
}

/** How much is going on in a picture: { flat: share of the commonest colour, spread: light/dark spread, colours }. */
function measure(px) {
  const seen = new Map();
  let sum = 0, sq = 0;
  const n = px.length / 4;
  for (let i = 0; i < px.length; i += 4) {
    const b = px[i], g = px[i + 1], r = px[i + 2], l = 0.299 * r + 0.587 * g + 0.114 * b;
    sum += l; sq += l * l;
    const k = (r >> 3) << 10 | (g >> 3) << 5 | b >> 3;
    seen.set(k, (seen.get(k) || 0) + 1);
  }
  return { flat: Math.max(...seen.values()) / n, spread: Math.sqrt(Math.max(0, sq / n - (sum / n) ** 2)), colours: seen.size, light: sum / n };
}

/** Make sure the game, not the hub, gets the keyboard. */
const bringFront = (hwnd) => { if (f.front() !== hwnd) f.bring(hwnd); };

/** Does a window cover this whole screen area (in real pixels)? */
const fills = (w, r) => w.x <= r.x + 2 && w.y <= r.y + 2 && w.x + w.w >= r.x + r.width - 2 && w.y + w.h >= r.y + r.height - 2;

/** Makes a window full screen: takes its frame off and stretches it over the screen. */
async function fillScreen(hwnd, r) {
  if (f.zoomed(hwnd)) { f.show(hwnd, 9); await new Promise((ok) => setTimeout(ok, 250)); }
  const now = f.style(hwnd, -16);
  // On another thread, because the game has to answer.
  await new Promise((ok) => f.restyle.async(hwnd, -16, now & ~0x00C40000, ok)); // no title bar, no resize border
  await new Promise((ok) => f.place.async(hwnd, 0, r.x, r.y, r.width, r.height, 0x0030, ok));
}

module.exports = { programs, windowsOf, glimpse, measure, bringFront, fills, fillScreen, W, H };
