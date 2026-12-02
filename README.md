# Snow Globe

A Christmas viewer for `mft-tree` live runs. Your disk becomes a snowy town at night:
- **Houses:** every file is a house. Its area grows with the file's size (√size by default,
  `mft-tree --weight`), and its colour comes from its district, i.e. the directory it belongs to.
- **Streets:** folders are the street map. Avenues run between the districts, streets between
  their subfolders, alleys between houses. Street lamps, centre lines, traffic and street
  signs with the folder names appear as you zoom in, and a Christmas tree stands on the town
  square.
- **Lights:** the swarm's individuals are Christmas lights driving along the streets from
  file to file, with fading garlands along their routes. Every route leaves tyre tracks in
  the snow, so the streets the swarm searched most get worn in. The current best individual
  wears a gold star.
- **Lit windows and chimneys:** every house the swarm visits lights up, warmer with every
  visit, and smoke rises from its chimney for a few seconds.
- **Weather and messages:** snow falls while the run is on. A stalled run brings a blizzard,
  and a finished run ends with *Merry Christmas!* and the swarm's gift, the best file it found.

It only reads the files `mft-tree run --live DIR` publishes (see
`..\MFT\docs\ipc-format.md`). It can't affect the run, and it doesn't need admin rights.

## Setup

```powershell
.\setup.ps1      # creates .venv, installs numpy + arcade into it, links ..\MFT\viewer\mftview.py
```

Nothing is installed outside `.venv`. `mftview` (the format reader) is used straight from the
MFT repo through a `.pth` file, not copied.

## Run

**As a game (default):** the start screen picks a disk (default `C:`) and options, and the
game starts `mft-tree` itself.

```powershell
.\.venv\Scripts\python -m snowglobe                 # dev; uses ..\MFT\target\release\mft-tree.exe
.\.venv\Scripts\python -m snowglobe --mft D:\x\mft-tree.exe
```

- **When Windows asks for admin (UAC):** only for the first scan of a disk, "Rescan the disk",
  or Footprints (`--write`). The scan is cached in `%LOCALAPPDATA%\SnowGlobe\cache\`, so later
  runs start as a normal process and don't ask.
- **What the game passes to the run:** `--parent-pid`, so the run ends by itself (cleanly)
  when the game closes, and `--console-log %LOCALAPPDATA%\SnowGlobe\last-run.log`. If the run
  fails, the start screen shows the end of that log.
- **N** after a run returns to the start screen.

**Watching runs started elsewhere:** give a live directory (or `--no-launch` for
`%TEMP%\mftlive`), and there's no start screen:

```powershell
# terminal 1 — the run (elevated, or with --cache from an earlier elevated scan)
..\MFT\target\release\mft-tree.exe run T: --live $env:TEMP\mftlive --pace 50 --epochs 400

# terminal 2 — the viewer, as a normal user
.\.venv\Scripts\python -m snowglobe --no-launch     # watches %TEMP%\mftlive
.\.venv\Scripts\python -m snowglobe D:\some\livedir --speed 40 --fullscreen
```

The viewer can be started before, during or after a run, and it switches to a new run by
itself.
- **Before:** it waits for Santa's sleigh.
- **During:** it catches up.
- **After:** it replays the last 256 epochs, which is what the ring keeps.

`--pace MS` on the run (each epoch takes at least MS ms) and `--speed EPS` on the viewer
(epochs shown per second, default 20) control how fast the show goes. A run without `--pace`
finishes in about a second, and the viewer then plays back the epochs it kept.

**No admin needed after the first scan:** an elevated `mft-tree scan C: --cache c.cache` once.
After that, `mft-tree run C: --cache c.cache --live …` runs as a normal user, as long as you
don't use `--write`.

### Controls

| Input | Action |
|---|---|
| mouse wheel | zoom at the cursor |
| left drag | pan |
| hover | name, size and path of the house or district |
| click a light | follow it (Esc stops following) |
| `↑↓` `←→` `Enter`, click | start screen: choose, change, start |
| `N` | new run (start screen), after a run has finished |
| `T` | trails on/off |
| `H` | info panel on/off |
| `F` | fullscreen |
| `R` | reset view |
| `Esc` | stop following / quit |

### Options

| Option | Default | |
|---|---|---|
| `LIVE_DIR` | none (game mode) | watch this directory (given to `--live`) instead of starting runs |
| `--no-launch` | | watch `%TEMP%\mftlive` |
| `--mft EXE` | next to SnowGlobe.exe, else `..\MFT\target\release` | the `mft-tree.exe` to start |
| `--speed EPS` | 20 | epochs shown per second |
| `--size WxH` | 1280x800 | window size |
| `--fullscreen` | | |
| `--zoom Z`, `--follow ID` | 1, none | initial zoom (relative to the whole town) and light to follow |
| `--screenshot PNG --frames N` | | render N frames offscreen, save a screenshot, exit (prints FPS) |

## How it's built

```
snowglobe/
  launcher.py  the only process code: finds mft-tree.exe, builds its command line, starts it
               elevated (ShellExecuteEx "runas") only when needed, tracks its exit code
  start.py     start screen (Menu rows -> RunConfig)
  session.py   launch mode as a Layer: start screen -> launch -> follow -> errors back to the menu
  source.py    RunSource: the only IPC code. Follows DIR/current, reads epochs via mftview,
               releases them at --speed (playback queue), tracks waiting/running/stalled/finished
  layers.py    Layer protocol (on_run, update, draw_background, draw_world, draw_screen) + View
  app.py       window, cameras, input; walks an ordered list of layers in every phase
  roads.py     the street map, no drawing: inset rectangles (roads = gaps between siblings,
               narrower with depth, counted from the district depth), road centre lines,
               the town square, and Router (routes out of a house, up the folder tree's
               streets, across, and down to the target)
  town.py      all houses and road surfaces in ONE instanced draw call (numpy columns ->
               GPU buffers); CityLayer builds the street map per run
  shaders/     town.*: cushion shading, snow caps, lit windows, snowy roads;
               segments.*: instanced line segments (centre lines, tracks, garlands)
  segments.py  SegmentBatch: fixed or ring-buffer segment sets, one draw call each
  city.py      one layer each: markings, tracks, lamps, traffic, smoke, tree, street signs
  glow.py      shared textures, star shape, the "typical houses" size rule
  palette.py   Christmas palette; districts = first depth with >= 4 sizeable directories
  swarm.py     lights (additive glow over a dark halo) driving their routes, garlands, gold star.
               Sizes are in "typical houses" of the loaded disk (WORLD / sqrt(files)), so they
               zoom with the town; clamped to a pixel range (lights 18-90 px, trails 1-6 px)
  visits.py    visit counts -> window lights
  effects.py   night sky, snow bank, snowfall (density by run state), banners
  hud.py       info panel and hover tooltip
  picking.py   point -> file, the same descent as mft-tree's TreemapSpace::locate
```

**Adding an effect:** write a `Layer` subclass and add it to the list in `app.py`. Nothing else
changes.

On a full system drive (1.38 M files, 92 MB layout) it renders at about 100 FPS with the whole city (measured offscreen). Sub-pixel
houses produce no fragments, so no culling code is needed.

## Build the release

```powershell
.\build.ps1           # -> ..\dist\SnowGlobe-<version>\ and ..\dist\SnowGlobe-<version>.zip
```

1. Builds `..\MFT` in release mode (static C runtime) and checks from its import table that
   `mft-tree.exe` doesn't need `VCRUNTIME140.dll`.
2. Installs PyInstaller into `.venv` (`requirements-build.txt`).
3. Builds `SnowGlobe.exe`: PyInstaller one-file, no UPX, no console, with an icon and version
   info. Shaders, `assets\` and `mftview` are bundled.
4. Copies both exes and `packaging\README.txt` (the end-user guide: SmartScreen, UAC,
   footprints, where data lives) into the release folder and zips it.

The two exes stay separate files on purpose. A game that unpacks an exe to `%TEMP%` and runs it
elevated looks like malware to antivirus.

`.\build.ps1 -Nuitka` builds the game with Nuitka instead. It's the fallback if antivirus flags
the PyInstaller build. It is slower to build, and hasn't been needed or tried yet.

`tools\make_icon.py` draws `assets\snowglobe.ico` and copies it to `..\MFT\assets\`.

## Tests

```powershell
.\.venv\Scripts\python -m unittest discover -s tests
```

Window-free tests:
- the run source: state machine, playback rate, run switching, the backlog cap, out-of-range
  records;
- picking, the palette and visit counting;
- the street map: houses inside their folders with room for roads, road segments, routes
  that only run along streets, lights that finish their route;
- the launcher: command lines accepted by `mft-tree`, when admin is needed, tool discovery,
  drives, a failing run's exit code and log, stale-session cleanup;
- the start menu's config mapping. They use files from
`mft-tree ipc-selftest`, so they need neither admin nor a volume.
