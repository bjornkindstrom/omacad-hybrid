"""
Omacad - Dynamic dimension input while sketching (Fusion-style Tab entry).

Pure logic, no Qt: holds the typed fields for the active tool and resolves the
final end point from the (snapped) mouse position plus any locked values.
"""

import math

from omacad.model import expr
from typing import Dict, List, Optional, Tuple

UV = Tuple[float, float]
CENTER_ARC_MIN_SWEEP = math.degrees(1e-3)
CENTER_ARC_MAX_SWEEP = 359.99

FIELDS: Dict[str, List[str]] = {
    "LINE": ["Length", "Angle"],
    "RECT": ["Width", "Height"],
    "ROUNDED_RECT": ["Width", "Height", "Radius"],
    "CENTER_RECT": ["Width", "Height"],
    "CENTER_ROUNDED_RECT": ["Width", "Height", "Radius"],
    "CIRCLE": ["Diameter"],
    "ARC": ["Radius"],
    "POLYGON": ["Side", "Sides"],
    "MOVE": ["X", "Y"],
    "ELLIPSE": ["Major axis", "Angle", "Minor axis"],
    "SLOT": ["Centre distance", "Angle", "Width"],
    "CENTER_ARC": ["Radius", "Start angle", "Sweep angle"],
}

def supports(tool: str) -> bool:
    return tool in FIELDS


class DynInput:
    def __init__(self):
        self.reset()

    def reset(self):
        self.editing = False  # True once Tab was pressed or a character typed: letters then belong to the field
        self.tool: Optional[str] = None
        self.names: List[str] = []
        self.texts: List[str] = []
        self.focus: int = -1
        self.default_sides: int = getattr(self, "default_sides", 6)   # set by the view from its Sides spinner
        self.default_radius: float = getattr(self, "default_radius", 3.0)   # corner radius of the rounded rectangles

    @property
    def active(self) -> bool:
        return self.tool is not None

    def start(self, tool: str) -> bool:
        if not supports(tool):
            return False
        if self.tool != tool:
            self.tool = tool
            self.names = list(FIELDS[tool])
            self.texts = [""] * len(self.names)
            self.focus = -1
        return True

    def stage(self, second=None):
        names = FIELDS.get(self.tool, [])
        if self.tool in ("ELLIPSE", "SLOT", "CENTER_ARC"):
            names = names[:2] if second is None else names[2:]
        if self.names != names:
            old = dict(zip(self.names, self.texts))
            self.names = list(names)
            self.texts = [old.get(n, "") for n in names]
            self.focus = 0

    def error(self, i):
        if not 0 <= i < len(self.texts) or not self.texts[i].strip():
            return ""
        text = self.texts[i].strip()
        if text[-1:] in "+-*/^":
            return "Enter a value after the operator."
        if text.count("(") != text.count(")"):
            return "Check the parentheses."
        try:
            value = expr.evaluate(text)
        except ValueError as exc:
            return str(exc).splitlines()[0]
        name = self.names[i]
        if self.tool in ("ELLIPSE", "SLOT", "CENTER_ARC"):
            if name == "Sweep angle" and not CENTER_ARC_MIN_SWEEP < abs(value) <= CENTER_ARC_MAX_SWEEP:
                return f"Sweep magnitude must be greater than {CENTER_ARC_MIN_SWEEP:.4g}° and at most {CENTER_ARC_MAX_SWEEP}°. Use Circle for a full turn."
            minimum = {"Major axis": 0.1, "Minor axis": 0.1, "Radius": 0.05, "Centre distance": 1e-6}.get(name)
            if minimum is not None and value <= minimum:
                return f"{name} must be greater than {minimum:g} mm."
            if name == "Width" and value < 0.02:
                return "Width must be at least 0.02 mm."
        return ""

    def tab(self, backwards: bool = False):
        if not self.active:
            return
        n = len(self.names)
        if self.focus < 0:
            self.focus = n - 1 if backwards else 0
        else:
            self.focus = (self.focus + (-1 if backwards else 1)) % n

    def type_char(self, ch: str):
        if not self.active:
            return
        if self.focus < 0:
            self.focus = 0
        self.texts[self.focus] += ch

    def backspace(self):
        if self.active and self.focus >= 0:
            self.texts[self.focus] = self.texts[self.focus][:-1]

    def locked(self, i: int) -> Optional[float]:
        """Typed value of field i, or None if empty/unparseable (follows the mouse)."""
        try:
            return expr.evaluate(self.texts[i])  # plain numbers and formulas such as 10-1 or 2x(3+5)
        except (ValueError, IndexError):
            return None

    def invalid(self, i: int) -> bool:
        """An incomplete formula or an unsupported drawing value."""
        return bool(self.error(i))

    def locked_values(self) -> Dict[str, float]:
        out = {}
        for i, name in enumerate(self.names):
            v = self.locked(i)
            if v is not None:
                out[name] = v
        return out

    def resolve(self, start: UV, mouse: UV, second: Optional[UV] = None) -> Tuple[UV, Dict[str, float]]:
        """Returns (end_uv, live_values) combining the mouse with locked fields."""
        lk = self.locked_values()
        u1, v1 = start
        dx, dy = mouse[0] - u1, mouse[1] - v1
        sx = -1.0 if dx < 0 else 1.0
        sy = -1.0 if dy < 0 else 1.0

        if self.tool in ("ELLIPSE", "SLOT", "CENTER_ARC"):
            if second is None:
                name = {"ELLIPSE": "Major axis", "SLOT": "Centre distance", "CENTER_ARC": "Radius"}[self.tool]
                angle_name = "Start angle" if self.tool == "CENTER_ARC" else "Angle"
                factor = 2.0 if self.tool == "ELLIPSE" else 1.0
                size = abs(lk.get(name, math.hypot(dx, dy) * factor))
                angle = lk.get(angle_name, math.degrees(math.atan2(dy, dx)))
                a = math.radians(angle)
                return (u1 + size / factor * math.cos(a), v1 + size / factor * math.sin(a)), {name: size, angle_name: angle}
            ax, ay = second[0] - u1, second[1] - v1
            length = math.hypot(ax, ay) or 1.0
            if self.tool == "CENTER_ARC":
                angle = lk.get("Sweep angle", getattr(self, "sweep_degrees", 0.0))
                angle = max(-CENTER_ARC_MAX_SWEEP, min(CENTER_ARC_MAX_SWEEP, angle))
                a = math.atan2(ay, ax) + math.radians(angle)
                return (u1 + length * math.cos(a), v1 + length * math.sin(a)), {"Sweep angle": angle}
            nx, ny = -ay / length, ax / length
            signed = dx * nx + dy * ny
            name = "Minor axis" if self.tool == "ELLIPSE" else "Width"
            width = abs(lk.get(name, 2 * abs(signed)))
            side = -1 if signed < 0 else 1
            return (u1 + nx * side * width / 2, v1 + ny * side * width / 2), {name: width}

        if self.tool == "LINE":
            length = lk.get("Length", math.hypot(dx, dy))
            ang = lk.get("Angle", math.degrees(math.atan2(dy, dx)))
            if "Length" in lk and "Angle" not in lk and math.hypot(dx, dy) > 1e-9:
                ang = math.degrees(math.atan2(dy, dx))
            a = math.radians(ang)
            end = (u1 + length * math.cos(a), v1 + length * math.sin(a))
            return end, {"Length": length, "Angle": ang}

        radius = {"Radius": abs(lk["Radius"]) if "Radius" in lk else self.default_radius} if "Radius" in self.names else {}

        if self.tool in ("RECT", "ROUNDED_RECT"):
            w = abs(lk["Width"]) if "Width" in lk else abs(dx)
            h = abs(lk["Height"]) if "Height" in lk else abs(dy)
            return (u1 + sx * w, v1 + sy * h), {"Width": w, "Height": h, **radius}

        if self.tool in ("CENTER_RECT", "CENTER_ROUNDED_RECT"):
            w = abs(lk["Width"]) if "Width" in lk else 2.0 * abs(dx)
            h = abs(lk["Height"]) if "Height" in lk else 2.0 * abs(dy)
            return (u1 + sx * w / 2.0, v1 + sy * h / 2.0), {"Width": w, "Height": h, **radius}

        if self.tool == "MOVE":
            mx = lk.get("X", dx)
            my = lk.get("Y", dy)
            return (u1 + mx, v1 + my), {"X": mx, "Y": my}

        if self.tool == "POLYGON":
            n = max(3, min(200, int(round(lk["Sides"])))) if "Sides" in lk else int(self.default_sides)
            dist = math.hypot(dx, dy)
            r = abs(lk["Side"]) / (2.0 * math.sin(math.pi / n)) if "Side" in lk else dist
            ux, uy = (dx / dist, dy / dist) if dist > 1e-9 else (1.0, 0.0)
            return (u1 + ux * r, v1 + uy * r), {"Side": 2.0 * r * math.sin(math.pi / n), "Sides": float(n)}

        if self.tool == "CIRCLE":
            dist = math.hypot(dx, dy)
            d = abs(lk["Diameter"]) if "Diameter" in lk else 2.0 * dist
            ux, uy = (dx / dist, dy / dist) if dist > 1e-9 else (1.0, 0.0)
            return (u1 + ux * d / 2.0, v1 + uy * d / 2.0), {"Diameter": d}

        if self.tool == "ARC" and second is not None:
            from omacad.model.sketch_entities import SketchArc, arc_mid_for_radius
            half = math.hypot(second[0] - u1, second[1] - v1) * 0.5
            if "Radius" in lk:
                r = max(abs(lk["Radius"]), half)
                mid = arc_mid_for_radius(start, second, mouse, r)
                return (mid if mid is not None else mouse), {"Radius": r}
            params = SketchArc("temp", start, mouse, second).get_circle_params()
            r_live = params[1] if params else half
            return mouse, {"Radius": r_live}

        return mouse, {}
