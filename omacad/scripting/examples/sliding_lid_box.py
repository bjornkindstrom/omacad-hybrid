"""Omacad script: Box with Sliding Lid - a printable box whose lid slides in from the side you choose and snaps shut.

The same trays as Game Insert makes, as a script of its own: all the geometry is in this file, so you (or an AI) can change
anything. Everything prints as it stands, without supports.

How it is built (all with manifold3d):
- box = rounded rectangles skinned from one height to the next, outside minus hollow. The long sides hold the lid between a
  ledge and a rail, and two bumps in the rails snap behind the lid's tongues;
- bottom = a foot that clicks into the lid of the box below (it needs a large 45° slope), or only a chamfer. Cards want the chamfer:
  on the foot's slope they are carried by their edges alone, with a few mm lost under them;
- lid = a plate with an edge, two tongues that bend, and with the foot also springs in the ends that hold the box above."""
import math

import manifold3d as m3d
import numpy as np

NAME = "Box with Sliding Lid"
OUTPUT_NAME = "Box"
DESCRIPTION = "A box for cards, tokens or small parts. The lid slides in and snaps shut; choose the bottom and how open it is."
FOOT, CHAMFER = "Foot that clicks", "Chamfer"
OWN = "Own size"
PARAMS = [
    {"name": "card", "label": "Cards", "type": "choice", "default": "Own size",
     "choices": ["Own size", "Poker / TCG 63 × 88", "Standard American 57 × 89", "Standard European 59 × 92",
                 "Japanese 59 × 86", "Mini American 41 × 63", "Mini European 44 × 68", "7 Wonders 65 × 100",
                 "Tarot 70 × 120", "Dixit 80 × 120", "Square 70 × 70"],
     "help": "Sets Width and Depth to fit the card, and a bottom that cards lie flat on."},
    {"name": "sleeves", "label": "Sleeves", "type": "choice", "default": "None",
     "choices": ["None", "Thin", "Standard", "Premium"],
     "help": "Room for sleeves around the chosen card: 2 × 3 mm for thin ones, 3 × 4 mm for the others."},
    {"name": "width", "label": "Width", "type": "float", "default": 68.0, "min": 25.0, "max": 230.0, "unit": "mm",
     "help": "Inside, of each compartment, from left to right."},
    {"name": "depth", "label": "Depth", "type": "float", "default": 92.0, "min": 25.0, "max": 230.0, "unit": "mm",
     "help": "Inside, of each compartment, from front to back."},
    {"name": "height", "label": "Height", "type": "float", "default": 20.0, "min": 3.0, "max": 200.0, "unit": "mm",
     "help": "Room for the contents, from where they lie to the lid."},
    {"name": "columns", "label": "Columns", "type": "int", "default": 1, "min": 1, "max": 10},
    {"name": "rows", "label": "Rows", "type": "int", "default": 1, "min": 1, "max": 10},
    {"name": "opens", "label": "Lid slides in from", "type": "choice", "default": "Right",
     "choices": ["Right", "Left", "Front", "Back"], "help": "The finger notches stay in the front wall."},
    {"name": "bottom", "label": "Bottom", "type": "choice", "default": "Foot that clicks",
     "choices": ["Foot that clicks", "Chamfer"],
     "help": "The foot holds stacked boxes together but slopes a lot, so cards do not lie flat. With a chamfer you choose the slope, and the box is lower."},
    {"name": "chamfer", "label": "Chamfer", "type": "float", "default": 1.0, "min": 0.0, "max": 3.0, "step": 0.5, "unit": "mm",
     "help": "Around the bottom, when Bottom is Chamfer. 0 = straight down."},
    {"name": "open_floor", "label": "Open floor", "type": "float", "default": 100.0, "min": 0.0, "max": 100.0, "step": 10.0,
     "unit": "%", "help": "Size of the hole in each compartment's floor. 100 leaves a 7 mm edge, 0 is a whole floor."},
    {"name": "notch", "label": "Finger notch", "type": "choice", "default": "Wall and floor",
     "choices": ["None", "Wall", "Wall and floor"], "help": "In the front wall; with several rows also in the back wall."},
    {"name": "notch_width", "label": "Notch width", "type": "float", "default": 22.0, "min": 10.0, "max": 60.0, "unit": "mm"},
    {"name": "wall", "label": "Wall", "type": "float", "default": 1.6, "min": 0.8, "max": 3.0, "step": 0.1, "unit": "mm",
     "help": "1.6 is four lines from a 0.4 nozzle. Thinner walls give way, and the lid snaps less firmly."},
    {"name": "floor", "label": "Floor", "type": "float", "default": 0.6, "min": 0.4, "max": 4.0, "step": 0.2, "unit": "mm",
     "help": "At least 1.4 with the foot, which has grooves in it."},
    {"name": "lid_beside", "label": "Lid beside the box", "type": "bool", "default": True,
     "help": "Ready to print. Off: slid in and closed."},
]
GUIDE = [
    {"title": "What goes in it", "text": "Choose your cards, and the width and depth are filled in with room for sleeves. For something else: measure it and add 1 mm. "
                                         "The height is that of the pile, and 1 mm more.",
     "params": ["card", "sleeves", "width", "depth", "height"], "only": {"sleeves": {"card": [
         "Poker / TCG 63 × 88", "Standard American 57 × 89", "Standard European 59 × 92", "Japanese 59 × 86", "Mini American 41 × 63",
         "Mini European 44 × 68", "7 Wonders 65 × 100", "Tarot 70 × 120", "Dixit 80 × 120", "Square 70 × 70"]}},
     "picture": {"shapes": [("M90 95L205 125L310 85L195 58z", "#ece6d6"), ("M90 95L205 125V160L90 130z", "#cfc8b4"), ("M205 125L310 85V120L205 160z", "#b9b19c")],
                 "sizes": [{"param": "width", "from": (90, 142), "to": (205, 172)}, {"param": "depth", "from": (205, 172), "to": (310, 132)},
                           {"param": "height", "from": (328, 85), "to": (328, 120)}]}},
    {"title": "Compartments", "text": "Several of the same size, side by side in one box with one lid.", "params": ["columns", "rows"], "view_from": (0, -1, 2)},
    {"title": "The bottom", "text": "The foot holds stacked boxes together. Cards lie flat only on a bottom with a chamfer.",
     "params": ["bottom", "chamfer", "open_floor"], "more": ["floor"], "only": {"chamfer": {"bottom": ["Chamfer"]}}, "view_from": (0, -1, -0.6)},
    {"title": "Taking things out", "text": "The lid slides in and snaps shut. A finger notch makes it easy to lift out a pile.",
     "params": ["opens", "notch", "notch_width"], "more": ["wall", "lid_beside"], "only": {"notch_width": {"notch": ["Wall", "Wall and floor"]}},
     "view_from": (0, -1, 0.6)},
]
EASY_PARAMS = ["card", "sleeves", "width", "depth", "height", "opens", "bottom", "chamfer", "open_floor", "notch", "lid_beside"]
PRESETS = [
    {"label": "Cards", "values": {"card": "Poker / TCG 63 × 88", "sleeves": "Standard", "width": 67.0, "depth": 93.0,
                                  "height": 20.0, "columns": 1, "rows": 1, "bottom": "Chamfer", "chamfer": 1.0,
                                  "open_floor": 100.0, "notch": "Wall and floor"}, "help": "One pile of sleeved cards."},
    {"label": "Small parts", "values": {"card": "Own size", "width": 40.0, "depth": 40.0, "height": 20.0, "columns": 3, "rows": 2, "open_floor": 0.0,
                                        "notch": "None"}, "help": "Closed compartments."},
]

CARDS = {name: tuple(float(v) for v in name.split()[-3::2]) for name in PARAMS[0]["choices"] if name != OWN}
SLEEVES = {"None": (0.33, 0.0, 0.0), "Thin": (0.42, 2.0, 3.0), "Standard": (0.50, 3.0, 4.0),
           "Premium": (0.60, 3.0, 4.0)}      # thickness of a card in its sleeve, and how much wider and longer it gets
CARD_PLAY = 1.0             # a compartment is this much larger than the card

PLATE, NEST = 1.6, 1.6      # the lid's thickness, and how far the foot of the box above goes down into it
SEAT = PLATE + NEST         # the lid's underside is this far below the top edge
RAIL = 1.1                  # how far the rail reaches in over the lid
PLAY = 0.35                 # between the lid and the walls
TONGUE, SLIT = 19.0, 1.0            # the lid's tongues, and the slit behind them: shorter is much stiffer
BROAD, GRIP = 5.2, 4.1      # how wide they are, less when they have to be short, and how far from the tip they are caught
BITE, STEEP = 0.8, math.tan(math.radians(62.0))     # how far the bump in the rail reaches into a tongue, and its side that holds the lid shut
STOUT, STOUT_LONG = 1.8, 15.0       # the box's wall is at most this much thicker inside, just under the lid beside the bump, and how far
FOOT_IN, FOOT_HIGH = 2.5, 1.55      # the foot stands in this much more than the wall, and is straight this high
EDGE = 1.95                 # width of the lid's edge
CATCH, SHORT = 5.0, 2.5     # at most half the length of the bump that holds the box above, and of each when there are two
BEND = 7.0                  # of the spring on each side of the bumps: shorter breaks
ROUND = 3.0                 # outer corners


# ---- shapes ---------------------------------------------------------------------------------------------------------
def outline(w, d, inset, r, segments=6):
    r = max(0.2, r)
    a0, b0, a1, b1 = inset + r, inset + r, w - inset - r, d - inset - r
    pts = []
    for cx, cy, start in ((a1, b1, 0), (a0, b1, 90), (a0, b0, 180), (a1, b0, 270)):
        for i in range(segments + 1):
            a = math.radians(start + 90.0 * i / segments)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts)


def stack(w, d, rings, r):
    """Rounded rectangles [(z, inset)] skinned from one to the next."""
    parts = []
    for ring in zip(rings, rings[1:]):
        flat = [outline(w, d, inset, r - inset) for _z, inset in ring]
        parts.append(m3d.Manifold.hull_points(np.vstack([np.column_stack([o, np.full(len(o), z)])
                                                         for (z, _inset), o in zip(ring, flat)])))
    return union(parts)


def union(parts):
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def block(x0, y0, z0, x1, y1, z1):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def along_x(points, x0, x1):
    """A profile (y, z) drawn out from x0 to x1."""
    return m3d.CrossSection([points], m3d.FillRule.NonZero).extrude(x1 - x0).transform(
        np.array([[0, 0, 1, x0], [1, 0, 0, 0], [0, 1, 0, 0]], dtype=float))


def along_y(points, y0, y1):
    """A profile (x, z) drawn out from y0 to y1."""
    return m3d.CrossSection([points], m3d.FillRule.NonZero).extrude(y1 - y0).transform(
        np.array([[1, 0, 0, 0], [0, 0, 1, y0], [0, 1, 0, 0]], dtype=float))


def turned(solid, w, d, opens):
    """A solid made with the lid's way out to the right, turned so that it points to `opens` in a box of w x d."""
    angle, x, y = {"Right": (0, 0, 0), "Back": (90, w, 0), "Left": (180, w, d), "Front": (270, 0, d)}[opens]
    return solid.rotate([0, 0, angle]).translate([x, y, 0])


def along(w, d, opens):
    """The box's size along the lid's way and across it."""
    return (w, d) if opens in ("Right", "Left") else (d, w)


# ---- the box --------------------------------------------------------------------------------------------------------
def hold(d, wall, notches=(), half=0.0):
    """How one end of the lid holds the foot of the box above: ([middle of each bump], half a bump's length, half the length of
    the spring they sit on). One bump in the middle, or one on each side of the notches that cut through the foot there (their
    middles, and half their width). No bumps when there is no room."""
    longest = (d - 2 * wall) / 2 - 7.5
    clear = lambda at, bump: all(abs(at - (n - d / 2)) > half + bump + 1.0 for n in notches)
    one = min(CATCH, longest - BEND)
    if one < 2.0:
        return [], 0.0, 0.0
    if clear(0.0, one):
        return [d / 2], one, one + BEND
    for at in np.arange(SHORT + 1.0, longest - SHORT - BEND, 0.5):
        if clear(at, SHORT) and clear(-at, SHORT):
            return [d / 2 - at, d / 2 + at], SHORT, at + SHORT + BEND
    return [], 0.0, 0.0


def holds(p, w, d, notches, half):
    """`hold` for the lid's inner end and for the end at its way out."""
    if p["bottom"] != FOOT:
        return [([], 0.0, 0.0)] * 2
    across = along(w, d, p["opens"])[1]
    plain, cut = hold(across, p["wall"]), hold(across, p["wall"], notches, half)
    front, back = cut, cut if p["rows"] > 1 else plain
    return {"Front": [back, front], "Back": [front, back]}.get(p["opens"], [plain, plain])


def corner(slope_in):
    """Radius of the outer corners: round all the way down the slope."""
    return max(ROUND, slope_in + 0.45)


def tongue(wide):
    """(length, width, bite) of the tongues of a lid this wide, and how far the bumps reach into them. A short one is narrower and
    is caught less, or it would break before it bends."""
    long = min(TONGUE, max(wide * 0.4, wide - 10.0))
    broad = BROAD * min(1.0, (long - SLIT - GRIP) / (TONGUE - SLIT - GRIP)) ** 2
    return long, broad, max(0.6, BITE * min(1.0, broad / EDGE))


def shell(w, d, h, wall, floor, chamfer, ends):
    """(outside, hollow) of the box. chamfer None = the foot that clicks."""
    seat, foot, s = h - SEAT, FOOT_HIGH, wall + FOOT_IN
    over = seat + PLATE                         # the top of the lid's plate
    if chamfer is not None:
        foot, s = 0.0, chamfer
    r = corner(s)
    rings = [(0, s + 0.25), (0.25, s), (foot, s)] if chamfer is None else [(0, s)] if s > 0 else []
    outside = stack(w, d, rings + [(foot + s, 0), (h, 0)], r)
    groove = [(s - 1, 0.35), (s, 0.35), (s + 0.6, 0.95), (s, foot), (s - 1, foot)]      # for the bumps on the lid below
    for (middles, bump, _half), profile in zip(ends, (groove, [(w - x, z) for x, z in groove])):
        for y in middles:
            outside -= along_y(profile, y - bump - 0.6, y + bump + 0.6)
    bend = foot + (math.sqrt(2) - 1) * wall     # keeps the slanted part as thick as the wall
    if chamfer is None:
        low = max(bend, floor + 0.01)
        rings = [(floor, s + wall), (low, s + wall), (low + s, wall)]
    else:
        rings = [(floor, wall + bend + s - floor), (bend + s, wall)] if bend + s > floor + 0.01 else [(floor, wall)]
    hollow = stack(w, d, rings + [(h + 1, wall)], r)
    ledge = [(wall - 0.3, seat - 1.75), (wall + 1.05, seat - 0.4), (wall + 1.05, seat), (wall - 0.3, seat)]
    rail = [(wall - 0.3, over - 1.0), (wall + RAIL, over + 0.4), (wall + RAIL, h + 2), (wall - 0.3, h + 2)]
    at, tip = wall + 4.35, wall + PLAY + tongue(w - wall - PLAY - 0.1)[2]     # the bump the lid snaps past: easy in, steep on the way out
    rise = tip - 0.12 - (wall - 0.3)
    bump = m3d.Manifold.hull_points(np.array([(x, y, z) for z in (seat - 0.1, over) for x, y in (
        (at - 0.12 - rise / STEEP, wall - 0.3), (at + 0.12 + rise, wall - 0.3), (at + 0.12, tip - 0.12), (at, tip), (at - 0.12, tip - 0.12))]))
    more = min(STOUT, wall + 0.2)                               # clear of the contents, and 45° under it: no supports
    stout = [(wall - 0.3, seat - 2.7 - more), (wall + more, seat - 2.4), (wall + more, seat), (wall - 0.3, seat)]
    front = along_x(ledge, 0, w) + along_x(rail, 0, w) + bump + along_x(stout, 0, STOUT_LONG)
    hollow -= front + front.mirror([0, 1, 0]).translate([0, d, 0])
    way = [(wall, seat), (wall, over - 0.7), (wall + RAIL, over + 0.4), (wall + RAIL, h + 1)]
    way = way + [(d - y, z) for y, z in reversed(way)]          # the lid's way out through the right side
    return outside, hollow + along_x(way[::-1], w - r, w + 1)


def finger_notch(x, half, reach, z, h, wall):
    """An opening in the front wall from z and up. From below the floor (z < 0) it goes `reach` in with a round end."""
    if z < 0:
        opening = m3d.CrossSection.circle(half, 40).translate([x, reach - half])
        opening += m3d.CrossSection.square([2 * half, max(0.1, reach - half + 1)]).translate([x - half, -1])
    else:
        opening = m3d.CrossSection.square([2 * half, 2 * wall + 4]).translate([x - half, -1])
    lead = min(3.0, half / 2)                   # wider at the top, all the way through the rail
    inner = max(2 * wall, wall + RAIL + 0.1)
    funnel = along_y([(x - half, h - lead), (x + half, h - lead), (x + half + lead + 1, h + 1), (x - half - lead - 1, h + 1)][::-1],
                     -1, inner)
    return opening.extrude(h + 5).translate([0, 0, z]) + funnel


def floor_hole(x, y, wide, deep, floor, share):
    """[a hole of `share` percent of wide x deep], or nothing when it would be too small to be worth it."""
    wide, deep = (size * math.sqrt(share / 100.0) for size in (wide, deep))
    if min(wide, deep) <= 10.0:
        return []
    shape = m3d.CrossSection.square([wide - 6, deep - 6], True).offset(3.0, m3d.JoinType.Round, 2.0, 24)
    return [shape.extrude(floor + 1).translate([x, y, -1])]


def box(p):
    """(solid, width, depth, height, how high the contents lie over the floor, `holds` for its lid) of the box, all outside."""
    wall, clicks = p["wall"], p["bottom"] == FOOT
    chamfer = None if clicks else p["chamfer"]
    floor = max(p["floor"], 1.4) if clicks else p["floor"]
    edge = max(2 * wall + 0.25, wall + RAIL + 0.05)         # from the outside to the contents: clear of the rails
    cw, cd, columns, rows = p["width"], p["depth"], p["columns"], p["rows"]
    w = 2 * edge + columns * cw + (columns - 1) * wall
    d = 2 * edge + rows * cd + (rows - 1) * wall
    slope = FOOT_HIGH + FOOT_IN + wall if clicks else chamfer           # height where the sides are straight
    r = corner(FOOT_IN + wall if clicks else chamfer)
    # how far in the hollow may be, so that square corners go in too: its own corners are rounder higher up on the slope (as in `shell`)
    low = FOOT_IN + 2 * wall if clicks else wall + (math.sqrt(2) - 1) * wall + chamfer - floor
    sharp, k = max(0.2, r - low), 1 - 1 / math.sqrt(2)
    rounder = (max(0.2, r - wall) - sharp) / max(low - wall, 0.01)
    clear = (edge - 0.005 - k * (sharp + low * rounder)) / (1 - k * rounder)
    rest = max(floor, slope + math.sqrt(2) * wall - clear)              # the contents lie here
    h = max(rest + p["height"], slope + 2.0) + SEAT
    half = min(p["notch_width"], cw * 0.5) / 2
    through = p["notch"] == "Wall and floor"
    ends = holds(p, w, d, [edge + i * (cw + wall) + cw / 2 for i in range(columns)] if through else [], half)
    outside, hollow = (turned(m, w, d, p["opens"]) for m in shell(*along(w, d, p["opens"]), h, wall, floor, chamfer, ends))
    top = h - SEAT - 0.4                                    # inner walls end just under the lid
    walls = [block(edge + i * (cw + wall) - wall, 0, 0, edge + i * (cw + wall), d, top) for i in range(1, columns)]
    walls += [block(0, edge + i * (cd + wall) - wall, 0, w, edge + i * (cd + wall), top) for i in range(1, rows)]
    solid = outside - (hollow - union(walls) if walls else hollow)

    reach = min(11.0, cd / 2)
    cut = []
    for i in range(columns):
        x = edge + i * (cw + wall) + cw / 2
        for j in range(rows):
            y, taken = edge + j * (cd + wall), 0.0
            back = rows > 1 and j == rows - 1
            if p["notch"] != "None" and (j == 0 or back):
                one = finger_notch(x, half, edge + reach, -1.0 if through else slope, h, wall)
                cut.append(one.mirror([0, 1, 0]).translate([0, d, 0]) if back else one)
                taken = reach if through else 0.0
            middle = y + (cd - taken if back else cd + taken) / 2
            cut += floor_hole(x, middle, cw - 14.0, cd - taken - 14.0, floor, p["open_floor"])
    return (solid - union(cut) if cut else solid), w, d, h, rest - floor, ends


# ---- the lid --------------------------------------------------------------------------------------------------------
def lid(w, d, wall, ends):
    """The lid, in the box's x and y, with its underside at z = 0, and springs in the `ends` that hold the box above."""
    side = wall + PLAY
    wide, deep, end = w - side - 0.1, d - 2 * side, wall + 2.2

    def ring(inset, z):
        pts = outline(wide, deep - 2 * inset, 0.0, 2.0 - inset) + [0, inset]
        return np.column_stack([pts, np.full(len(pts), z)])
    plate = m3d.Manifold.hull_points(np.vstack([ring(0.0, 0.0), ring(0.0, PLATE - 0.5), ring(1.1, PLATE + 0.6)]))
    plate += m3d.Manifold.hull_points(np.vstack([ring(1.1, PLATE + 0.5), ring(1.1, SEAT - 0.1)]))
    cut = [block(EDGE, EDGE, PLATE, wide - end, deep - EDGE, 9)]
    long, broad, bite = tongue(wide)
    broad = max(EDGE, min(deep / 2 - 5.0, broad))
    deeper = bite + 0.15                        # the room for the bump
    back = (deeper + 0.3) / STEEP
    for m in (block(-1, broad, -1, long - SLIT, broad + SLIT, 9),
              m3d.Manifold.cylinder(10, SLIT, SLIT, 48).translate([long - SLIT, broad + SLIT, -1]),     # round: no corner to crack
              m3d.CrossSection([[(3.82 - back, -1), (4.4 + deeper, -1), (4.4 + deeper, -0.3), (4.1, deeper), (3.82, deeper), (3.82 - back, -0.3)]])
              .extrude(PLATE + 0.75)
              .translate([0, 0, -0.1])):
        cut += [m, m.mirror([0, 1, 0]).translate([0, deep, 0])]
    (inner, inner_bump, a), (outer, outer_bump, b) = ends
    mid, keep = deep / 2, []
    catch = [(EDGE - 0.3, PLATE - 0.05), (EDGE, PLATE + 0.25), (EDGE + 0.65, PLATE + 0.9),
             (EDGE + 0.1, SEAT - 0.1), (EDGE - 0.3, SEAT - 0.1)]
    if inner:
        cut += [block(-1, mid - a + 0.5, -1, 0.75, mid + a - 0.5, 9), block(EDGE, mid - a, -1, EDGE + 1, mid + a, 9)]
        keep += [along_y(catch, y - side - inner_bump, y - side + inner_bump) for y in inner]
    if outer:
        cut += [block(wide - end - 1, mid - b, -1, wide - end, mid + b, 9),
                block(wide - end + 1.2, mid - b + 0.1, -1, wide - end + 2, mid + b - 0.1, 9)]            # a nail pulls here
        catch = [(wide - end + EDGE - x, z) for x, z in catch]
        keep += [along_y(catch, y - side - outer_bump, y - side + outer_bump) for y in outer]
    return union([plate - union(cut), *keep]).translate([side, side, 0])


def fit_card(ctx, p):
    """Width and Depth follow the chosen card; typing another size lets go of the card."""
    if p["card"] == OWN:
        return
    size = [a + more + CARD_PLAY for a, more in zip(CARDS[p["card"]], SLEEVES[p["sleeves"]][1:])]
    if ctx.changed in ("width", "depth") and [p["width"], p["depth"]] != size:
        p["card"] = ctx.adjust("card", OWN, "Cards set to Own size, since you chose another width or depth.")
        return
    for name, value in zip(("width", "depth"), size):
        if p[name] != value:
            p[name] = ctx.adjust(name, value, f"{name.capitalize()} set to {value:g} mm for the card.")
    if ctx.changed == "card" and p["bottom"] == FOOT:
        p["bottom"] = ctx.adjust("bottom", CHAMFER, "Bottom set to Chamfer: on the foot's slope only the cards' edges are held up.")


def run(ctx, params):
    p = dict(params)
    fit_card(ctx, p)
    solid, w, d, h, raised, ends = box(p)
    top = turned(lid(*along(w, d, p["opens"]), p["wall"], ends), w, d, p["opens"])
    top = top.translate([0, d + 8.0, 0] if p["lid_beside"] else [0, 0, h - SEAT])
    ctx.group(ctx.name, [ctx.solid(solid, ctx.name), ctx.solid(top, f"{ctx.name} lid", lid=True)])
    ctx.log(f"Outside: {w:.1f} × {d:.1f} × {h:.1f} mm, lid included.")
    if p["card"] != OWN:
        ctx.log(f"Room for about {int((p['height'] - 1.0) / SLEEVES[p['sleeves']][0])} cards in each pile.")
        if raised > 0.5:
            ctx.log(f"The cards lie on the slope of the bottom, {raised:.1f} mm over the floor. A chamfer of 1 mm lets them lie flat.")
    if hasattr(ctx, "dimension"):
        side = max(2 * p["wall"] + 0.25, p["wall"] + RAIL + 0.05)      # as `edge` in `box`
        ctx.dimension("height", (0, 0, h - SEAT - p["height"]), (0, 0, h - SEAT))
        ctx.dimension("width", (side, 0, h), (side + p["width"], 0, h))
        ctx.dimension("depth", (w, side, h), (w, side + p["depth"], h))
    if max(w, d) > 250.0:
        ctx.log("Larger than a 256 mm build plate.")
