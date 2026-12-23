'use strict';
// Lets a game that comes with the hub keep its save in a file (saves.js).
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hub', {
  load: () => ipcRenderer.sendSync('save:load'),
  // last: the game is closing, so don't come back until it's written
  keep: (text, last) => (last ? ipcRenderer.sendSync('save:keep', String(text)) : ipcRenderer.send('save:keep', String(text))),
});
