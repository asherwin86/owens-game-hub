# Owen's Game Hub

One place to launch every game Owen and Jack have made.

**[Play five of them in your browser](https://asherwin86.github.io/owens-game-hub/)**, with nothing to install.

- **Launch** starts the game. Games already on the computer are found by themselves, so nothing gets installed twice.
- The menu flies apart while the game loads, then its little world opens up into the real game. The hub waits until the game has a proper picture in its window, however long that takes.
- Settings can make every game full screen once it has loaded.
- **Install** shows up only for games that aren't on the computer. It downloads them from GitHub when you press it.
- Pick a game with the mouse, the arrow keys or a controller. Enter (or A) launches it.
- The **...** button on a game lets you change who made it, hide it, or show the hub where it is.

**Cleared to Land**, the flying game, comes with the hub.

## Download

Get **Owens-Game-Hub-Setup** from the [latest release](https://github.com/asherwin86/owens-game-hub/releases/latest) and open it. It's for Windows.
The installer isn't code-signed, so Windows may say "Windows protected your PC". Press **More info**, then **Run anyway**.
After that the hub keeps itself up to date. You can turn that off in Settings.

## Run it from the code

    npm install
    npm start

## Build the installer

    npm run dist

The installer lands in `dist`.

## Release a new version

1. Raise `version` in `package.json`, then run `npm test` and `npm run dist`.
2. Make a GitHub release called `v<version>` and attach three files from `dist`: the `Setup` exe, its `.blockmap`, and `latest.yml`.

Hubs that are already installed find it by themselves. The `game-downloads` release holds zips for games that don't have a download of their own, so leave that one there and never mark it as the latest.

## Add a game

Add an entry to `src/main/catalog.js`, then put `<id>.webm`, `<id>-s.webm` and `<id>.webp` in `assets/previews`.
A game that comes with the hub goes in `assets/games/<id>`, with `inside` in its entry instead of `find` and `get`.
Cleared to Land is one: build it in its own folder, then `node tools/add_inside.js cleared-to-land <its dist folder>` copies it in. Its save is kept in `%APPDATA%\Owen's Game Hub\saves` as well as in the game's own window (`src/main/saves.js`).
Screenshots go in `assets/shots` as `<id>-1.jpg`, `<id>-2.jpg` and so on. `npm test` tells you if anything is missing.

The little moving worlds are made in Blender: `tools/render_worlds.py` renders them and `tools/encode_worlds.py` turns them into videos.
The sounds and the icon are made with Python (`tools/make_sounds.py`, `tools/make_icon.py`).

## The web page

`node tools/build_site.js sky-hop-party=<its Unity web build>` builds the "Play now" page into `dist/site` from the same list of games. Leave the Unity build out to keep the copy that's already online. `site/unity.html` is the loading screen Unity games get. The page's look is in `site`. What's online is the `gh-pages` branch.

## The hub in Little Games OS

`node tools/make_lga.js` makes `Owen's Game Hub.lga`, the hub as an app for Little Games OS with the games that run on a web page. It uses the same page as the Windows hub (`src/ui`), and `src/os/hub.js` does what Windows would do.

## What some games need

- Low Orbit and Loose Cable: a 64-bit Windows PC with DirectX 12. Ray tracing needs a card that can do it, like an NVIDIA RTX or a newer AMD one, and can be switched off in each game's Options
- Traffic: nothing if you got it from the hub. The plain code needs Python with the add-ons in its `requirements.txt`
- Roblox games: a Roblox account. They open in the Roblox app if it's installed, and in the web browser if it isn't
