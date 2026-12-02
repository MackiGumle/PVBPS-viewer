SNOW GLOBE
==========

Your disk becomes a snowy town at night: every file is a house, every folder a district.
A swarm of Christmas lights (a bio-inspired optimisation algorithm) flies through the town
looking for the biggest files.

The two programs
----------------
  SnowGlobe.exe   the game. Start this one.
  mft-tree.exe    the disk scanner the game uses. Keep both files in the same folder.
                  You can also double-click it alone for a text menu (scan a disk, run a swarm).

Nothing to install. Windows 10/11, NTFS disks.

How to play
-----------
1. Double-click SnowGlobe.exe.
2. Pick a disk (C: by default) and press Start (or Enter).
3. Watch. Mouse wheel zooms, dragging moves the view, clicking a light follows it,
   hovering a house shows the file. Keys: T trails, H info panel, F fullscreen,
   R reset view, N new run (after one has finished), Esc quit.

Messages from Windows you may see
---------------------------------
* "Windows protected your PC" (SmartScreen) on the first start of a downloaded copy.
  These programs are not code-signed (that costs money), so Windows doesn't know them yet.
  Click "More info", then "Run anyway". Or: right-click the .exe, Properties,
  tick "Unblock", OK.

* "Do you want to allow this app to make changes to your device?" (UAC) when you press Start.
  The scanner reads the disk's file table (the MFT) directly, which needs administrator
  rights. It only READS the disk. The game asks only when needed: the first scan of a disk,
  "Rescan the disk", or Footprints. Later runs reuse the saved scan and don't ask.
  Saying "No" is fine: nothing happens, and the game tells you why.

Footprints (off by default)
---------------------------
With Footprints on, every file a light visits gets one short line appended to a hidden
"alternate data stream" named :swarm (a hash of the file's name and size). The file's
contents and dates do not change. To remove the footprints of a run again, open a terminal
in this folder and run:

    mft-tree.exe clean --log "%LOCALAPPDATA%\SnowGlobe\footprints\run-<date>.jsonl" --write

Antivirus or "Controlled folder access" may block writing into protected folders
(Documents, Desktop, ...); those files are then simply skipped.

Where the game keeps things
---------------------------
  %LOCALAPPDATA%\SnowGlobe\cache\         saved disk scans (one file per disk; delete freely)
  %LOCALAPPDATA%\SnowGlobe\last-run.log   output of the last scanner run (for problems)
  %LOCALAPPDATA%\SnowGlobe\footprints\    logs of runs with Footprints on (needed to clean up)
  %TEMP%\SnowGlobe\                       live data while the game runs (removed automatically)

Uninstall: delete the two .exe files and %LOCALAPPDATA%\SnowGlobe.
