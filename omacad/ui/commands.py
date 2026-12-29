"""Every command a button, a menu entry or a right-click entry can start: one name, icon, shortcut and signal each.

The ribbon (`ribbon.py`) and the menu bar (`controllers/menu_setup.py`) are built from this list, so a command has
the same name and shortcut everywhere. A command's `signal` is the Ribbon signal it emits (with `arg` if given); the
main window connects each signal to its handler once. `modes` says where the shortcut is live: "model" outside a
sketch, "sketch" inside one (the sketch's own keys are handled by the viewport, see events_mixin.SKETCH_KEYS).

Layout follows Fusion 360 with few groups (the owner's choice): the SOLID tab has CREATE / MODIFY / INSPECT, the
SKETCH tab CREATE / MODIFY / CONSTRAINTS / INSPECT, and the menu bar Create / Modify / Inspect in the same order.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Command:
    cid: str
    label: str
    icon: str
    tip: str
    shortcut: str = ""                 # the main key, shown in tooltips and menus ("E", "Ctrl+P", "Shift+M")
    signal: str = ""                   # Ribbon signal name
    arg: Optional[str] = None          # argument for the signal (a pattern kind, a sketch tool, a constraint)
    modes: Tuple[str, ...] = ("model",)
    extra_shortcuts: Tuple[str, ...] = field(default_factory=tuple)


def _c(cid, label, icon, tip, shortcut="", signal="", arg=None, modes=("model",), extra=()):
    return Command(cid, label, icon, tip, shortcut, signal, arg, modes, tuple(extra))


_ALL = [
    # --- SOLID: CREATE -------------------------------------------------------------------------------------------
    _c("create_sketch", "Create Sketch", "✏️", "Start a sketch on a plane or a flat face", signal="create_sketch_clicked"),
    _c("extrude", "Extrude", "⬆️", "Pull closed sketch profiles or faces into bodies, or cut with them", "E",
       "extrude_clicked", extra=("Ctrl+E",)),
    _c("hole", "Hole", "🕳️", "Create simple, counterbore or countersink holes with optional entrance chamfer",
       signal="hole_clicked"),
    _c("revolve", "Revolve", "🔄", "Turn a sketch profile around an axis or edge into a solid", signal="revolve_clicked"),
    _c("emboss", "Emboss", "🔖", "Raise or press text (any sketch profile) into a face: positive depth raises it, "
       "negative presses it in", signal="emboss_clicked"),
    _c("sweep", "Sweep", "〰️", "Carry a sketch profile along a path (lines and arcs in a sketch)", signal="sweep_clicked"),
    _c("loft", "Loft", "🏺", "A skin through two or more profiles on different planes, in order", signal="loft_clicked"),
    _c("pipe", "Pipe", "🧪", "A round rod or tube along a path (lines and arcs in a sketch)", signal="pipe_clicked"),
    _c("box", "Box", "📦", "A rectangular box; the panel can also hollow, round and taper it", signal="box_clicked"),
    _c("box_row", "Box in a Row", "🍱", "Boxes in a row with fillets/chamfer, honeycomb, slide-over lids, and object grouping", signal="box_row_clicked"),
    _c("game_insert", "Game Insert", "🎲", "Trays for a board game: a guide shows how to measure the box, cards, tokens and figures, "
       "and arranges stackable trays for them in the box", signal="game_insert_clicked"),
    _c("star_brackets", "Star Brackets", "⭐", "Parametric 3D printable brackets and foot supports for square aluminum tubes (julstjärna)", signal="star_brackets_clicked"),
    _c("cylinder", "Cylinder", "🥫", "A cylinder; the panel can also hollow, round and taper it", signal="cylinder_clicked"),
    _c("cone", "Cone", "🔺", "A cone or frustum: bottom and top radius (0 = a point) and height", signal="cone_clicked"),
    _c("hexagon", "Prism", "⬢", "A regular prism (6 sides = hexagon), sized across flats", signal="hexagon_clicked"),
    _c("sphere", "Sphere", "⚽", "A sphere; the panel can also hollow and place it", signal="sphere_clicked"),
    _c("lithophane", "Lithophane", "🏮", "A picture as a wall of varying thickness, flat, round or as a globe, to light from behind",
       signal="lithophane_clicked"),
    _c("thread", "Thread / Coil", "🔩", "3D-printable threads and coils, on a cylinder or on their own",
       signal="thread_clicked"),
    _c("thread_pin", "Thread Pin", "📍", "Create a placement cylinder to move into position before cutting a thread",
       signal="thread_pin_clicked"),
    _c("cut_thread", "Cut Thread", "🔩", "Thread a placed pin, cut it into a body, and apply 3D-print clearance and lead-in chamfer",
       signal="cut_thread_clicked"),
    _c("make_lid", "Make a lid", "🫙", "Create a fitted slip-over lid from a body, with clearance, thickness and overlap", signal="make_lid_clicked"),
    _c("jar", "Jar with Lid", "🫙", "A threaded jar and its screw lid, with thread tolerance, ready to print",
       signal="jar_clicked"),
    _c("pattern", "Pattern", "🔁", "Copy features (a rib and its fillets together): linear, circular, mirrored or "
       "filling a face", signal="pattern_clicked"),
    _c("pattern_linear", "Linear Pattern", "🔁", "Copies in a row or a grid", signal="pattern_kind_clicked", arg="linear"),
    _c("pattern_circular", "Circular Pattern", "🔁", "Copies around an axis", signal="pattern_kind_clicked",
       arg="circular"),
    _c("mirror", "Mirror", "🪞", "A mirrored copy across a plane", signal="pattern_kind_clicked", arg="mirror"),
    _c("pattern_fill", "Fill Face Pattern", "🔁", "Copies filling a face", signal="pattern_kind_clicked", arg="fill"),
    _c("offset_plane", "Offset Plane", "📐", "A new plane at a distance from a plane or face, or touching any surface",
       signal="offset_plane_clicked"),
    _c("canvas", "Canvas (Image)", "🖼️", "A reference image on a plane or flat body face: calibrate it and trace over it",
       signal="canvas_clicked"),
    _c("import_svg", "Import SVG", "📐", "Import 2D vector curves from an SVG file into a sketch", signal="import_svg_clicked", modes=("model", "sketch")),
    _c("import_3mf", "Import Mesh", "📥", "Bring in bodies from a 3MF, GLB or glTF file", signal="import_3mf_clicked"),
    # --- SOLID: MODIFY -------------------------------------------------------------------------------------------
    _c("press_pull", "Press Pull", "↕️", "One tool for what is selected: a profile is extruded, a face moved in or out, "
       "an edge rounded", "Q", "press_pull_clicked"),
    _c("select_similar", "Select Similar", "🧲", "Everything on the body that is like the selected edge or face: same size, "
       "parallel, same height, or the whole pocket", signal="select_similar_clicked"),
    _c("select_other", "Select Other", "🗂️", "List everything behind the pointer, also what is hidden, and choose from it",
       "O", "select_other_clicked"),
    _c("box_select", "Box Select", "⬚", "Drag a box over edges, faces or bodies: to the right takes what is inside, to the "
       "left also what it touches (or just Ctrl+drag)", "B", "box_select_clicked"),
    _c("undo_history", "Undo History", "🕘", "All steps in a list: click one to go straight back or forward to it", "Ctrl+H",
       "undo_history_clicked"),
    _c("look_at", "Look At", "👁️", "Turn the view straight at the selected face, or the one under the pointer; in a sketch, "
       "at its plane", "N", "look_at_clicked"),
    _c("isolate", "Isolate", "🔦", "Only the selected bodies stay solid and clickable, the others turn faint; again shows all",
       "Shift+I", "isolate_clicked"),
    _c("build_plate", "Build Plate", "🟦", "Show the printer's plate under the model and mark the bodies that are too large "
       "for it", signal="build_plate_clicked"),
    _c("model_dimensions", "Model Dimensions", "📏", "Show the sizes of the selected body or face on the model; click one to "
       "type a new value", signal="model_dimensions_clicked"),
    _c("command_search", "Command Search", "🔎", "Type a few letters of a command at the pointer; Enter runs it", "S",
       "command_search_clicked"),
    _c("repeat_last", "Repeat Last", "🔂", "Start the last used command again", ".", "repeat_last_clicked"),
    _c("fillet", "Fillet", "🔘", "Round edges (outside and inside corners): pick edges, type a radius",
       signal="fillet_clicked"),
    _c("chamfer", "Chamfer", "◢", "Bevel edges (outside and inside corners): pick edges, type a size",
       signal="chamfer_clicked"),
    _c("shell", "Shell", "🐚", "Hollow a body to a wall thickness, leaving picked faces open", signal="shell_clicked"),
    _c("surface_texture", "Surface Texture", "🧵", "Texture a body's surface: cells (hexagons, circles, squares, diamonds, triangles, Voronoi), a knurl, Japandi ribs, or wavy slices", signal="surface_texture_clicked"),
    _c("offset_face", "Offset Face", "↔️", "Push / Pull: drag a face in or out, or change holes, pins and threads for a fit",
       signal="offset_face_clicked"),
    _c("combine", "Combine", "🔗", "Join, cut or intersect bodies", signal="combine_clicked"),
    _c("split_body", "Split Body", "🪚", "Split a body in two with a plane", signal="split_body_clicked"),
    _c("move", "Move", "✥", "Move or rotate a body: arrows, numbers, point to point, face to face", "M",
       "move_clicked"),
    _c("scale", "Scale", "↗️", "Make a body larger or smaller, by a factor or to a size in mm", signal="scale_clicked"),
    _c("joint", "Joint", "🔗", "Connect bodies with a rotating hinge or slider and set min/max limits", "J",
       signal="joint_clicked"),
    _c("parameters", "Change Parameters", "🧮", "Named values usable in every number field", "Ctrl+P",
       "parameters_clicked"),
    _c("variants", "Variants", "👕", "S, M and L of the same design: a table with the parameters of each size, and export of all "
       "of them at once", signal="variants_clicked"),
    _c("delete", "Delete", "🗑️", "Delete the selected bodies", "Del", "delete_clicked"),
    # --- SOLID: INSPECT ------------------------------------------------------------------------------------------
    _c("measure", "Measure", "📏", "Click an edge, line or circle for its size; a second one for distance and angle",
       "I", "measure_clicked", modes=("model", "sketch")),
    _c("section", "Section View", "✂️", "Cut through the model at a plane or face and slide the cut",
       signal="section_clicked"),
    _c("statistics", "Document Statistics", "📊", "How many bodies, sketches and steps the design has",
       signal="inspect_clicked"),
    _c("print_check", "Print Check", "🖨️", "Find what can go wrong in a 3D print: steep overhangs, thin walls, loose "
       "pieces, bodies in each other, too large for the printer", signal="print_check_clicked"),
    # --- SOLID: EXPORT -------------------------------------------------------------------------------------------
    _c("screenshot", "Screenshot", "📸", "Save a picture of the model as it is shown (PNG or JPEG), without grid, "
       "axes, sketches or ViewCube", signal="export_media_clicked", arg="screenshot"),
    _c("copy_image", "Copy Image", "📋", "Copy a picture of the model as it is shown, to paste into another app",
       signal="export_media_clicked", arg="copy"),
    _c("turntable", "Rotating Video", "🎬", "A video (MP4, WebM or GIF) of the model turning once around, from the "
       "current view", signal="export_media_clicked", arg="video"),
    _c("timeline_video", "Timeline Video", "🎞️", "A video (MP4, WebM or GIF) of the model being built, step by step, "
       "standing still or turning", signal="export_media_clicked", arg="timeline"),
    _c("open_slicer", "Open in Slicer", "🍰", "Open the selected bodies (or all visible) in Bambu Studio, OrcaSlicer or "
       "PrusaSlicer, without saving a file first", signal="open_slicer_clicked"),
    # --- SOLID: SCRIPTS ------------------------------------------------------------------------------------------
    _c("scripts", "Scripts", "📜", "Run your own scripts from the scripts folder (each asks for its values in a panel)",
       "Shift+S", "script_command", "run"),
    _c("new_script_ai", "New Script with AI", "🤖", "Describe a tool you want; an AI writes it as a script, Omacad tests "
       "it and it appears under Scripts", signal="script_command", arg="ai"),
    _c("open_scripts_folder", "Open Scripts Folder", "🗂️", "Open the folder your scripts are kept in",
       signal="script_command", arg="folder"),
    _c("settings", "Settings", "⚙️", "Colors, ribbon layout and app preferences", "Ctrl+,", "settings_clicked",
       modes=("model", "sketch")),
    # --- SKETCH: CREATE ------------------------------------------------------------------------------------------
    _c("line", "Line", "✏️", "Connected straight lines", "L", "sketch_tool_selected", "LINE", ("sketch",)),
    _c("circle", "Circle", "⭕", "A circle from its centre", "C", "sketch_tool_selected", "CIRCLE", ("sketch",)),
    _c("smart_circle", "Smart Circle", "⭕", "A circle that snaps to what is around it", "Shift+C",
       "sketch_tool_selected", "SMART_CIRCLE", ("sketch",)),
    _c("ellipse", "Ellipse", "⬭", "An ellipse: click the centre, the end of the long axis, then how wide", "",
       "sketch_tool_selected", "ELLIPSE", ("sketch",)),
    _c("arc", "3-Point Arc", "⌒", "An arc through three points", "A", "sketch_tool_selected", "ARC", ("sketch",)),
    _c("point", "Point", "•", "A point to measure from, snap to or hold a relation on (never part of a profile)", "",
       "sketch_tool_selected", "POINT", ("sketch",)),
    _c("center_arc", "Center Point Arc", "◠", "An arc from its centre: click the centre, the start, then go round to the end",
       "", "sketch_tool_selected", "CENTER_ARC", ("sketch",)),
    _c("spline", "Spline", "〰️", "A smooth curve through a sequence of points; Enter or right-click finishes",
       signal="sketch_tool_selected", arg="SPLINE", modes=("sketch",)),
    _c("control_spline", "Control Point Spline", "〰️", "A smooth curve shaped by control points; Enter or right-click finishes",
       signal="sketch_tool_selected", arg="CONTROL_SPLINE", modes=("sketch",)),
    _c("polygon", "Polygon", "⬡", "A regular polygon: centre, then out; Tab types side length and sides", "P",
       "sketch_tool_selected", "POLYGON", ("sketch",)),
    _c("slot", "Slot", "💊", "A slot from centre to centre and its width", "", "sketch_tool_selected", "SLOT",
       ("sketch",)),
    _c("text", "Text", "🔤", "Letters in a frame or along a circle, arc or line; they can be extruded or embossed",
       "", "sketch_tool_selected", "TEXT", ("sketch",)),
    _c("offset_sketch", "Offset", "⧉", "Click curves, including splines, to offset (Shift/Ctrl+click toggles one), type the distance",
       "O", "sketch_tool_selected", "OFFSET", ("sketch",)),
    _c("mirror_sketch", "Mirror", "🪞", "Pick curves to mirror, then the mirror line", "Shift+M",
       "sketch_tool_selected", "MIRROR", ("sketch",)),
    _c("project", "Project", "🟣", "Body edges in the sketch plane become sketch lines", signal="project_clicked",
       modes=("sketch",)),
    _c("dimension", "Dimension", "dimension", "Click a line, circle or two elements and type the size", "D",
       "sketch_tool_selected", "DIMENSION", ("sketch",)),
    # --- SKETCH: MODIFY ------------------------------------------------------------------------------------------
    _c("fillet_sketch", "Fillet", "╭", "Round the corner between two lines or arcs, or where a line meets a circle or ellipse", "F", "sketch_tool_selected", "FILLET",
       ("sketch",)),
    _c("chamfer_sketch", "Chamfer", "◺", "Cut the corner of two lines off straight, the same distance along each", "",
       "sketch_tool_selected", "CHAMFER", ("sketch",)),
    _c("trim", "Trim", "✂️", "Remove a curve up to the nearest crossings, or a dangling end", "T",
       "sketch_tool_selected", "TRIM", ("sketch",)),
    _c("extend_sketch", "Extend", "↦", "Lengthen a line from the end you click to the next curve it points at", "",
       "sketch_tool_selected", "EXTEND", ("sketch",)),
    _c("break_sketch", "Break", "⫽", "Cut a line in two where you click (at a crossing when one is near)", "",
       "sketch_tool_selected", "BREAK", ("sketch",)),
    _c("move_sketch", "Move", "✥", "Move the selected sketch elements (or drag them)", "M", "sketch_tool_selected",
       "MOVE", ("sketch",)),
    _c("rotate_sketch", "Rotate", "↻", "Rotate the selected elements about a centre or a picked point", "Shift+R",
       "sketch_tool_selected", "ROTATE", ("sketch",)),
    _c("scale_sketch", "Scale", "↗️", "Scale the selected sketch elements up or down around a pivot", "",
       "sketch_tool_selected", "SCALE", ("sketch",)),
    _c("pattern_sketch", "Pattern", "⁘", "Copies of the selected elements in rows and columns or around a centre",
       "", "sketch_tool_selected", "PATTERN", ("sketch",)),
    _c("construction", "Construction", "┄", "Dashed helper lines (axes for Revolve and Mirror; Extrude ignores them); "
       "with curves selected, turns them into construction lines", "X", "toggle_construction_clicked",
       modes=("sketch",)),
    _c("fix_sketch", "Fix Sketch", "🩹", "Close what you drew into a face with the fewest changes: joins ends that nearly "
       "meet, extends lines that stop short, closes an open outline with one line", signal="fix_sketch_clicked",
       modes=("sketch",)),
    _c("auto_constrain", "Auto Constrain", "🪄", "Suggests the relations and dimensions that would fully define the "
       "sketch; you choose which to keep", signal="auto_constrain_clicked", modes=("sketch",)),
    _c("finish_sketch", "Finish Sketch", "✅", "Back to 3D modelling", signal="finish_sketch_clicked",
       modes=("sketch",)),
]

COMMANDS: Dict[str, Command] = {c.cid: c for c in _ALL}

# A dropdown in the ribbon: (dropdown id, label, icon, tip, [command ids]). With the matching setting off its
# commands stand as separate buttons instead (Settings > ribbon layout).
PRIMITIVES = ("primitives", "Primitives", "📦", "Box, Cylinder, Cone, Prism, Sphere (each panel can hollow, round and taper)",
              ["box", "cylinder", "cone", "hexagon", "sphere"])
BUILTIN_SCRIPTS = ("builtin_scripts", "Built-in\nScripts", "🧩",
                   "Built-in parametric generators and script families: Jar with Lid, Make a lid, Box in a Row, Game Insert, Star Brackets, Lithophane",
                   ["jar", "make_lid", "box_row", "game_insert", "star_brackets", "lithophane"])
REVOLVE_SWEEP = ("revolve", "Revolve", "🔄", "Revolve, Sweep, Loft, Pipe",
                 ["revolve", "sweep", "loft", "pipe"])
HOLE_THREAD = ("hole", "Hole", "🕳️", "Hole, Thread / Coil, Thread Pin, Cut Thread",
               ["hole", "thread", "thread_pin", "cut_thread"])
INSERT = ("insert", "Insert", "🖼️", "Offset Plane, Canvas (Image), Import SVG and Import Mesh (3MF / GLB)",
          ["offset_plane", "canvas", "import_svg", "import_3mf"])
FILLET_SOLID = ("fillet", "Fillet", "🔘", "Fillet and Chamfer edges",
                ["fillet", "chamfer"])
SHELL_SURFACE = ("shell", "Shell", "🐚", "Shell, Offset Face, Surface Texture, Emboss",
                 ["shell", "offset_face", "surface_texture", "emboss"])
MODIFY_BODY = ("modify_body", "Body", "🧊", "Combine, Split Body, Move, Scale, Joint, Delete",
               ["combine", "split_body", "move", "scale", "joint", "delete"])
INSPECT = ("inspect", "Inspect", "📏", "Measure, Section View, Print Check, Document Statistics",
           ["measure", "section", "print_check", "statistics"])
SCRIPTS_GROUP = ("scripts", "Scripts", "📜", "Run Scripts, New Script with AI, Open Scripts Folder",
                 ["scripts", "new_script_ai", "open_scripts_folder"])
EXPORT = ("export", "Export", "📤", "Open in Slicer; Screenshot, Copy Image, Rotating Video of the model as it is shown; Timeline Video",
          ["open_slicer", "screenshot", "copy_image", "turntable", "timeline_video"])
PATTERNS = ["pattern_linear", "pattern_circular", "mirror", "pattern_fill"]   # the Pattern button's arrow

# Split-buttons in SOLID (primary command on click, variants in dropdown arrow)
SOLID_SPLITS = {
    "revolve": REVOLVE_SWEEP,
    "hole": HOLE_THREAD,
    "fillet": FILLET_SOLID,
    "shell": SHELL_SURFACE,
    "scripts": SCRIPTS_GROUP,
}

SOLID_GROUPS: List[Tuple[str, list]] = [
    ("CREATE", ["create_sketch", "extrude", "revolve", "hole", PRIMITIVES, "pattern", INSERT]),
    ("MODIFY", ["press_pull", "fillet", "shell", MODIFY_BODY, "parameters"]),
    ("INSPECT", [INSPECT]),
    ("SCRIPTS", [BUILTIN_SCRIPTS, "scripts"]),
    ("EXPORT", [EXPORT]),                     # Export stays the last group
]

# Sketch dropdowns and split-buttons
SKETCH_SHAPES = ("sketch_shapes", "Shapes", "〰️", "Spline, Control Point Spline, Polygon, Slot, Point, Text",
                 ["spline", "control_spline", "polygon", "slot", "point", "text"])
SKETCH_TOOLS = ("sketch_tools", "Sketch\nTools", "⧉", "Offset, Mirror, Project, Import SVG",
                ["offset_sketch", "mirror_sketch", "project", "import_svg"])
SKETCH_TRIM = ("trim", "Trim", "✂️", "Trim, Extend, Break",
               ["trim", "extend_sketch", "break_sketch"])
SKETCH_FILLET = ("fillet_sketch", "Fillet", "╭", "Fillet and Chamfer sketch corners",
                 ["fillet_sketch", "chamfer_sketch"])
SKETCH_TRANSFORM = ("sketch_transform", "Transform", "✥", "Move, Rotate, Scale, Pattern",
                    ["move_sketch", "rotate_sketch", "scale_sketch", "pattern_sketch"])

SKETCH_SPLITS = {
    "trim": SKETCH_TRIM,
    "fillet_sketch": SKETCH_FILLET,
}

SKETCH_GROUPS: List[Tuple[str, list]] = [
    ("CREATE", ["line", "rect", "circle", "arc", SKETCH_SHAPES, SKETCH_TOOLS, "dimension"]),
    ("MODIFY", ["trim", "fillet_sketch", SKETCH_TRANSFORM, "construction", "fix_sketch"]),
    ("CONSTRAINTS", ["constraints", "auto_constrain"]),
    ("INSPECT", ["measure"]),
]

# Menu bar, in the ribbon's order (None = separator). File, Edit, View and Help are built in menu_setup.
MENUS: List[Tuple[str, list]] = [
    ("Create", ["create_sketch", "extrude", "hole", "revolve", "sweep", "loft", "emboss", "make_lid", None, PRIMITIVES, BUILTIN_SCRIPTS,       # a tuple is a submenu that opens to the right (saves vertical space)
                None, "pattern_linear", "pattern_circular", "mirror", "pattern_fill", None,
                "offset_plane", "canvas"]),
    ("Modify", ["press_pull", "select_similar", "select_other", "box_select", None, "fillet", "chamfer", "shell", "surface_texture", "offset_face", None, "combine", "cut_thread", "split_body", "move", "scale", "joint", None,
                "parameters", "variants", "delete"]),
    ("Assemble", ["joint"]),
    ("Inspect", ["measure", "section", "print_check", "statistics"]),
    ("Scripts", ["scripts", "new_script_ai", None, "open_scripts_folder"]),
]


# These join the Edit and View menus, below what those have of their own.
EDIT_MENU = ["undo_history", "command_search", "repeat_last"]
VIEW_MENU = ["look_at", "isolate", "build_plate", "model_dimensions"]

# Looking around, choosing and settings: Repeat Last goes past them to the last real tool.
NOT_REPEATED = {"command_search", "repeat_last", "look_at", "isolate", "build_plate", "model_dimensions", "select_other", "select_similar", "box_select",
                "undo_history", "settings",
                "delete"}

# What the current selection suggests (Ribbon.sync_context): those buttons get an accent border. Nothing moves, so
# the hands keep finding the buttons where they always are; the border just says "this fits what you picked".
CONTEXT: Dict[str, List[str]] = {
    "profile": ["extrude", "revolve", "sweep", "loft", "emboss"],
    "edges": ["press_pull", "fillet", "chamfer"],
    "face": ["press_pull", "create_sketch", "extrude", "hole", "shell", "fillet", "chamfer"],
    "curved_face": ["press_pull"],
    "body": ["move", "shell", "split_body", "offset_face", "surface_texture", "hole", "fillet", "chamfer"],
    "bodies": ["combine", "move"],
}

# The bar beside the click (SolidContextBar): only tools that take exactly what is selected, the likeliest first.
SELECTION_BAR: Dict[str, List[str]] = {
    "profile": ["extrude", "revolve", "sweep", "loft", "emboss"],
    "edges": ["fillet", "chamfer", "select_similar"],
    "face": CONTEXT["face"] + ["select_similar"],
    "curved_face": CONTEXT["curved_face"] + ["select_similar"],
    "body": ["move", "scale", "shell", "split_body", "delete"],
    "bodies": ["combine", "delete"],
}


def get(cid: str) -> Command:
    return COMMANDS[cid]


def label(cid: str) -> str:
    return COMMANDS[cid].label


def menu_text(cid: str) -> str:
    """'Name' with the shortcut after a tab (Qt shows it right-aligned in menus)."""
    c = COMMANDS[cid]
    return f"{c.label}\t{c.shortcut}" if c.shortcut else c.label


def tooltip(cid: str) -> str:
    c = COMMANDS[cid]
    return f"{c.tip} ({c.shortcut})" if c.shortcut else c.tip


def button_text(cid: str) -> str:
    """Two short lines for a ribbon button: the name broken in the middle, or the name and its key."""
    c = COMMANDS[cid]
    words = c.label.split()
    if len(words) >= 2:
        half = (len(words) + 1) // 2
        return " ".join(words[:half]) + "\n" + " ".join(words[half:])
    return f"{c.label}\n({c.shortcut})" if c.shortcut else c.label
