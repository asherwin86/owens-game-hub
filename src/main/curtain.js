'use strict';
// The scene that covers the screen while a game loads, then opens up into the game.
// It never takes the keyboard: some full-screen games minimise themselves if anything does.
const { BrowserWindow, screen, ipcMain } = require('electron');
const path = require('path');

const nap = (ms) => new Promise((r) => setTimeout(r, ms));
const within = (r, box) => {
  const x = Math.max(r.x, box.x), y = Math.max(r.y, box.y);
  const w = Math.min(r.x + r.width, box.x + box.width) - x, h = Math.min(r.y + r.height, box.y + box.height) - y;
  return w > 200 && h > 150 ? { x: x - box.x, y: y - box.y, w, h } : null;
};

async function openCurtain(hub, scene, { onSkip }) {
  let box = screen.getDisplayMatching(hub.getBounds()).bounds;
  const win = new BrowserWindow({
    ...box, show: false, frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false, roundedCorners: false, thickFrame: false,
    resizable: false, movable: false, minimizable: false, maximizable: false, focusable: false, skipTaskbar: true, alwaysOnTop: true, enableLargerThanScreen: true,
    title: 'Loading', webPreferences: { preload: path.join(__dirname, 'curtain-preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: false },
  });
  win.setBounds(box); // again, for screens with their own scaling
  win.setAlwaysOnTop(true, 'screen-saver');
  win.setOpacity(0.996); // counts as see-through, so games built on Chromium keep drawing behind it instead of pausing
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());

  const waiting = {};
  const heard = (what, ms) => Promise.race([new Promise((r) => { waiting[what] = r; }), nap(ms)]);
  const listen = (e, what) => {
    if (win.isDestroyed() || e.sender !== win.webContents) return;
    if (what === 'skip') onSkip(); else waiting[what]?.();
  };
  ipcMain.on('curtain', listen);
  win.once('closed', () => ipcMain.off('curtain', listen));
  const tell = (step, data) => { if (!win.isDestroyed()) win.webContents.send('curtain', { step, ...data }); };

  const from = within(hub.getContentBounds(), box) || { x: 0, y: 0, w: box.width, h: box.height };
  const ready = heard('ready', 2500);
  win.loadFile(path.join(__dirname, '../ui/curtain.html'));
  win.webContents.once('did-finish-load', () => tell('set', { scene, from }));
  await ready;
  if (!win.isDestroyed()) win.showInactive(); // still empty, so Windows' own fade-in is over before the scene starts

  const last = async (step, data, ms) => { const d = heard('done', ms); tell(step, data); await d; if (!win.isDestroyed()) win.destroy(); };
  return {
    grow: () => tell('grow'),
    /** Full-screen games like to jump in front; keep the scene on top until the game is ready. */
    top: () => { if (!win.isDestroyed()) win.moveTop(); },
    /** Goes to whichever screen the game opened on. */
    screen: () => screen.dipToScreenRect(null, box), // in real pixels
    follow: (w) => {
      const there = screen.getDisplayMatching(screen.screenToDipRect(null, { x: w.x, y: w.y, width: w.w, height: w.h })).bounds;
      if (win.isDestroyed() || (there.x === box.x && there.y === box.y)) return false;
      box = there;
      win.setBounds(box);
      win.setBounds(box); // the first call can use the old screen's scaling
      tell('moved');
      return true;
    },
    /** Opens up into the game's window (given in real pixels), or just fades if there isn't one here. */
    reveal: (w) => {
      const r = w && within(screen.screenToDipRect(null, { x: w.x, y: w.y, width: w.w, height: w.h }), box);
      if (!win.isDestroyed()) win.setIgnoreMouseEvents(true);
      return last('reveal', { to: r }, 3000);
    },
    /** Back into the hub, when a game couldn't start. */
    shrink: () => last('shrink', {}, 2000),
    destroy: () => { if (!win.isDestroyed()) win.destroy(); },
  };
}

module.exports = { openCurtain, within };
