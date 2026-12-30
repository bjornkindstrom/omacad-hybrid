"""Help & Commands: every function of the app, grouped as in the ribbon, with help text and search words.

The commands come from omacad.ui.commands (so a new command is in the help as soon as it is in the ribbon); MORE adds
a longer text where the tooltip is not enough, and EXTRA lists what is not a ribbon command (files, view, timeline,
constraints, ways of working). Text is English, like the rest of the app.
"""
from dataclasses import dataclass
from typing import List, Optional

from omacad.ui import commands


@dataclass
class Topic:
    title: str
    group: str
    text: str
    shortcut: str = ""
    where: str = ""
    keywords: str = ""
    cid: Optional[str] = None           # a command the help window can run

    def words(self) -> List[str]:
        import re
        return re.findall(r"[\w+]+", " ".join((self.title, self.group, self.text, self.shortcut, self.where,
                                               self.keywords)).lower())


# Longer help where the ribbon tooltip is short. Keywords help the search find a command by other names.
MORE = {
    "scripts": ("Scripts are your own tools: Python files in the scripts folder (Settings > General). Pick one and press "
                "Run; a panel asks for its values while a live preview shows the result, and what it makes becomes normal timeline steps, undone with one "
                "Ctrl+Z. A script that fails changes nothing. The panel's Name field names what it makes. The bar above "
                "the preview has the most used settings, and sizes drawn on the model can be clicked and typed; a picture button for each part opens its settings. Examples: a Gear "
                "generator, and script versions of Jar with Lid, Star Brackets and Box in a Row (also in those tools' "
                "submenus, with Modify with AI… to make a changed copy). Right-click a script in a menu or in Scripts to "
                "rename it, modify it with AI or delete it (your own scripts only). Some scripts open as a guide with one step at "
                "a time; Convert to step-by-step guide… gives an older script one.",
                "script macro add-in addin python automate generator tool gear plugin rename delete"),
    "new_script_ai": ("Describe a tool you want (what it makes, which values to set). The AI agent from Settings > "
                      "General writes it into the scripts folder, or copy the instructions into an AI chat in the "
                      "browser. Omacad test-runs each saved version on an empty model and writes the result next to "
                      "it, so the AI can fix it; Scripts > Copy error for AI does the same for a web chat. Add pictures to "
                      "show what you mean: from a file, pasted (Ctrl+V), dropped, or From 3D view.",
                      "ai agent claude chatgpt gemini write script generate macro picture image screenshot"),
    "open_scripts_folder": ("Opens the folder your scripts live in, to add, rename or delete them.",
                            "script folder directory files"),
    "timeline_video": ("Export > Timeline Video plays the design from the first step to the last. Choose how long each step "
                       "stays, the camera distance, and whether the model turns meanwhile. Steps that change no body "
                       "(sketches, planes) are skipped. MP4, WebM or GIF; needs ffmpeg.",
                       "video movie animation history steps build replay timelapse gif mp4 webm"),
    "print_check": ("Looks at the selected bodies (or all visible ones) as they stand in the model and lists steep "
                    "overhangs (orange), walls thinner than the limit (purple), bodies that run into each other (red), "
                    "loose pieces, and bodies too large for the printer. Click a finding to see only that one. The "
                    "limits and the printer's size are remembered. Nothing in the model changes.",
                    "print 3d printing overhang support thin wall thickness interference collision bridge printer bed"),
    "open_slicer": ("Opens the selected bodies, or all visible ones, straight in Bambu Studio, OrcaSlicer or PrusaSlicer "
                    "as 3MF: exact curves, names, colours and attached parts come along. With several slicers installed "
                    "you choose one.", "slicer bambu orca prusa 3mf print send"),
    "screenshot": ("Export > Screenshot saves the model alone, cropped with a small margin, from the view as it is: no "
                   "grid, axes, sketches or ViewCube, no selection colour. A section shows its cut face.",
                   "picture image png jpg jpeg save render snapshot"),
    "copy_image": ("Export > Copy Image puts the same picture as Screenshot on the clipboard; paste it with Ctrl+V in "
                   "a mail, chat or document.", "clipboard paste picture image"),
    "turntable": ("Export > Rotating Video records the model turning once around (6 s). First choose the camera "
                  "distance: Near, Medium or Far centre the turn on the model at that distance and keep all of it in "
                  "the picture; As shown turns from the current view. MP4, WebM or GIF; needs ffmpeg.",
                  "video movie animation turntable spin rotate gif mp4 webm near far distance"),
    "create_sketch": ("Click a plane (XY, XZ, YZ, a construction plane) or a flat face of a body, then draw. Finish "
                      "Sketch returns to 3D.", "draw 2d plane face start"),
    "extrude": ("Pick closed profiles in the view (Shift+click adds more), type the distance or drag the arrow. "
                "Auto joins, cuts or makes a new body depending on where it starts. Two sides, symmetric and a start "
                "offset are in the panel. Twist turns the profile about its centre on the way (a twisted vase). Also: right-click "
                "a face > Extrude this Face.", "pull push pad pocket cut boss twist spiral"),
    "revolve": ("Pick a profile and an axis (a construction line in the sketch, or the sketch's X/Y axis), set the "
                "angle.", "lathe turn rotate around axis"),
    "sweep": ("Click the profile in the view, then the path: body edges as in Fillet, or a sketch's line, arc or circle "
              "(everything joined to it comes along). The profile may sit anywhere on the path and must cross it; Twist turns it over the length.",
              "path rail follow spring"),
    "loft": ("Click profiles in order (each on its own plane), or add them from the profile list. The skin "
             "passes through them and preserves holes (all profiles need the same number). Use Edit on the Loft step to add, remove or reorder profiles.", "blend transition skin"),
    "pipe": ("Click the path in the view - body edges as in Fillet, or a sketch's line, arc or circle - and set the "
             "diameter; a wall thickness makes it a tube. Bends and corners follow the path.", "tube hose wire rod path edge"),
    "cone": ("Bottom radius, top radius (0 = a point) and height, placed like a cylinder; Shell Wall hollows it.",
             "frustum taper point funnel"),
    "sphere": ("Radius, placement (centred, bottom on origin, or on a face) and optional Shell Wall to hollow it.",
               "ball globe sphere hollow"),
    "point": ("Click to place a sketch point: something to measure from, snap to or hold a relation on, such as a hole's "
              "centre. On a line end, a centre or a line it stays there. It is never part of a profile.",
              "point reference marker centre hole"),
    "center_arc": ("Click the arc's centre, then its start (the radius), then move the mouse round to where it should end "
                   "and click: it follows the mouse, so it can go past 180°.", "arc centre center point radius sweep"),
    "chamfer_sketch": ("Click a corner where two lines meet and type a distance: the corner is cut off straight, that far "
                       "along each line, with a new line joined to both.", "chamfer bevel corner cut"),
    "extend_sketch": ("Click near the end of a line: it grows straight on to the first line, circle, arc or spline it "
                      "points at, stays on it, and its length dimension follows.", "extend lengthen longer reach"),
    "break_sketch": ("Click a line where it should be cut: it becomes two joined lines in line with each other (at a "
                     "crossing when the click is near one); relations on its ends move with them.", "break split cut divide"),
    "lithophane": ("Choose a picture and a shape: Flat, Cylinder / arc or Sphere (with a lamp opening). Dark areas become "
                   "thick, light areas thin. The panel shows the print as it looks lit from behind. Tone Light-correct "
                   "makes the light through the wall follow the picture (midtones stay midtones); Auto levels, Sharpen "
                   "and Denoise clean up the picture. A flat one can be a rectangle, have rounded corners, be a "
                   "circle/oval or a heart, with the frame following the outline, and get a Stand to stand in. The "
                   "picture is stored in the project.",
                   "lithophane photo picture image lamp relief heart stand foot backlit tone sharpen"),
    "emboss": ("Text or any profile in a sketch on a face: positive depth raises it, negative presses it in. Wraps "
               "round cylinders.", "deboss engrave text letters"),
    "pattern": ("Pick the steps to copy in the timeline or the list (a rib and its fillets together), then the kind: "
                "linear, circular round an axis, mirror across a plane, or filling a face.", "array copy repeat"),
    "surface_texture": ("Choose the type at the top of the panel. Cells: pick flat or round faces; set cell shape, size, wall, margin and depth or "
                        "Through. Voronoi gives organic cells: Randomness sets how irregular they are, Seed picks another layout, and Style gives Gradient, Hotspot, Radial, Nested or Triangles. Relaxation evens the cells out. Hole shape, Rounding and Opening shape the holes of any cell, and Opening can fade across the face. On a pot or vase the "
                        "cells follow the whole curved wall; Voronoi cells keep their size, the other shapes get smaller where it narrows. "
                        "Knurl: click outer round faces; choose Diamond, Straight, Right or Left, the pitch, depth and angle, and a margin to leave "
                        "plain ends. Only whole round faces can take a knurl, and a bore inside stays untouched. "
                        "Japandi: click outer round faces, straight or curved like a vase; choose half-round or rectangular ribs, outward or inward "
                        "as grooves, the radius or the width and depth, the spacing, a twist from end to end and a margin to leave plain ends. "
                        "Rib path bends the ribs: Curve bows them in one arc, Wave snakes them from side to side; Bend sets how far they swing and Waves how many. "
                        "Rib height Arch makes the ribs follow one arc seen from the side, low at both ends and highest in the middle; End height sets how low the ends are. "
                        "The ribs get narrower where a curved wall narrows, and whatever lies inside the wall stays untouched. "
                        "SVG cells can turn by a random angle each (Random rotation, up to 180° either way; Seed picks another layout), and the grid widens so the wall stays. "
                        "Wavy Slices: rebuilds the whole body as horizontal layers along Z whose edges follow a wave. Set the waves per slice, the slice "
                        "height, the peak-to-peak amplitude, how far each slice's wave moves from the one below, and an optional offset. Holes get the "
                        "same wave, so a hollow body keeps its wall thickness.",
                        "honeycomb hexagon cells lattice vent voronoi svg logo random rotation turn organic random gradient hotspot radial nested triangles delaunay dots relaxation lloyd star perforated perforation knurl knurling grip knob diamond grooves thumb screw "
                        "wavy slice layer wave stack decoration ripple japandi ribs ribbed fluted fluting flutes reeded twist curve curved wave bend vase pot bowl"),
    "offset_plane": ("Click a plane or flat face and type the distance, or touch any surface (a cylinder's side). "
                     "Angle turns the plane about its X or Y direction or about an edge you click (Plane at Angle).",
                     "construction plane workplane angle rotate tilt"),
    "hole": ("Click a face, then where the holes go. Made for fills in the measures for an M2 to M5 screw (Screw: a free "
             "hole, Sunk head: for a cap head, Flat head: for a countersunk one) or a Heat insert. Printer extra widens "
             "them all and is remembered. Drop shape gives holes that lie down a 45° roof, so they print without "
             "support (up is Z).",
             "screw bolt m2 m3 m4 m5 insert heat set threaded brass teardrop counterbore countersink clearance"),
    "select_other": ("Rest the pointer on the model and press O: a list of every face, hole and body along the line of "
                     "sight, nearest first. Pointing at a row lights it up in the model; click to select it.",
                     "behind hidden through below under stacked list pick"),
    "box_select": ("Hold Ctrl and drag, or press B and drag. To the right (blue box) takes what lies fully inside, to the left "
                   "(green box) also what the box touches. Then choose edges, flat faces, holes and round faces or bodies; "
                   "the lower part of the list also takes hidden ones. With Fillet or Chamfer open the box picks edges at "
                   "once. Ctrl+drag adds to the selection.", "rectangle window marquee lasso area many crossing rubber band"),
    "undo_history": ("Press Ctrl+H. The checked row is where you are; a click on another row undoes or redoes all steps "
                     "between in one go. A new change after going back drops the undone steps, as with Ctrl+Z.",
                     "back steps list jump redo versions earlier"),
    "look_at": ("Press N with a flat face selected, or with the pointer on one. In a sketch it turns back to the plane.",
                "normal to face view straight camera orient perpendicular"),
    "isolate": ("Select a body (or a face or edge of it) and press Shift+I. The other bodies turn faint and clicks go "
                "through them. Shift+I or Esc brings them back. Nothing in the model changes.",
                "hide others solo focus transparent ghost show only"),
    "build_plate": ("Shows the plate of your printer under the model, also while you sketch; choose the printer in View > Printer or in Settings. A body that "
                    "does not fit, however it is turned on the plate, gets a red box. Click the red text at the top of the "
                    "view to open Split Body with a cut already placed. Each body is judged on its own, as it stands.",
                    "printer bed size volume fit too large big 256 bambu prusa ender split"),
    "model_dimensions": ("Select a body to see the sizes of the step it began with: a box, cylinder, cone, prism, sphere or "
                         "extrusion, with the dimensions of its sketch (up to 12). Select a face to see those of the hole or "
                         "extrusion that made it. Click a size and type a number, a formula or a parameter name; Esc leaves "
                         "it as it was. Blue sizes follow a formula. This switches them on and off.",
                         "edit size length radius diameter height depth direct on model type value"),
    "command_search": ("Press S and type: fil, hole, pat … Enter runs the marked command, the arrow keys choose another. "
                       "With nothing typed the last used commands come first, then those that take the selection.",
                       "find command palette shortcut toolbox search"),
    "repeat_last": ("Press the full stop key to start the last tool once more, for example Hole after Hole.",
                    "again redo same period dot"),
    "select_similar": ("Click an edge or a face and choose Select Similar in the bar beside it: Same size, Parallel, Same "
                       "height or Whole pocket. The number shows how many it finds on that body. Then use Fillet, Chamfer "
                       "or Press Pull (Q) on all of them at once.", "select all same equal like magnet pocket holes"),
    "press_pull": ("Click a profile, a face or an edge and press Q: a profile is extruded, a face (or the wall of a hole "
                   "or pin) moves in or out, an edge is rounded. With nothing selected it takes what the pointer rests on, "
                   "or waits for the next click.", "push pull drag extrude offset fillet q"),
    "fillet": ("Pick edges (X or Alt picks hidden ones through the model), type the radius. A whole tangent chain "
               "is picked with one click (untick Tangent chain for single edges), a face picks all its edges. The view shows the "
               "finished body; box corners where three fillets meet become a rolling ball.", "round radius edge"),
    "chamfer": ("Pick edges, type the size. Chamfer type: Equal distance, Two distances or Distance and angle "
                "(Flip swaps the faces). Inside corners get material added.", "bevel edge two distances angle"),
    "make_lid": ("Select a body and choose the opening direction (+Z by default). Creates a separate slip-over lid "
                 "from the projected outer outline over the full overlap depth, including concave contours. "
                 "Set per-side clearance, wall/roof thickness and overlap. The lid has its own object and thumbnail. Choose None, Chamfer or Fillet for the top outer edge; its size must be smaller than the roof thickness. The source is unchanged. "
                 "Holes in the outline are closed by the roof. With Follow the rim's fillet / chamfer the inside hugs a rounded "
                 "or chamfered rim (clearance kept) instead of leaving a gap. Disconnected outlines are rejected. "
                 "This makes a straight-sided cap, not threads or snap fasteners. Edit its timeline step to adjust the fit.",
                 "lid cover cap lock clearance fit follow fillet chamfer rim"),
    "shell": ("Pick the body, the wall thickness, and click faces to leave them open.", "hollow wall thickness"),
    "offset_face": ("Click flat faces, holes or pins and type how far they move: + adds material, − removes it. On a "
                    "thread it changes only the thread, for a looser or tighter fit.", "tolerance fit clearance hole pin"),
    "combine": ("Join, cut or intersect a target body with a tool body; keep the tool if you want it again.",
                "boolean union subtract intersect join cut merge"),
    "split_body": ("Cut a body in two with a plane. For a model too big for the printer, choose pins on one half, loose pins (they "
                   "stand beside the model, ready to print) or a dovetail that slides in from the side; the places are found "
                   "where the material is thick enough, and the preview shows them. A lip joint suits lids and hollow boxes. "
                   "Double-click the step to change the joint: both halves follow.",
                   "cut divide plane lip joint lid pins pegs dowel dovetail connector glue large print"),
    "move": ("Drag the arrows or rings, type numbers, or use Point to point, Face to face or Lay face flat. Each "
             "drag is applied at once, so you can move in several goes; OK closes. Activate copy keeps the original. "
             "Circles give five points (centre and four quarter points) for point to point.",
             "translate rotate position align point face copy"),
    "scale": ("Type a factor (2 is twice as large), or type the size the body should have in mm and the factor is worked "
              "out. Untick Same in all directions to stretch it in X, Y or Z only. The middle of the underside stays in "
              "place, so the body stays on the build plate; the centre or the origin can be chosen instead. The scale is a "
              "step in the history: double-click it to change it.", "resize size larger smaller stretch factor percent bigger"),
    "parameters": ("Name values (width = 40) and use them in every number field, also in formulas: width/2, "
                   "radius+2, test1+5*test3. Change a value and every step follows.", "variables formula expression fx"),
    "game_insert": ("Go through the steps from the top: what to fetch, the box, what lies on top, players, cards, tokens and "
                    "figures. A picture shows what to measure, and the box beside it fills with trays. Drag trays in the plan to "
                    "move them, drag their edges to size them. In Design the trays, drag compartments and walls to make every "
                    "tray your own. When it is all too much for the box, Ways to make it fit shows what helps. The last step has the "
                    "walls, lids, the slope of the bottom and the holes in the floor. Then put them in the model or export build plates. To change an "
                    "insert later, right-click its group in the browser.",
                    "board game box organizer organiser tray sleeve card token meeple figure stack lid measure"),
    "variants": ("First name the sizes that differ in Change Parameters and use them in the design. Then add a row for each "
                 "variant here and type its values. With nothing selected, the panel to the right switches between them. "
                 "Export writes one 3MF, STL or STEP file for each ticked row; a variant that cannot be built is named and "
                 "not written. The variants are saved with the project.",
                 "configuration size small medium large s m l family table batch export all parameter set"),
    "delete": ("Deletes the selected bodies (as a timeline step, so undo brings them back).", "remove"),
    "measure": ("Click edges, lines, circles or faces: size, distance and angle. In 3D, D after two bodies sets the "
                "distance between them.", "distance angle size inspect"),
    "section": ("Cut through the model at a plane or face and slide the cut; it stays in the browser as a Section View "
                "you can switch on and off.", "cross section cut view"),
    "line": ("Click points; the line continues from the last point. Tab types length and angle (also parameter "
             "names). Esc ends the chain.", "polyline draw"),
    "ellipse": ("Click the centre, then the end of the long axis (that also sets its tilt), then move out to set how wide it "
                "is and click. An ellipse is a closed profile you can extrude; it can be moved, turned, scaled and mirrored. "
                "Dimension its length and width with the Dimension tool (click near an end for the length, near a side "
                "for the width), and give its long axis Horizontal, Vertical or Parallel, or its centre Coincident or "
                "Concentric.",
                "oval"),
    "circle": ("Click the centre, then the size (Tab types the diameter). The arrow on the button: Smart Circle.",
               "round hole"),
    "text": ("Type the text, pick font and height, click where it goes, or on a circle, arc or line for Text On "
             "Path. The letters are profiles: extrude or emboss them.", "letters font engrave label"),
    "offset_sketch": ("Click curves, including splines (Shift/Ctrl+click toggles one), then type the distance. "
                      "Closed shapes: + outward, − inward. Open curves: + left of the drawing direction, − right. "
                      "Spline offsets are independent sampled splines; tight curves may split or disappear.",
                      "parallel copy inset outset spline"),
    "dimension": ("Click a line, circle, two lines or two points and type the value; a parameter name or formula "
                  "makes it follow the parameters (shown as ƒx).", "size constraint driving"),
    "fix_sketch": ("When what you drew does not make a face: removes doubled lines, joins ends that nearly meet, "
                   "extends lines that stop short, and closes an open outline with one line. One undo step.",
                   "repair close gap open profile face"),
    "auto_constrain": ("Looks for relations the drawing already meets (level, square, equal, at the origin) and then for "
                       "missing dimensions, until nothing can move. Point at a row to see its elements, untick what you do "
                       "not want, then Add. One undo step.", "fully define constrain automatic relations degrees of freedom"),
    "construction": ("Toggle drawing helper lines, or turn the selected curves into construction lines.",
                     "guide helper axis dashed reference"),
}

EXTRA = [
    # files
    Topic("New, Open, Save", "FILE", "Projects are .omacad files with the full history. Open Recent lists the last ones.",
          "Ctrl+N / Ctrl+O / Ctrl+S", "File menu", "project document"),
    Topic("Export 3MF / STL / STEP", "FILE", "All bodies or selected bodies as 3MF (File menu), or right-click a body, "
          "object or selection in the browser (3MF keeps attached multi-colour parts fused on their backing body). Colours "
          "come along: Bambu Studio asks which filament each one gets. For OrcaSlicer, choose the file type with "
          "filament numbers.",
          "", "File menu, browser", "print 3d printer slicer bambu 3mf multicolour cad exchange"),
    Topic("Import 3MF", "FILE", "Brings the bodies of a 3MF file in as steps.", "", "File menu, SOLID › CREATE › Insert",
          "mesh import"),
    # edit and view
    Topic("Undo / Redo", "EDIT & VIEW", "Every change is one step; nothing is lost. Finish or cancel the open tool "
          "first.", "Ctrl+Z / Ctrl+Shift+Z", "Edit menu, right-click", "back revert history"),
    Topic("Fit view, grid, edges, origin", "EDIT & VIEW", "Fit puts the whole model in view. The View menu turns the "
          "grid, feature edges and origin planes and axes on and off.", "F / Home", "View menu", "zoom camera"),
    Topic("Settings", "EDIT & VIEW", "Colours, ribbon layout (labels, grouped dropdowns, button size), curve "
          "smoothness, zoom direction and the AI agent for problem reports.", "Ctrl+,", "Edit menu, ribbon",
          "preferences theme"),
    Topic("Report problem", "HELP", "Describe what is wrong: a screenshot, the model and the log go to the AI agent, "
          "which fixes it.", "F10", "Help menu", "bug feedback error"),
    Topic("Request a change", "HELP", "Ask for a new feature or a change; it is sent to the owner.", "F8", "Help menu",
          "feature wish rfc"),
    # timeline and browser
    Topic("Timeline", "TIMELINE & BROWSER", "Every step in order. Double-click a step to edit it (the model rolls back "
          "to it while you edit). Right-click: rename, suppress, roll back to here, delete. A red step failed: its "
          "tooltip says why. ƒx marks steps driven by parameters.", "", "bottom of the window",
          "history steps edit rollback suppress"),
    Topic("Browser", "TIMELINE & BROWSER", "Bodies, sketches, planes, sections and canvases. The eye or V shows/hides, "
          "F2 renames, right-click for more (export one body, find in timeline ...).", "V / F2", "left side",
          "tree hide show rename"),
    # sketch
    Topic("Constraints", "SKETCH · CONSTRAINTS", "Select elements, then Horizontal, Vertical, Coincident, Parallel, "
          "Perpendicular, Equal, Tangent, Concentric, Midpoint, Symmetric, Center or Fix. Center: choose two "
          "square-cornered rectangles to align their horizontal centres; dimension an edge gap for vertical offset. "
          "Symmetric: two lines or circles mirrored across a "
          "third selected line. Also in an element's right-click menu.", "",
          "SKETCH › CONSTRAINTS", "horizontal vertical parallel perpendicular equal tangent concentric midpoint symmetric center fix lock"),
    Topic("Rectangle", "SKETCH · CREATE", "2-point, centre, rounded and centre-rounded: the arrow on the button picks "
          "the kind and which one the button draws.", "R", "SKETCH › CREATE", "box square rounded"),
    Topic("Typing values while drawing", "SKETCH · CREATE", "While drawing, Tab opens the size fields; type numbers, "
          "parameter names or formulas. Typing a letter lists the parameters starting with it: Up/Down, Enter.",
          "Tab", "while drawing", "dimension input parameter formula"),
    # ways of working
    Topic("Type in the 3D view", "WORKING TIPS", "With a tool open, type a number or a parameter name anywhere over "
          "the model: it goes into the tool's main field. Enter is OK, Esc cancels.", "", "",
          "keyboard value field enter"),
    Topic("Hidden edges", "WORKING TIPS", "While picking edges, X (or holding Alt) picks through the model, for edges "
          "inside a jar or under a shoulder.", "X / Alt", "Fillet, Chamfer", "xray see through inside"),
    Topic("Highlighted buttons", "WORKING TIPS", "Buttons that fit what you selected get an orange border (a profile: "
          "Extrude; a body: Move, Shell; two bodies: Combine).", "", "ribbon", "context suggestion"),
]

_GROUP_ORDER = ["SOLID · CREATE", "SOLID · MODIFY", "SOLID · ASSEMBLE", "SOLID · INSPECT", "SKETCH · CREATE", "SKETCH · MODIFY",
                "SKETCH · CONSTRAINTS", "SKETCH · INSPECT", "FILE", "EDIT & VIEW", "TIMELINE & BROWSER", "HELP",
                "WORKING TIPS"]


def _flat(cids) -> list:
    """Menu entries with submenus (tuples) expanded to their members."""
    out: list = []
    for c in cids:
        out.extend(c[4] if isinstance(c, tuple) else [c])
    return out


def _where(cid: str, tab: str, group: str, dropdown: str = "") -> str:
    parts = [f"{tab} › {group}" + (f" › {dropdown}" if dropdown else "")]
    menu = next((title for title, cids in commands.MENUS if cid in _flat(cids)), None)
    if menu:
        parts.append(f"{menu} menu")
    return ", ".join(parts)


def topics() -> List[Topic]:
    out: List[Topic] = []
    seen = set()
    for tab, groups in (("SOLID", commands.SOLID_GROUPS), ("SKETCH", commands.SKETCH_GROUPS)):
        for group, items in groups:
            for item in items:
                members = [(c, item[1]) for c in item[4]] if isinstance(item, tuple) else [(item, "")]
                if item == "pattern":
                    members += [(c, "Pattern") for c in commands.PATTERNS]
                for cid, dropdown in members:
                    if cid not in commands.COMMANDS or cid in seen:
                        continue
                    seen.add(cid)
                    c = commands.get(cid)
                    more, words = MORE.get(cid, ("", ""))
                    text = c.tip + (". " + more if more else "")
                    out.append(Topic(c.label, f"{tab} · {group}", text, c.shortcut, _where(cid, tab, group, dropdown),
                                     words, cid))
    for menu, cids in (*commands.MENUS, ("Edit", commands.EDIT_MENU), ("View", commands.VIEW_MENU)):
        for cid in _flat(cids):                  # what only a menu has
            if cid is not None and cid not in seen:
                seen.add(cid)
                c = commands.get(cid)
                more, words = MORE.get(cid, ("", ""))
                out.append(Topic(c.label, f"{menu.upper()} MENU", c.tip + (". " + more if more else ""), c.shortcut,
                                 f"{menu} menu", words, cid))
    extra_cids = {"settings"}
    out = [t for t in out if t.cid not in extra_cids] + EXTRA
    return sorted(out, key=lambda t: _GROUP_ORDER.index(t.group) if t.group in _GROUP_ORDER else len(_GROUP_ORDER))


def search(query: str, items: Optional[List[Topic]] = None) -> List[Topic]:
    """Topics where every word of `query` starts a word of the topic ("hole" finds holes, not "whole"); case does not
    matter, and topics whose name matches come first."""
    items = topics() if items is None else items
    query_words = query.lower().split()
    if not query_words:
        return items
    def found_in(text):
        return all(any(w.startswith(q) for w in text.lower().split()) for q in query_words)

    hits = [t for t in items if all(any(w.startswith(q) for w in t.words()) for q in query_words)]
    # best first: the name matches, then the search words (other names for it), then only the text
    return sorted(hits, key=lambda t: 0 if found_in(t.title) else (1 if found_in(t.keywords) else 2))
