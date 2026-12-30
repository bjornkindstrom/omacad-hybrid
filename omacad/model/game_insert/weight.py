"""About how much plastic a tray takes, from its sizes and walls only: quick enough to choose between hundreds of them.

Fitted to 350 trays built with all kinds of contents: within 9 % for most of them, and never more than 30 % off."""
from omacad.model.game_insert import plan as P

LID = 1.65                  # mm of plastic over the whole tray: the lid, and the rim it needs
FLOOR = 0.37                # the floor, most of which is holes
OUTER, INNER, ROUND = 1.02, 1.40, 0.96      # thickness of the walls, in walls: thicker at the foot, and where they meet


def plastic(plan, tray, w: float, d: float, h: float) -> float:
    """mm³ for one tray that is w x d x h outside, its lid included."""
    from omacad.model.game_insert import cardfile, design, tokens
    rooms = design.rooms(plan, tray, w, d, h)
    if rooms is None:
        return float("inf")
    inside, wall = P.headroom(plan, tray, h), plan["wall"]
    inner = sum(max(a.x1 - a.x0, a.y1 - a.y0) for a in rooms.walls)
    cradles = sum(2 * (x.w * x.rows + x.d) * min(x.h, inside) for x in rooms.wells
                  if x.fixed and tokens.is_cradled(tray["cells"][x.cell]))
    slopes = sum(P.slope_plastic(tray["cells"][x.cell], x.width, x.depth, inside) for x in rooms.wells if not x.fixed)
    filed = sum(cardfile.plastic(tray["cells"][x.cell], x, inside) for x in rooms.wells if cardfile.is_filed(tray["cells"][x.cell]))
    return filed + slopes + ((LID if tray["lid"] else 0.0) + FLOOR) * w * d + wall * (
        OUTER * 2 * (w + d) * h + INNER * inner * inside + ROUND * cradles)
