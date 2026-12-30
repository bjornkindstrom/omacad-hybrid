"""The steps of a script's own window (`GUIDE`): which there are, and which matter with the values as they are."""

import ast
import re
import shutil
import time
from pathlib import Path

HINT_FROM = 5               # parameters from which a script is easier to use with a guide


def applies(condition: dict, values: dict) -> bool:
    return all(values.get(name) in wanted for name, wanted in condition.items())


def _step(title, params, more=(), text="") -> dict:
    return {"title": title, "text": text, "params": list(params), "more": list(more), "picture": None, "when": {}, "only": {}, "view_from": None}


def steps_of(info) -> list:
    """The script's GUIDE, and a last step for parameters it forgot. Without GUIDE the setting buttons (`GROUPS`) are the
    steps; [] when there are not enough of them to be a guide."""
    names = [p.name for p in info.params]
    if info.guide:
        used = {n for step in info.guide for n in step["params"] + step["more"]}
        left = [n for n in names if n not in used]
        return info.guide + ([_step("Other settings", (), left)] if left else [])
    if len(info.groups) < 2:
        return []
    used = {n for g in info.groups for n in g["params"]}
    top = [n for n in names if n not in used]
    return ([_step("The most important", top)] if top else []) + [_step(g["label"], g["params"]) for g in info.groups]


def told(info) -> str:
    """The line about it in the check report, which the AI that wrote the script reads."""
    if info.guide:
        used = {n for step in info.guide for n in step["params"] + step["more"]}
        left = [p.name for p in info.params if p.name not in used]
        line = f"Guide: {len(info.guide)} steps ({', '.join(s['title'] for s in info.guide)})"
        return line + (f"\n  hint: in no step of GUIDE, so hard to find: {', '.join(left)}" if left else "")
    if len(info.params) >= HINT_FROM:
        return f"Guide: none\n  hint: {len(info.params)} parameters are easier to fill in step by step; see GUIDE in the scripting guide."
    return "Guide: none (few parameters: not needed)"


# ---- an older script gets a guide ----------------------------------------------------------------------------------------
TOGETHER = 6                # settings in a step when nothing says which belong together


def suggested(info) -> list:
    """Steps for a script without GUIDE: its setting buttons, else its Easy settings first, else a few at a time."""
    steps = [{"title": s["title"], "params": s["params"]} for s in steps_of(info)]
    if steps:
        return steps
    names = [p.name for p in info.params]
    titles = {p.name: p.title.split(" (")[0] for p in info.params}
    easy = [n for n in info.easy_params or () if n in titles]
    if easy and len(easy) < len(names):
        return [{"title": "The most important", "params": easy}, {"title": "Other settings", "more": [n for n in names if n not in easy]}]
    parts = [names[i:i + TOGETHER] for i in range(0, len(names), TOGETHER)]
    return [{"title": ", ".join(titles[n] for n in part[:2]) + (" …" if len(part) > 2 else ""), "params": part} for part in parts]


def as_source(steps: list) -> str:
    """GUIDE as Python, one step after the other."""
    lines = ["GUIDE = ["]
    for step in steps:
        lines.append("    {" + ",\n     ".join(f'"{key}": {value!r}' for key, value in step.items()) + "},")
    return "\n".join(lines + ["]"]) + "\n"


def backup(path) -> Path:
    """A copy beside the script that Omacad does not list as a script. Never over an older one."""
    path = Path(path)
    out = path.with_name(f"{path.name}.bak-guide-{time.strftime('%Y%m%d-%H%M%S')}")
    n = 1
    while out.exists():
        n += 1
        out = out.with_name(f"{out.name.split('~')[0]}~{n}")
    shutil.copy2(path, out)
    return out


def add_guide(path) -> Path:
    """Writes `suggested` steps into a script that has no GUIDE, right after its PARAMS. Nothing else in the file is changed.
    Returns the backup of the file as it was. Raises ValueError when there is nothing to do."""
    from omacad.scripting.loader import read_info
    path = Path(path)
    info = read_info(path)
    if info.error:
        raise ValueError(info.error)
    if info.guide:
        raise ValueError("The script has a guide already.")
    if not info.params:
        raise ValueError("The script has no settings, so there is nothing to ask for.")
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    node = next(n for n in ast.parse(text).body if any(isinstance(t, ast.Name) and t.id == "PARAMS"
                                                       for t in getattr(n, "targets", [getattr(n, "target", None)])))
    lines = re.split(r"(?<=\n)", text)                       # as ast counts them, also when a text holds a form feed
    head, tail = "".join(lines[:node.end_lineno]), "".join(lines[node.end_lineno:])
    if not head.endswith("\n"):
        head += newline
    kept = backup(path)
    path.write_bytes((head + as_source(suggested(info)).replace("\n", newline) + tail).encode("utf-8"))
    again = read_info(path)
    if again.error or not again.guide or [p.name for p in again.params] != [p.name for p in info.params]:
        path.write_bytes(raw)                               # never leave a script that does not work
        kept.unlink()
        raise ValueError(again.error or "The steps could not be written into this script.")
    return kept
