"""File > Open in Slicer: finds the slicers on this computer and opens a 3MF in one of them."""
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Mapping, Optional

# name -> (programs on PATH, words in a .desktop file's name, Flatpak app, Windows folders/programs, macOS app)
KNOWN = {
    "Bambu Studio": (("bambu-studio", "BambuStudio"), ("bambustudio", "bambu-studio"), "com.bambulab.BambuStudio",
                     ("Bambu Studio/bambu-studio.exe",), "BambuStudio.app"),
    "OrcaSlicer": (("orca-slicer", "OrcaSlicer"), ("orcaslicer", "orca-slicer"), "io.github.softfever.OrcaSlicer",
                   ("OrcaSlicer/orca-slicer.exe",), "OrcaSlicer.app"),
    "PrusaSlicer": (("prusa-slicer", "PrusaSlicer"), ("prusaslicer", "prusa-slicer"), "com.prusa3d.PrusaSlicer",
                    ("Prusa3D/PrusaSlicer/prusa-slicer.exe",), "PrusaSlicer.app"),
}


def desktop_command(path: Path) -> Optional[List[str]]:
    """The command of a .desktop file without its %U/%f placeholders. The user's own copy may carry settings the
    program needs on this machine (graphics card, cursor theme), so it goes before the bare program."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    main = text.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
    found = re.search(r"^Exec\s*=\s*(.+)$", main, re.MULTILINE)
    if not found:
        return None
    try:
        words = [w for w in shlex.split(found.group(1)) if not re.fullmatch(r"%[a-zA-Z]|@@u?", w)]
    except ValueError:
        return None
    return words or None


def _linux(names, words, flatpak, env, which) -> Optional[List[str]]:
    home = Path(env.get("HOME") or Path.home())
    data = [Path(env.get("XDG_DATA_HOME") or home / ".local/share")]
    data += [home / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    data += [Path(p) for p in (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]
    for folder in data:
        try:
            entries = sorted((folder / "applications").glob("*.desktop"))
        except OSError:
            continue
        for entry in entries:
            if entry.stem.lower() in words or entry.stem == flatpak:
                command = desktop_command(entry)
                program = next((w for w in command or [] if "=" not in w and w != "env"), None)
                if program and which(program):
                    return command
    return next(([which(n)] for n in names if which(n)), None)


def find_slicers(env: Optional[Mapping[str, str]] = None, platform: Optional[str] = None, which=shutil.which
                 ) -> Dict[str, List[str]]:
    """{slicer: command to start it with} for the ones installed here."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    found = {}
    for name, (names, words, flatpak, windows, mac) in KNOWN.items():
        command = None
        if platform == "win32":
            roots = [env.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
            paths = [Path(r) / sub for r in roots if r for sub in windows]
            command = next(([str(p)] for p in paths if p.is_file()), None)
        elif platform == "darwin":
            command = ["open", "-a", mac] if (Path("/Applications") / mac).exists() else None
        else:
            command = _linux(names, words, flatpak, env, which)
        if command:
            found[name] = command
    return found


def clean_env(env: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """The environment for another program: a built Omacad points the library path at its own unpacked files."""
    env = dict(os.environ if env is None else env)
    if getattr(sys, "frozen", False):
        for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            original = env.pop(key + "_ORIG", None)
            env.pop(key, None)
            if original:
                env[key] = original
    return env


def open_file(command: List[str], path: Path) -> None:
    """Starts the slicer on `path` and leaves it running on its own (OSError when it cannot start)."""
    subprocess.Popen([*command, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=clean_env())


def file_name(name: str) -> str:
    """A 3MF file name that every system accepts, from a design's or a body's name."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")
    return f"{stem[:80] or 'model'}.3mf"
