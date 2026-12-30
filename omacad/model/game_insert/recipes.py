"""Trays that are kept by name, to make again or to start the next one from. One JSON file each."""
import json
from pathlib import Path
from typing import Dict, Optional

from omacad import applog
from omacad.model.game_insert import plan as P
from omacad.slicers import file_name


class Recipes:
    def __init__(self, folder):
        self.folder = Path(folder)

    def _files(self) -> Dict[str, Path]:
        out = {}
        for path in self.folder.glob("*.json"):
            try:
                out[str(json.loads(path.read_text(encoding="utf-8"))["recipe"])] = path
            except (OSError, ValueError, KeyError, TypeError) as exc:      # one that cannot be read does not hide the others
                applog.log("ERROR", f"Tray recipe {path.name} could not be read: {exc!r}")
        return out

    def names(self) -> list:
        return sorted(self._files(), key=str.casefold)

    def match(self, name: str) -> Optional[str]:
        """The recipe with this name, whatever its capital letters."""
        return next((n for n in self._files() if n.casefold() == name.strip().casefold()), None)

    def save(self, name: str, plan: dict):
        """Writes over the one with the same name."""
        name, files = name.strip(), self._files()
        path = files.get(self.match(name) or "")
        if path is None:
            stem, n = file_name(name)[:-4], 1
            path = self.folder / f"{stem}.json"
            while path.exists():
                n += 1
                path = self.folder / f"{stem} {n}.json"
        self.folder.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")                          # never half a file
        new.write_text(json.dumps({"recipe": name, "plan": plan}), encoding="utf-8")
        new.replace(path)

    def load(self, name: str) -> dict:
        plan = json.loads(self._files()[name].read_text(encoding="utf-8"))["plan"]
        plan = P.renew({**P.single_plan(), "version": 1, **plan})
        P.checks(plan)                                          # a broken one stops here, not in the window
        return plan

    def remove(self, name: str):
        self._files()[name].unlink()
