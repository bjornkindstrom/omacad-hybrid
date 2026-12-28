"""The coding agents on this computer (Claude Code, Codex CLI ...): find them and open one in a terminal with a first
message. On Windows that takes its own search and its own console, see `find` and `_open_console`."""
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import List, Optional

from omacad import applog

AUTO = "omarchy"        # the saved default: Omarchy's own agent where there is one, else the first agent found
# program: (name, what stands before the message on its command line)
AGENTS = {
    "claude": ("Claude Code", ["--permission-mode", "auto", "--"]),
    "codex": ("Codex CLI", ["--approve-for-me", "--"]),
    "gemini": ("Gemini CLI", ["--yolo", "--prompt-interactive"]),
    "agy": ("Antigravity (agy)", ["-i"]),
    "cursor-agent": ("Cursor Agent", []),
    "opencode": ("OpenCode", ["--prompt"]),
}
FIRST = ("agy", *(k for k in AGENTS if k != "agy"))        # the order AUTO tries them in
TERMINALS = ("xdg-terminal-exec", "foot", "kitty")


def _windows() -> bool:
    return sys.platform == "win32"


def _windows_folders() -> List[str]:
    """Where installers put agents. A program started before the installation does not have them in its PATH."""
    home, env = Path.home(), os.environ
    roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
    return [str(p) for p in (home / ".local" / "bin", roaming / "npm", local / "Microsoft" / "WinGet" / "Links",
                             home / "scoop" / "shims", home / ".bun" / "bin", local / "Volta" / "bin",
                             Path(env.get("ProgramFiles") or r"C:\Program Files") / "nodejs")]


def find(program: str) -> Optional[str]:
    """The full path of an agent, or None. npm installs agents on Windows as `codex.cmd` beside a Unix script called
    `codex`, so only files Windows can run count."""
    if not _windows():
        return shutil.which(program)
    path = os.pathsep.join([os.environ.get("PATH", ""), *_windows_folders()])
    return next((hit for ext in (".exe", ".cmd", ".bat") if (hit := shutil.which(program + ext, path=path))), None)


def installed() -> List[str]:
    return [key for key in FIRST if find(key)]


def available_agents() -> list:
    """(key, name) of what can be chosen, the automatic choice first."""
    found = installed()
    if shutil.which("omarchy"):
        auto = "Omarchy default agent"
    else:
        auto = f"Automatic ({AGENTS[found[0]][0]})" if found else "Automatic (none found)"
    return [(AUTO, auto)] + [(key, name) for key, (name, _) in AGENTS.items() if key in found]


def command(text: str, choice: Optional[str] = None) -> Optional[list]:
    """The command that opens the chosen agent with `text` as its first message, or None if none is found."""
    if choice is None:
        from omacad.ui.settings import get_settings
        choice = get_settings().get("ai_agent", AUTO)
    if choice not in AGENTS or not find(choice):
        if shutil.which("omarchy"):
            return ["omarchy", "agent", "prompt", text]
        choice = next(iter(installed()), None)
        if choice is None:
            return None
    before = AGENTS[choice][1]
    if _windows():
        return [find(choice), *before, text]
    term = next((t for name in TERMINALS if (t := shutil.which(name))), None)
    return ([term, "--"] if term else []) + [choice, *before, text]


def console_line(cmd: list) -> str:
    """A Windows command line that runs `cmd` in cmd.exe and keeps the window afterwards, so that an error can be read.
    Everything is quoted: folder names may hold spaces and &. cmd.exe takes off the outermost pair of quotes."""
    return 'cmd.exe /d /k "' + " ".join('"' + str(part).replace('"', "'") + '"' for part in cmd) + '"'


def clean_env() -> dict:
    """The environment without what the one-file exe put there for itself: its unpacked folder is gone when it closes."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k != "_MEIPASS2"}
    unpacked = getattr(sys, "_MEIPASS", None)
    if unpacked:
        env = {k: v for k, v in env.items() if k.upper() == "PATH" or unpacked.lower() not in v.lower()}
    folders = [p for p in os.environ.get("PATH", "").split(os.pathsep)
               if p and not (unpacked and p.lower().startswith(unpacked.lower()))]
    key = next((k for k in env if k.upper() == "PATH"), "PATH")
    env[key] = os.pathsep.join(folders + [p for p in _windows_folders() if p not in folders])
    return env


@contextmanager
def _own_dll_folder_hidden():
    """PyInstaller's exe looks for DLLs in its unpacked folder first, and programs it starts inherit that."""
    unpacked = getattr(sys, "_MEIPASS", None)
    if not unpacked:
        yield
        return
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetDllDirectoryW(unpacked)


def _open_console(cmd: list, cwd: Path) -> None:
    """The app has no console on Windows, so the agent gets a new one (Windows Terminal where that is the default)."""
    with _own_dll_folder_hidden():
        subprocess.Popen(console_line(cmd), cwd=str(cwd), env=clean_env(), creationflags=subprocess.CREATE_NEW_CONSOLE)


def launch(text: str, cwd: Path, choice: Optional[str] = None) -> bool:
    """Opens the chosen agent in `cwd` with `text` as its first message. False when there is none or it cannot start."""
    cmd = command(text, choice)
    if cmd is None:
        applog.log("agent", "no AI agent found")
        return False
    try:
        if _windows():
            _open_console(cmd, cwd)
        else:
            subprocess.Popen(cmd, cwd=str(cwd), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        applog.log("agent", f"{cmd[0]} could not be started: {e}")
        return False
    applog.log("agent", f"{cmd[0]} opened in {cwd}")
    return True


def selftest_windows() -> None:
    """Starts a stand-in agent installed the way npm does it, from a folder with a space, å and &, and waits for what it
    was told. Part of `Omacad.exe --selftest`."""
    import tempfile
    import time
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp) / "Omacad å & co"
        folder.mkdir()
        (folder / "codex").write_text("#!/bin/sh\n")
        (folder / "codex.cmd").write_bytes(b'@echo off\r\n> "%~dp0got.tmp" echo %*\r\nren "%~dp0got.tmp" got.txt\r\nexit\r\n')
        before = os.environ.get("PATH", "")
        os.environ["PATH"] = str(folder) + os.pathsep + before
        try:
            assert launch(f"Read {folder}\\PROMPT.md and follow it.", folder, "codex"), "the AI agent did not start"
        finally:
            os.environ["PATH"] = before
        end = time.time() + 30
        while not (folder / "got.txt").exists() and time.time() < end:
            time.sleep(0.2)
        assert (folder / "got.txt").exists(), "the AI agent's console did not run it"
        got = (folder / "got.txt").read_bytes()
        assert b"--approve-for-me" in got and b"& co\\PROMPT.md and follow it." in got, f"the AI agent was told {got!r}"
