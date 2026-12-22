'use strict';
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('curtain', {
  on: (fn) => ipcRenderer.on('curtain', (_e, data) => fn(data)),
  say: (what) => { if (['ready', 'done', 'skip'].includes(what)) ipcRenderer.send('curtain', what); },
});
