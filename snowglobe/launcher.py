"""Starting mft-tree from the game. The only module that creates processes.

The run is started without a window and publishes to a fresh live directory, which
`RunSource` follows as usual. Administrator rights (a UAC prompt) are asked for only when the
run needs them: the first scan of a volume, a refresh, or footprints (`--write`). Otherwise the
cached tree is used and the run starts as a normal process.

The game can't kill an elevated run, so every run gets `--parent-pid`: it ends by itself, cleanly,
once the game has exited.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from dataclasses import dataclass, field

TOOL = "mft-tree.exe"
CREATE_NO_WINDOW = 0x08000000
ERROR_CANCELLED = 1223
STILL_ACTIVE = 259

# Fallback when the tool can't be asked (it's missing): the menu still shows something sensible.
DEFAULT_ALGORITHMS = ["soma", "firefly"]


def find_mft_tree(explicit: str | None = None) -> str | None:
    """`--mft PATH`, else next to the frozen SnowGlobe.exe, else the dev build in ..\\MFT."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [explicit] if explicit else []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), TOOL))
    candidates.append(os.path.normpath(os.path.join(here, "..", "..", "MFT", "target", "release", TOOL)))
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def ntfs_drives() -> list[str]:
    """Letters ("C:") of mounted NTFS volumes."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    mask = k32.GetLogicalDrives()
    out = []
    for i in range(26):
        if not mask & (1 << i):
            continue
        letter = f"{chr(65 + i)}:"
        fs = ctypes.create_unicode_buffer(32)
        ok = k32.GetVolumeInformationW(ctypes.c_wchar_p(letter + "\\"), None, 0, None, None, None, fs, len(fs))
        if ok and fs.value == "NTFS":
            out.append(letter)
    return out


def algorithms(tool: str | None) -> list[str]:
    """Algorithm names from `mft-tree list --json` (so new algorithms appear without a game change)."""
    if tool:
        try:
            out = subprocess.run([tool, "list", "--json"], capture_output=True, timeout=10,
                                 creationflags=CREATE_NO_WINDOW, check=True).stdout
            names = [a["name"] for a in json.loads(out)["algorithms"]]
            if names:
                return names
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    return list(DEFAULT_ALGORITHMS)


@dataclass
class RunConfig:
    volume: str = "C:"
    algo: str = "soma"
    pop: int = 30
    epochs: int = 300
    pace_ms: int = 100
    rescan: bool = False
    footprints: bool = False   # --write: hidden ADS lines in visited files


@dataclass
class Paths:
    """Where one launch reads and writes; everything under the user's own folders."""

    tool: str
    data: str                  # %LOCALAPPDATA%\SnowGlobe
    live: str                  # this launch's live directory
    parent_pid: int = field(default_factory=os.getpid)

    def cache(self, volume: str) -> str:
        return os.path.join(self.data, "cache", volume.rstrip(":\\").upper() + ".cache")

    @property
    def console_log(self) -> str:
        return os.path.join(self.data, "last-run.log")

    def footprint_log(self, stamp: str) -> str:
        return os.path.join(self.data, "footprints", f"run-{stamp}.jsonl")


def needs_admin(cfg: RunConfig, cache_exists: bool) -> bool:
    return cfg.footprints or cfg.rescan or not cache_exists


def build_args(cfg: RunConfig, paths: Paths, stamp: str = "") -> list[str]:
    """The mft-tree command line (without the program) for one launch."""
    args = [
        "run", cfg.volume,
        "--cache", paths.cache(cfg.volume),
        "--live", paths.live,
        "--algo", cfg.algo,
        "--pop", str(cfg.pop),
        "--epochs", str(cfg.epochs),
        "--pace", str(cfg.pace_ms),
        "--parent-pid", str(paths.parent_pid),
        "--console-log", paths.console_log,
    ]
    if cfg.rescan:
        args.append("--rescan")
    if cfg.footprints:
        # The log is what `mft-tree clean` needs to remove the footprints again.
        args += ["--write", "--log", paths.footprint_log(stamp or time.strftime("%Y%m%d-%H%M%S"))]
    return args


# ---- elevated start (ShellExecuteExW "runas") ------------------------------------------------

class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


SEE_MASK_NOCLOSEPROCESS = 0x40
SEE_MASK_NOASYNC = 0x100
SW_HIDE = 0


class LaunchError(Exception):
    pass


class Child:
    """A started mft-tree process, elevated (a raw handle) or not (Popen)."""

    def __init__(self, popen: subprocess.Popen | None = None, handle: int | None = None):
        self._popen = popen
        self._handle = handle
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def exit_code(self) -> int | None:
        """None while running."""
        if self._popen is not None:
            return self._popen.poll()
        code = wintypes.DWORD()
        self._k32.GetExitCodeProcess(wintypes.HANDLE(self._handle), ctypes.byref(code))
        return None if code.value == STILL_ACTIVE else code.value

    def close(self) -> None:
        if self._handle:
            self._k32.CloseHandle(wintypes.HANDLE(self._handle))
            self._handle = None


def start(tool: str, args: list[str], elevated: bool) -> Child:
    if not elevated:
        return Child(popen=subprocess.Popen([tool, *args], creationflags=CREATE_NO_WINDOW,
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL))
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    info.lpVerb = "runas"
    info.lpFile = tool
    info.lpParameters = subprocess.list2cmdline(args)
    info.nShow = SW_HIDE
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        if err == ERROR_CANCELLED:
            raise LaunchError("Administrator rights were declined, so the disk can't be read.")
        raise LaunchError(f"Could not start mft-tree (Windows error {err}).")
    return Child(handle=info.hProcess)


# ---- one game session ------------------------------------------------------------------------

def default_data_dir() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "SnowGlobe")


def _pid_alive(pid: int) -> bool:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        return False
    try:
        return k32.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT
    finally:
        k32.CloseHandle(h)


class Launcher:
    """Owns the live directories of this game session and the current mft-tree process."""

    def __init__(self, tool: str | None, data_dir: str | None = None, live_root: str | None = None):
        self.tool = tool
        self.data = data_dir or default_data_dir()
        self.live_root = live_root or os.path.join(tempfile.gettempdir(), "SnowGlobe")
        self.session = os.path.join(self.live_root, f"live-{os.getpid()}")
        self.child: Child | None = None
        self.launches = 0
        self.elevated = False
        self._sweep_stale()

    def _sweep_stale(self) -> None:
        """Removes live directories left by game sessions that are no longer running."""
        if not os.path.isdir(self.live_root):
            return
        for name in os.listdir(self.live_root):
            if name.startswith("live-") and name[5:].isdigit() and not _pid_alive(int(name[5:])):
                shutil.rmtree(os.path.join(self.live_root, name), ignore_errors=True)

    def paths(self, live: str = "") -> Paths:
        return Paths(tool=self.tool or TOOL, data=self.data, live=live or self.session)

    def has_cache(self, volume: str) -> bool:
        return os.path.isfile(self.paths().cache(volume))

    def needs_admin(self, cfg: RunConfig) -> bool:
        return needs_admin(cfg, self.has_cache(cfg.volume))

    def launch(self, cfg: RunConfig) -> str:
        """Starts a run; returns the live directory to follow. Raises LaunchError."""
        if not self.tool:
            raise LaunchError(f"{TOOL} was not found. Keep it in the same folder as SnowGlobe.exe.")
        self.stop_tracking()
        self.launches += 1
        live = os.path.join(self.session, str(self.launches))
        shutil.rmtree(live, ignore_errors=True)  # a reused pid may have left an old run here
        os.makedirs(live, exist_ok=True)
        paths = self.paths(live)
        for d in (os.path.dirname(paths.cache(cfg.volume)), os.path.dirname(paths.footprint_log("x"))):
            os.makedirs(d, exist_ok=True)
        self.elevated = self.needs_admin(cfg)
        self.child = start(self.tool, build_args(cfg, paths), self.elevated)
        return live

    def status(self) -> int | None:
        """Exit code of the current run, or None while it runs (or if there is none)."""
        return None if self.child is None else self.child.exit_code()

    def log_tail(self, lines: int = 3) -> list[str]:
        try:
            with open(self.paths().console_log, encoding="utf-8", errors="replace") as f:
                return [ln.rstrip() for ln in f.readlines()[-lines:] if ln.strip()]
        except OSError:
            return []

    def stop_tracking(self) -> None:
        if self.child is not None:
            self.child.close()
            self.child = None

    def cleanup(self) -> None:
        """At exit: the run notices the game is gone and stops; its live files can go."""
        self.stop_tracking()
        shutil.rmtree(self.session, ignore_errors=True)
