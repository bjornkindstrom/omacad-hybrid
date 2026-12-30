"""Games, single trays, and tokens' own shapes, that are kept by name to be used again. One JSON file each."""
import json
from pathlib import Path
from typing import Dict, Optional

from omacad import applog
from omacad.model.game_insert import plan as P
from omacad.model.game_insert import tokens
from omacad.slicers import file_name


class Kept:
    """A folder of files {NAME: what it is called, WHAT: what is kept}."""
    NAME = WHAT = ""

    def __init__(self, folder):
        self.folder = Path(folder)

    def _files(self) -> Dict[str, Path]:
        out = {}
        for path in self.folder.glob("*.json"):
            try:
                out[str(json.loads(path.read_text(encoding="utf-8"))[self.NAME])] = path
            except (OSError, ValueError, KeyError, TypeError) as exc:      # one that cannot be read does not hide the others
                applog.log("ERROR", f"Saved {self.NAME} {path.name} could not be read: {exc!r}")
        return out

    def names(self) -> list:
        return sorted(self._files(), key=str.casefold)

    def match(self, name: str) -> Optional[str]:
        """The one with this name, whatever its capital letters."""
        return next((n for n in self._files() if n.casefold() == name.strip().casefold()), None)

    def free_name(self, name: str) -> str:
        """The name itself, or with a number when it is taken."""
        return next(n for n in (name, *(f"{name} {i}" for i in range(2, 10000))) if self.match(n) is None)

    def save(self, name: str, what: dict):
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
        new.write_text(json.dumps({self.NAME: name, self.WHAT: what}), encoding="utf-8")
        new.replace(path)

    def load(self, name: str) -> dict:
        return json.loads(self._files()[name].read_text(encoding="utf-8"))[self.WHAT]

    def remove(self, name: str):
        self._files()[name].unlink()


class Recipes(Kept):
    """Single trays."""
    NAME, WHAT = "recipe", "plan"
    empty = staticmethod(P.single_plan)

    def load(self, name: str) -> dict:
        plan = P.renew({**self.empty(), "version": 1, **super().load(name)})
        P.checks(plan)                                          # a broken one stops here, not in the window
        return plan


class Games(Recipes):
    """Whole games."""
    empty = staticmethod(P.default_plan)


class Shapes(Kept):
    """Tokens' own shapes: {"outline", "handles", "w", "play"}, as in a token's cell."""
    NAME, WHAT = "shape", "token"

    def load(self, name: str) -> dict:
        got = super().load(name)
        outline = [[float(x), float(y)] for x, y in got["outline"]]
        cell = {**P.new_cell("stack", shape="own", w=float(got["w"])), "outline": outline, "play": float(got["play"])}
        w, d = (v + P.play_of(cell) for v in P.content_size(cell)[:2])
        if min(w, d) <= 0 or tokens.hold(tokens.form_of(cell), w, d, P.play_of(cell)).is_empty():
            raise ValueError("there is no outline in it")
        handles = got.get("handles")
        return {"outline": outline, "handles": handles, "w": cell["w"], "play": cell["play"]}
