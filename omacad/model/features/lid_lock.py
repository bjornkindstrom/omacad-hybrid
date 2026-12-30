"""The lock of a sliding lid (Box in a Row). The script box_in_a_row.py has its own copy: change both."""
import manifold3d as m3d
import numpy as np

LOCK_SLIT = 1.2     # mm behind a tongue: room for it to bend


def lid_lock(x_back, lid_back, lid_len, chamfer, y_shelf, y_peak, zs, top, clearance):
    """What keeps a sliding lid shut, hidden in the rails: (bumps to add to the box, cuts to make in the lid, where the cuts are),
    or None when the lid is too small for springs that do not break. A slit makes each back corner of the lid a tongue that bends
    in past the bump. `zs`: heights where the rail's outline turns, from the groove's floor; `top`: the lid's upper side."""
    wide = y_shelf - y_peak - clearance / 2.0 + 1.7         # of a tongue: the V in its edge, and 1.7 mm behind it
    long = min(16.0, lid_len * 0.5)
    at = clearance + chamfer + 3.0                          # the bump's middle, from the groove's back
    lever = long - (at - clearance)
    bite = min(0.5, 0.02 * 2.0 * lever ** 2 / (3.0 * wide))     # bends the tongue 2 % at most
    if bite < 0.25 or 2.0 * (y_shelf - clearance - wide - LOCK_SLIT) < 6.0:
        return None

    def bump(reach, play):
        """The rail's own outline moved `reach` in, with a slope on both sides: gentle for the lid's way in, steep on the way out."""
        def ring(x, r):
            y = [y_shelf - r, y_shelf - r, y_peak - r, y_shelf - r, y_shelf - r]
            z = [zs[0] - 0.05 - play, zs[1], zs[2], zs[3], top + play]
            pts = list(zip(y, z)) + [(y_shelf + 0.3, z[0]), (y_shelf + 0.3, z[-1])]
            return [(x, *p) for p in pts]
        x = x_back + at
        return m3d.Manifold.hull_points(np.array(ring(x - 0.2 - 0.6 * reach - play, 0.0) + ring(x - 0.2 - play, reach) + ring(x + 0.2 + play, reach)
                                                 + ring(x + 0.2 + 2.0 * reach + play, 0.0)))
    both = lambda m: m + m.mirror((0, 1, 0))
    inner = y_shelf - clearance - wide
    slit = m3d.Manifold.cube((long + 1.0, LOCK_SLIT, top - zs[0] + 2.0)).translate((lid_back - 1.0, inner - LOCK_SLIT, zs[0] - 1.0))
    return both(bump(clearance + bite, 0.0)), both(slit + bump(clearance + bite + 0.15, 0.15)), (lid_back + long, inner - LOCK_SLIT)
