"""A test print of one kind of token: only a low ring with its hole, to see that the token fits before the whole tray is printed."""
from pathlib import Path

import manifold3d as m3d
import numpy as np

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import tokens

HEIGHT, WALL = 2.4, 1.6
FOOT, FREE = 0.4, 0.3       # the first layers are pressed out on the plate: there the hole is this much wider. In a tray it is higher up


def ring(cell) -> m3d.Manifold:
    """The same hole as in the tray, its play included, with a thin wall around it."""
    cell = P.bare(cell)
    play = P.play_of(cell)
    w, d = (v + play for v in P.content_size(cell)[:2])
    hole = tokens.hold(tokens.form_of(cell), w, d, play)
    grown = lambda by: hole.offset(by, m3d.JoinType.Round, 2.0, 48)
    solid = grown(WALL).extrude(HEIGHT) - hole.extrude(HEIGHT + 2).translate([0, 0, -1])
    solid -= grown(FREE).extrude(FOOT + 1).translate([0, 0, -1])
    x0, y0, z0, *_ = solid.bounding_box()
    return solid.translate([-x0, -y0, -z0])


def save(cell, path) -> Path:
    from omacad.io.exporter import Exporter
    from omacad.model.document import Document
    mesh, doc = ring(cell).to_mesh64(), Document()
    doc.import_mesh(f"{cell['name']} fit test", np.asarray(mesh.vert_properties, dtype=float)[:, :3].tolist(),
                    np.asarray(mesh.tri_verts, dtype=int).tolist())
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not Exporter.export_all_to_3mf(doc, str(path)):
        raise OSError(f"Could not write {path}")
    return path
