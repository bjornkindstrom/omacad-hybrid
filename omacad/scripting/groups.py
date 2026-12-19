"""Setting buttons of a script's panel: which settings each button opens, which are always visible and which are hidden.
A script suggests them with GROUPS; the user's own arrangement is kept in Omacad's settings, never in the script file.

A layout is plain data: {"top": [names], "groups": [{"label": str, "params": [names]}], "hidden": [names]}."""
from pathlib import Path
from typing import Any, Dict, List, Optional

SETTING = "script_groups"


def script_key(path) -> str:
    return str(Path(path).resolve())


def normalise(layout: Dict[str, Any], names: List[str]) -> Dict[str, Any]:
    """`layout` for a script whose parameters are `names`: every parameter exactly once. Names the script no longer has
    are dropped and new ones become always visible, so changing a script never loses a setting."""
    left = dict.fromkeys(names)

    def take(wanted) -> List[str]:
        out = []
        for n in wanted if isinstance(wanted, (list, tuple)) else ():
            if isinstance(n, str) and n in left:
                del left[n]
                out.append(n)
        return out

    groups = []
    for g in layout.get("groups") or []:
        params = take(g.get("params"))
        if params:
            base = label = str(g.get("label") or "").strip() or f"Group {len(groups) + 1}"
            n = 2
            while any(label == other["label"] for other in groups):      # the panel tells buttons apart by name
                label, n = f"{base} {n}", n + 1
            groups.append({"label": label, "params": params})
    hidden, top = take(layout.get("hidden")), take(layout.get("top"))
    return {"top": top + list(left), "groups": groups, "hidden": hidden}


def script_layout(info) -> Dict[str, Any]:
    """The script's own suggestion (no GROUPS: everything always visible)."""
    return normalise({"groups": info.groups}, [p.name for p in info.params])


def layout_for(info) -> Dict[str, Any]:
    """The user's arrangement if there is one, else the script's."""
    from omacad.ui.settings import get_settings
    saved = (get_settings().get(SETTING) or {}).get(script_key(info.path))
    return normalise(saved, [p.name for p in info.params]) if isinstance(saved, dict) else script_layout(info)


def save_layout(info, layout: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Keeps the user's arrangement; one equal to the script's own (or None) is forgotten, so the script's is followed."""
    from omacad.ui.settings import get_settings
    own = script_layout(info)
    layout = own if layout is None else normalise(layout, [p.name for p in info.params])
    settings = get_settings()
    entries = dict(settings.get(SETTING) or {})
    entries.pop(script_key(info.path), None)
    if layout != own:
        entries[script_key(info.path)] = layout
    settings.set(SETTING, entries)
    return layout
