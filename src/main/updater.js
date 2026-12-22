'use strict';
// Keeps the hub itself up to date from its GitHub releases. New versions download quietly in the
// background and go in when the hub closes, or straight away when someone presses Restart.
const EVERY = 4 * 60 * 60 * 1000;

/**
 * `engine` is electron-updater's autoUpdater. Calls onChange({ step, version, percent, by }) where step is
 * 'idle' | 'checking' | 'latest' | 'downloading' | 'ready' | 'failed' and `by` is 'you' or 'itself'.
 */
function makeUpdater(engine, { onChange, isOn }) {
  let state = { step: 'idle' }, by = 'itself', timer = null;
  const go = (next) => { state = { ...next, by }; onChange(state); };

  engine.autoDownload = true;
  engine.autoInstallOnAppQuit = isOn();
  engine.allowDowngrade = false;
  engine.logger = null;
  engine.on('checking-for-update', () => go({ step: 'checking' }));
  engine.on('update-not-available', () => go({ step: 'latest' }));
  engine.on('update-available', (i) => go({ step: 'downloading', version: i.version, percent: 0 }));
  engine.on('download-progress', (p) => { const percent = Math.round(p.percent); if (percent !== state.percent) go({ step: 'downloading', version: state.version, percent }); });
  engine.on('update-downloaded', (i) => { engine.autoInstallOnAppQuit = isOn() || by === 'you'; go({ step: 'ready', version: i.version }); });
  engine.on('error', () => { if (state.step !== 'ready') go({ step: 'failed' }); });

  const check = async (who = 'itself') => {
    if (['checking', 'downloading', 'ready'].includes(state.step)) return state;
    by = who;
    try { await engine.checkForUpdates(); } catch { if (state.step !== 'failed') go({ step: 'failed' }); }
    return state;
  };
  const schedule = () => {
    clearInterval(timer);
    engine.autoInstallOnAppQuit = isOn();
    if (!isOn()) return;
    check();
    timer = setInterval(check, EVERY);
    timer.unref?.();
  };
  return {
    check, schedule, state: () => state,
    restart: () => { if (state.step === 'ready') engine.quitAndInstall(true, true); }, // quiet install, then open again
  };
}

module.exports = { makeUpdater };
