"""
Omacad - Application Settings & Preferences
Stores persistent user preferences (colors, sketch palette position, behavior) in ~/.config/omacad/settings.json.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor

from omacad.hybrid_paths import CONFIG_DIR
SETTINGS_FILE = CONFIG_DIR / "settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    # Colors (hex strings like "#3498DB", or None for theme highlight default)
    "arrow_color": None,                # None = follow theme highlight
    "measure_color": "#FFAA3C",         # Accent orange
    "sketch_line_color": "#4CE0FF",     # Vibrant cyan
    "sketch_fully_constrained_color": "#3ECF6E",  # green: done, the colour of the "Fully defined" chip (as Shapr3D)
    "solid_context_bar": True,          # fitting tools beside a clicked face, edge, profile or body
    "sketch_context_bar": True,         # fitting relations beside the selected sketch elements
    "sketch_construction_color": "#FFCC4D", # Amber / gold
    "sketch_finished_color": None,      # lines of sketches that are not being edited; None = a grey that suits the theme
    "highlight_color": None,            # None = follow theme highlight
    # Palette & UI options
    "palette_position": "bottom_right", # "bottom_right", "top_left", "bottom_left", "top_right"
    "autohide_palette_on_measure": True,
    "invert_zoom": False,
    "zoom_to_cursor": True,             # zoom towards the pointer, orbit about the point under it
    "grid_step": 5.0,
    "fillet_default_radius": 2.0,
    "print_hole_extra": 0.0,            # mm added to screw and insert holes (Hole > Printer extra): the printer's own play
    "rect_default_tool": "RECT",        # what the rectangle button draws: RECT, CENTER_RECT, ROUNDED_RECT
    "curve_segments": 96,               # flat pieces around a full circle: lower = lighter and faster, higher = smoother
    "fast_view": True,                  # build the view coarser (view_segments) and draw it smoothed; exports use curve_segments
    "view_segments": 72,                # pieces per circle in the view while fast_view is on
    "brep_bodies": False,               # experimental: plain primitives/fillets as exact OpenCascade B-rep bodies
    "arrow_size": 1.0,                  # scale of the extrude/move arrow in the 3D view
    "primitive_drag_decimals": 0,       # decimal places when resizing primitives with handles
    "guide_line_gap": 6.0,             # screen pixels between construction-line dashes
    "hover_line_width": 3.5,            # px thickness of the edge/line under the cursor (normal edges are thinner)
    "hover_line_color": None,           # colour of the edge/line under the cursor; None = white
    "sketch_line_width": 1.6,           # px thickness of lines in the active sketch (was 2.4: looked clumsy)
    "selected_line_width": 2.4,         # px thickness of selected sketch lines
    "selected_line_color": None,        # colour of selected sketch lines; None = the highlight colour
    "preview_opacity": 0.65,            # how solid the live preview of a feature or script is (0.2 = ghostly, 1.0 = opaque)
    "preview_edge_color": None,         # colour of the preview's edges; None = light on a dark view, dark on a light one
    "preview_edge_width": 2.5,          # px thickness of the preview's edges
    "arrow_gap": 2.0,                   # mm the arrow is drawn off the surface, in its direction
    "view_projection": "perspective",    # perspective or orthographic
    "view_fov": 30.0,
    "camera_animation": True,
    "ui_animations": True,           # tool panels glide in, ribbon buttons fade on hover
    "display_style": "shaded_edges",
    "print_check": None,                # limits last used in Inspect > Print Check; None = the standard ones
    "build_plate": False,               # the printer's plate under the model (View > Build Plate); its size is in print_check
    "insert_advanced": False,           # Game Insert: the guide shows all its settings
    "screen_diagonals": None,           # mm, for each screen measured with a bank card in Show 1:1
    "screen_places": None,              # mm in from the corner, for each screen, where Show 1:1 was dragged to
    "split_to_printer": True,           # Game Insert: trays and lids too large for the plate are made in pieces
    "model_dimensions": True,           # the sizes of the selected body or face, to click and type over
    "variant_export": "3mf",            # file kind last used in Variants > Export: 3mf, stl, step
    "timeline_video": None,             # speed and turning last used in Export > Timeline Video
    "slicer": None,                     # the slicer last chosen in Open in Slicer
    "ground_shadow": True,              # a soft contact shadow under a model resting on the ground    # shaded_edges, shaded, wireframe, hidden_line (View > Display Style)           # view presets, Fit and Find glide to the new view instead of jumping
    "show_tangent_edges": True,        # draw a line where a flat face runs smoothly into a curved one (like Fusion)                   # perspective field of view in degrees; lower = flatter, less distortion
    "share_scripts": True,              # upload new/changed own scripts to the requests repository (scripts/)
    "rfc_name": "",                     # your name on requests for change (Help > Request a change)
    "ai_agent": "omarchy",              # AI agent to fix problems: "omarchy", "agy", "claude", "codex", "gemini", etc.
    "button_scale": 1.0,                # size of the ribbon buttons (0.75 = compact, 1.0 = standard, 1.25 = large)
    "recent_files": [],                 # most recently opened/saved .omacad files, newest first (File > Open Recent)
    "show_button_labels": False,        # show the name under each ribbon button (off = icon only, name on hover)
    "fan_menu_style": "auto",           # auto (Glass in a see-through theme, else Soft), soft, glass, tiles, classic
    "fan_menu_animation": True,         # the soft fan menu looks fade and grow in when opened
    "fan_menu_label_style": "curved",   # curved, readable_curved, horizontal (the classic look)
    "fan_menu_icon_scale": 1.0,       # 0.5..2.0 of the original 22 px fan menu icon size
    "group_primitives": True,           # group Box/Cylinder/Cone/Prism/Sphere into Primitives dropdown
    "group_modify": True,               # group Combine/Split Body/Move/Joint/Delete into Body dropdown
    "group_inspect": True,              # group Measure/Section/Statistics into Inspect dropdown
    "group_constraints": True,          # constraints as one dropdown menu or separate buttons
    "theme_mode": "omarchy",            # "omarchy" = follow the Omarchy theme live, "fixed" = theme_name
    "theme_name": "studio_soft",        # "studio_soft", "studio", "graphite", "atelier" or "user:<name>" when theme_mode is "fixed"
    "icon_theme": "solid",              # "solid", "blueprint", "semantic"
    "autosave_minutes": 2,              # write unsaved work to a recovery file this often; 0 = off
    "auto_restart": True,                # restart the app (work saved and restored) when a new version is committed
    "scripts_folder": "",               # user scripts (Scripts, Shift+S); "" = ~/.config/omacad/scripts or %APPDATA%\Omacad\scripts
    "trusted_scripts": {},              # script path -> sha256 of the content the user allowed to run
    "script_values": {},                # script path -> {parameter: value} last used in its panel
    "script_groups": {},                # script path -> the user's own setting buttons (omacad/scripting/groups.py)
    "script_folders": {},               # scripts directory -> virtual folder names
    "script_locations": {},             # script path -> virtual folder
    "split_joint": None,                # pins or dovetail used last in Split Body (see model/split_joint.py), or None
    "split_lip_enabled": False,         # default "Add lip" state in Split Body
    "split_lip_style": "inner",         # "inner", "outer", or "groove"
    "split_lip_height": 5.0,            # mm
    "split_lip_width": 0.0,             # mm (0 = Auto)
    "split_lip_clearance": 0.2,         # mm
    "split_lip_snap": False,            # add snap-fit latch bump on the lip
}


def default_settings(platform: Optional[str] = None) -> Dict[str, Any]:
    """The defaults for this machine. Windows has no Omarchy theme to follow, so it starts in Studio with its icons."""
    defaults = dict(DEFAULT_SETTINGS)
    if (platform or sys.platform) == "win32":
        defaults.update(theme_mode="fixed", theme_name="studio_soft", icon_theme="studio")
    return defaults


def hex_to_rgb01(hex_str: Optional[str]) -> Optional[Tuple[float, float, float]]:
    if not hex_str:
        return None
    hex_str = hex_str.lstrip("#")
    if len(hex_str) != 6:
        return None
    try:
        r = int(hex_str[0:2], 16) / 255.0
        g = int(hex_str[2:4], 16) / 255.0
        b = int(hex_str[4:6], 16) / 255.0
        return (r, g, b)
    except ValueError:
        return None


def rgb01_to_hex(r: float, g: float, b: float) -> str:
    ir = max(0, min(255, int(round(r * 255))))
    ig = max(0, min(255, int(round(g * 255))))
    ib = max(0, min(255, int(round(b * 255))))
    return f"#{ir:02X}{ig:02X}{ib:02X}"


def hover_line_style() -> Tuple[Tuple[float, float, float, float], float]:
    """(rgba, width) for the edge or sketch line under the cursor, from the settings."""
    s = get_settings()
    rgb = hex_to_rgb01(s.get("hover_line_color")) or (1.0, 1.0, 1.0)
    try:
        width = max(1.0, min(12.0, float(s.get("hover_line_width", 3.5))))
    except (TypeError, ValueError):
        width = 3.5
    return (*rgb, 1.0), width


def preview_style() -> Tuple[float, Tuple[float, float, float, float], float]:
    """(opacity, edge rgba, edge width px) of the live preview (extrude, scripts ...), from the settings.
    Without a chosen colour the edges contrast with the view's background so the outline never melts into it."""
    s = get_settings()
    try:
        opacity = max(0.2, min(1.0, float(s.get("preview_opacity", 0.65))))
    except (TypeError, ValueError):
        opacity = 0.65
    try:
        width = max(0.5, min(12.0, float(s.get("preview_edge_width", 2.5))))
    except (TypeError, ValueError):
        width = 2.5
    rgb = hex_to_rgb01(s.get("preview_edge_color"))
    if rgb is None:
        from omacad.ui import theme
        r, g, b = theme.palette().canvas_rgb01()
        light_view = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.5
        rgb = (0.06, 0.08, 0.12) if light_view else (0.97, 0.97, 0.97)
    return opacity, (*rgb, 1.0), width


def _width(s, key: str, default: float) -> float:
    try:
        return max(0.5, min(12.0, float(s.get(key, default))))
    except (TypeError, ValueError):
        return default


def sketch_line_widths() -> Tuple[float, float]:
    """(normal, selected) px thickness of the active sketch's lines, from the settings."""
    s = get_settings()
    return _width(s, "sketch_line_width", 1.6), _width(s, "selected_line_width", 2.4)


def finished_sketch_grey() -> Tuple[float, float, float]:
    """The theme's colour for finished sketches: a quiet grey that reads on the view's background."""
    from omacad.ui import theme
    dark_view = sum(theme.palette().canvas_rgb01()) / 3 < 0.5
    return (0.62, 0.65, 0.70) if dark_view else (0.47, 0.50, 0.55)


class SettingsManager(QObject):
    changed = Signal()

    def __init__(self, config_file: Optional[Path] = None):
        super().__init__()
        self.config_file = config_file or SETTINGS_FILE
        self._data: Dict[str, Any] = default_settings()
        self.load()
        self._push_quality()

    @staticmethod
    def _push_quality_value(n):
        from omacad.model import quality
        quality.set_circle_segments(n)

    FAST_VIEW_KEYS = ("fast_view", "view_segments")

    def _push_quality(self, keys=None):
        """Curve smoothness always; fast view only at start or when its own keys change (tests switch it off once)."""
        from omacad.model import quality
        self._push_quality_value(self._data.get("curve_segments", DEFAULT_SETTINGS["curve_segments"]))
        if keys is None or any(k in self.FAST_VIEW_KEYS for k in keys):
            quality.set_fast_view(bool(self.get("fast_view")), int(self.get("view_segments")))
        if keys is None or "brep_bodies" in keys:
            from omacad.model import brep
            brep.set_enabled(bool(self.get("brep_bodies")))

    def load(self):
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    if "sketch_context_bar" not in saved and saved.get("sketch_fully_constrained_color") == "#000000":
                        del saved["sketch_fully_constrained_color"]     # the old default, black on a dark view
                    self._data.update(saved)
            except Exception as e:
                print(f"[Settings] Failed to load {self.config_file}: {e}")

    def save(self):
        try:
            self.config_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.config_file.with_name(self.config_file.name + ".tmp")
            with open(temporary, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2)
            os.replace(temporary, self.config_file)     # closing mid-write must not lose the settings
        except Exception as e:
            print(f"[Settings] Failed to save {self.config_file}: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default if default is not None else DEFAULT_SETTINGS.get(key))

    def set(self, key: str, value: Any):
        self._data[key] = value
        self._push_quality((key,))
        self.save()
        self.changed.emit()

    def update(self, new_values: Dict[str, Any]):
        self._data.update(new_values)
        self._push_quality(tuple(new_values))
        self.save()
        self.changed.emit()

    def reset_defaults(self):
        self._data = default_settings()
        self._push_quality()
        self.save()
        self.changed.emit()

    # --- Convenience Color Getters ---
    def arrow_color_rgb01(self) -> Optional[Tuple[float, float, float]]:
        return hex_to_rgb01(self.get("arrow_color"))

    def measure_color_qcolor(self) -> QColor:
        hex_c = self.get("measure_color") or DEFAULT_SETTINGS["measure_color"]
        return QColor(hex_c)

    def sketch_line_color_rgb01(self) -> Tuple[float, float, float]:
        rgb = hex_to_rgb01(self.get("sketch_line_color"))
        return rgb if rgb is not None else (0.30, 0.88, 1.0)

    def sketch_fully_constrained_color_rgb01(self) -> Tuple[float, float, float]:
        rgb = hex_to_rgb01(self.get("sketch_fully_constrained_color"))
        return rgb if rgb is not None else (0.05, 0.05, 0.06)

    def sketch_construction_color_rgb01(self) -> Tuple[float, float, float]:
        rgb = hex_to_rgb01(self.get("sketch_construction_color"))
        return rgb if rgb is not None else (1.0, 0.80, 0.30)

    def sketch_finished_color_rgb01(self) -> Tuple[float, float, float]:
        """Finished (not active) sketches: the chosen colour, else a quiet grey between the view and its text
        (Björn #90: the orange with a dark rim read as heavy black lines)."""
        return hex_to_rgb01(self.get("sketch_finished_color")) or finished_sketch_grey()

    def highlight_color_rgb01(self) -> Optional[Tuple[float, float, float]]:
        return hex_to_rgb01(self.get("highlight_color"))


_instance: Optional[SettingsManager] = None


def get_settings() -> SettingsManager:
    global _instance
    if _instance is None:
        _instance = SettingsManager()
    return _instance
