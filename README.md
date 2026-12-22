# Owen's Game Hub

One place to launch every game Owen and Jack have made.

- **Launch** starts the game. Games already on the computer are found by themselves, so nothing gets installed twice.
- **Install** shows up only for games that aren't on the computer. It downloads them from GitHub when you press it.
- Pick a game with the mouse, the arrow keys or a controller. Enter (or A) launches it.
- The **...** button on a game lets you change who made it, hide it, or show the hub where it is.

## Download

Get **Owens-Game-Hub-Setup-1.0.0.exe** from the [latest release](https://github.com/asherwin86/owens-game-hub/releases/latest) and open it. It's for Windows.
The installer isn't code-signed, so Windows may say "Windows protected your PC". Press **More info**, then **Run anyway**.

## Run it from the code

    npm install
    npm start

## Build the installer

    npm run dist

The installer lands in `dist`.

## Add a game

Add an entry to `src/main/catalog.js`, then put `<id>.webm`, `<id>-s.webm` and `<id>.webp` in `assets/previews`.
Screenshots go in `assets/shots` as `<id>-1.jpg`, `<id>-2.jpg` and so on. `npm test` tells you if anything is missing.

The little moving worlds are made in Blender: `tools/render_worlds.py` renders them and `tools/encode_worlds.py` turns them into videos.
The sounds and the icon are made with Python (`tools/make_sounds.py`, `tools/make_icon.py`).

## What some games need

- Traffic: Python with the add-ons in its `requirements.txt`
- Space City Racing: Unreal Engine 5
- Roblox games: Roblox
