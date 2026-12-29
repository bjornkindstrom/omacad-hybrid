"""A game insert in a document: its bodies in one object group that remembers the plan, so the planner can open it again."""
import copy
from typing import List, Optional

import numpy as np

from omacad.model.game_insert import plan as P
from omacad.model.game_insert import solids
from omacad.model.undo import undoable

LAYOUTS = {"box": "In the box", "plates": "On build plates"}
PLATE_GAP = 44.0            # between build plates in the model


class GameInsertMixin:
    """Document methods for game inserts."""

    def is_game_insert_group(self, group_id: str) -> bool:
        return self.game_insert_plan(group_id) is not None

    def game_insert_plan(self, group_id: str) -> Optional[dict]:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og or og.get("kind") != "game_insert":
            return None
        plan = (og.get("params") or {}).get("plan")
        return copy.deepcopy(plan) if plan else None

    def game_insert_layout(self, group_id: str) -> str:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        return ((og or {}).get("params") or {}).get("layout", "box")

    @undoable("Game Insert")
    def put_game_insert(self, plan: dict, layout: str = "box", group_id: Optional[str] = None) -> str:
        """Adds the insert's bodies, or replaces those of `group_id`. Returns the group's id."""
        if layout not in LAYOUTS:
            raise ValueError(f"Unknown layout: {layout}")
        parts = solids.build(plan)
        if not parts:
            raise ValueError("The insert has no trays in the box yet.")
        og = next((g for g in self.object_groups if group_id and g["id"] == group_id), None)
        if og is not None:
            self.clear_group_objects(og)
            og["name"] = plan["name"]
        if layout == "box":
            placed = [(p, solids.in_box(p)) for p in parts]
        else:
            placed = [(p, solid.translate([n * (P.bed(plan)[0] + PLATE_GAP), 0, 0]))
                      for n, plate in enumerate(solids.on_plates(parts, P.bed(plan))) for p, solid in plate]
        bodies = [self._add_insert_part(part, solid) for part, solid in placed]
        self.object_history.sync(self)
        objects = self.object_history.objects
        owners = [next(oid for oid, o in objects.items() if bid in o.body_ids) for bid in bodies]
        for oid, (part, _) in zip(owners, placed):
            self.object_history.names[oid] = objects[oid].name = part.name
        gid = self.create_object_group(plan["name"], owners, kind="game_insert", group_id=group_id,
                                       params={"plan": copy.deepcopy(plan), "layout": layout})
        self.notify_changed()
        return gid

    def _add_insert_part(self, part, solid) -> str:
        mesh = solid.to_mesh64()
        feat = self.import_mesh(part.name, np.asarray(mesh.vert_properties, dtype=float)[:, :3].tolist(),
                                np.asarray(mesh.tri_verts, dtype=int).tolist(), source_file="game insert")
        bid = feat.created_body_id
        self.set_body_color(bid, list(part.color))
        if part.is_lid:
            self.lids.add(bid)
            self.bodies[bid].is_lid = True
        return bid


def export_plates(plan: dict, folder, stem: str) -> List[str]:
    """One 3MF per build plate, in one filament; a plate with labels in two. Returns the files."""
    from pathlib import Path
    from omacad.io.exporter import Exporter
    from omacad.model.document import Document
    out = []
    for n, plate in enumerate(solids.on_plates(solids.build(plan), P.bed(plan)), 1):
        doc = Document()
        for part, solid in plate:
            mesh = solid.to_mesh64()
            feat = doc.import_mesh(part.name, np.asarray(mesh.vert_properties, dtype=float)[:, :3].tolist(),
                            np.asarray(mesh.tri_verts, dtype=int).tolist())
            if part.color in (solids.PAPER, solids.INK):
                doc.set_body_color(feat.created_body_id, list(part.color))
        path = Path(folder) / f"{stem} plate {n}.3mf"
        if not Exporter.export_all_to_3mf(doc, str(path)):
            raise OSError(f"Could not write {path}")
        out.append(str(path))
    return out
