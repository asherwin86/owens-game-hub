'use strict';
const { contextBridge, ipcRenderer } = require('electron');

const CALLS = ['state', 'launch', 'rescan', 'remember', 'set', 'maker', 'hide', 'locate', 'openFolder', 'addFolder', 'removeFolder',
  'gamesDir', 'python', 'addons', 'installInfo', 'install', 'cancelInstall', 'resetStats', 'ink', 'quit', 'checkUpdate', 'restartUpdate', 'getRoblox'];
const EVENTS = ['state', 'progress', 'ended', 'update', 'covered', 'taskbar'];

const hub = Object.fromEntries(CALLS.map((c) => [c, (...args) => ipcRenderer.invoke(c, ...args)]));
hub.on = (name, fn) => { if (EVENTS.includes(name)) ipcRenderer.on(name, (_e, data) => fn(data)); };
contextBridge.exposeInMainWorld('hub', hub);
