"""
Omacad - Document Model
Holds active bodies, sketches, origin reference geometry, and timeline.
"""

from dataclasses import dataclass
from typing import Dict, Optional, List, Callable, Tuple, Any, Sequence, Union
from omacad.model.sketch_linked_clearance import follower_walls, link_clearances, push_value
from omacad.model import quality
import copy
import functools
import math
import uuid
import numpy as np
import manifold3d as m3d
from omacad import busy
from omacad.model.features.base import analyse_bodies
from omacad.model.features.lithophane import LithophaneFeature
from omacad.model.features.lip_joint import LipJointFeature
from omacad.model.timeline import (
    PatternFeature, FilletFeature, Body, Timeline, BoxFeature, CylinderFeature, PrismFeature,
    SphereFeature, ExtrudeFeature, EmbossFeature, RevolveFeature, HoleFeature, DeleteBodyFeature, SketchFeature, SplitBodyFeature, ShellFeature, MoveFeature,
    ImportMeshFeature, ThreadFeature, CutThreadFeature, OffsetFaceFeature, HoneycombFeature, ConeFeature, SweepFeature, LoftFeature,
    PipeFeature, WavySlicesFeature, KnurlFeature, JapandiFeature, JointFeature
)
from omacad.model.features.knurl import apply_knurl
from omacad.model.features.japandi import apply_japandi
from omacad.model.sketch import Sketch, SketchPlane, SketchConstraint, SketchCircle, SketchLine
from omacad.model.sketch_types import SOLVER_DIM_TYPES as SOLVER_DIMS
from omacad.model.sketch_solver import solve_sketch, solve_keeping_arcs, relation_holds, SolveResult
from omacad.model import expr as exprlib
from omacad.model.faces import in_plane_edges
from omacad.model.sketch_reference import SketchReferenceMixin, refresh_reference_dimensions


def box_row_outer_height(
    inner_z: float,
    bottom_thickness: float = 2.0,
    wall_thickness: float = 2.0,
    has_lid: bool = False,
    lip_height: float = 6.0,
    clearance: float = 0.2,
) -> float:
    """Computes total outer box height so that clear vertical space from the inside box
    floor to the underside of the lid (or top rim if no lid) equals inner_z exactly."""
    t = wall_thickness if wall_thickness > 1e-4 else 2.0
    tb = bottom_thickness if bottom_thickness > 1e-4 else t
    if has_lid:
        h_lip = lip_height if lip_height > 1e-4 else 6.0
        c = clearance
        return float(tb + inner_z - c / 2.0 + h_lip)
    else:
        return float(tb + inner_z)


def box_row_inner_height(
    outer_h: float,
    bottom_thickness: float = 2.0,
    wall_thickness: float = 2.0,
    has_lid: bool = False,
    lip_height: float = 6.0,
    clearance: float = 0.2,
) -> float:
    """Computes the clear vertical space inside the box from the inside floor to the
    underside of the lid (or top rim if no lid)."""
    t = wall_thickness if wall_thickness > 1e-4 else 2.0
    tb = bottom_thickness if bottom_thickness > 1e-4 else t
    if has_lid:
        h_lip = lip_height if lip_height > 1e-4 else 6.0
        c = clearance
        return float(outer_h - tb + c / 2.0 - h_lip)
    else:
        return float(outer_h - tb)


def undoable(label: str):
    """Marks a Document method as one undo step. Only the outermost call counts (a step that calls other steps is one
    step), and only if it changed something; the whole document state before it is kept."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if self._undo_depth > 0 or self._restoring:
                return fn(self, *args, **kwargs)

            def step():
                self._undo_depth += 1
                before = self.snapshot()
                feature_ids_before = {f.feature_id for f in self.timeline.features}
                bodies_before = {bid: b.manifold for bid, b in self.bodies.items()}
                was_interactive = quality.is_interactive_mode()
                quality.set_interactive_mode(False)     # a real change is built at full quality (coarse is for previews)
                try:
                    result = fn(self, *args, **kwargs)
                    self._finish_object_operation(feature_ids_before, bodies_before)
                    analyse_bodies(self)    # bodies made without a full rebuild: analysed here, off the GUI thread
                    return result
                except Exception:
                    self.restore(before)
                    raise
                finally:
                    quality.set_interactive_mode(was_interactive)
                    self._undo_depth -= 1
                    try:
                        self._push_doc_undo(label, before)
                    except Exception as e:   # never let book-keeping break the operation itself
                        print(f"Undo book-keeping failed for {label}: {e}")
            return busy.run(label, step)
        return wrapper
    return deco


@dataclass
class Parameter:
    """A named value usable in any numeric field: 'width', or a formula such as 'width/2 + 3'."""
    name: str
    expr: str
    comment: str = ""


ORIGIN_GROUPS = {"axis": "axes", "plane": "planes"}   # kind -> key in Document.origin_vis


def default_origin_vis() -> Dict[str, object]:
    """Axes shown, planes hidden (they only appear while picking a plane), as before this was configurable."""
    return {"all": True, "axes": {"X": True, "Y": True, "Z": True}, "planes": {"XY": False, "XZ": False, "YZ": False}}


class Document(SketchReferenceMixin):
    """The root CAD model document."""

    def __init__(self, name: str = "Omacad - Untitled"):
        self.name: str = name
        self.units: str = "mm"
        self.bodies: Dict[str, Body] = {}
        self.sketches: Dict[str, Sketch] = {}
        self.timeline: Timeline = Timeline()
        from omacad.model.object_history import ObjectHistory
        self.object_history = ObjectHistory()
        self.auto_include_edges: bool = True   # sketching on a face includes its outline as sketch lines

        # Origin reference planes
        self.origin_planes = {
            "XY": SketchPlane.create_named("XY"),
            "XZ": SketchPlane.create_named("XZ"),
            "YZ": SketchPlane.create_named("YZ"),
        }

        # Construction (offset) planes: id -> dict(name, origin, normal, visible); absolute, not associative
        self.construction_planes: Dict[str, dict] = {}

        # What the 3D view shows of the origin: master switch, the three axes and the three planes (view state, saved)
        self.origin_vis: Dict[str, object] = default_origin_vis()

        # Saved section views: id -> dict(name, origin, normal, offset, flip, active); at most one is active
        self.sections: Dict[str, dict] = {}

        # Custom body colors: body_id -> [r, g, b, a]
        self.body_colors: Dict[str, List[float]] = {}
        # Bodies the user made construction bodies (dull, see-through, never picked)
        self.construction_bodies: set = set()

        # Canvases / calibrated reference images: id -> dict(name, plane_id, image_data, width_mm, height_mm, origin_uv, rotation_deg, opacity, visible)
        self.canvases: Dict[str, dict] = {}
        # Starred values in named groups (Björn #110): [{"name": ..., "items": [["parameter", fid, key] |
        # ["dimension", sketch_id, dim_id] | ["text", sketch_id, entity_id], ...]}, ...]
        self.favorites: List[dict] = []

        # Object groups in the browser (Björn #149, #150, #151): [{"id": ..., "name": ..., "objects": [...], "visible": bool}]
        self.object_groups: List[dict] = []
        # Lid bodies (can be quickly hidden/shown in viewport HUD) (Björn #151)
        self.lids: set = set()
        # Bodies printed as parts of another body's object (e.g. a yellow inlay in a black film): part id -> main id.
        # 3MF export writes the main body and its parts as one object with one component per body.
        self.print_parts: Dict[str, str] = {}

        # Active sketch when in Sketch Mode
        self.active_sketch: Optional[Sketch] = None

        # Selection state
        self.selected_body_ids: List[str] = []
        self.selected_profile: Optional[Tuple[str, int]] = None  # (sketch_id, profile_idx)
        self.selected_extra: List[Tuple[str, int]] = []           # more profiles added with Shift+click

        # Undo / redo of sketch edits: entries are (sketch_id, snapshot_dict)
        self.parameters: List[Parameter] = []
        self.step_states: dict = {}
        self.step_breps: dict = {}           # B-rep bodies' shapes before each step (Pattern copies them exactly)
        self.last_message: str = ""  # feedback from the last constraint/dimension operation
        self.last_conflicts = None  # (sketch id, clashing element ids, time) after a constraint was refused
        self.conflict_offer = None  # what could be replaced so a refused relation/dimension fits (_conflict_offer)
        # Undo / redo: ("sketch", sketch_id, snapshot) for edits inside a sketch, ("doc", label, snapshot) for everything else
        self.undo_stack: List[tuple] = []
        self.redo_stack: List[tuple] = []
        self._undo_depth = 0
        self._restoring = False
        self.history_listeners: List[Callable[[], None]] = []   # told when the undo/redo stacks change

        # Callbacks
        self.change_listeners: List[Callable[[], None]] = []

    def add_change_listener(self, listener: Callable[[], None]) -> None:
        if listener not in self.change_listeners:
            self.change_listeners.append(listener)

    def notify_changed(self) -> None:
        for sketch in self.sketches.values():
            refresh_reference_dimensions(sketch)
        self.object_history.sync(self)
        if busy.in_worker():        # listeners are the UI, which belongs to the main thread and waits for the end
            busy.defer(id(self), self.notify_changed)
            return
        for listener in self.change_listeners:
            try:
                listener()
            except Exception as e:
                print(f"Error in document change listener: {e}")

    def _finish_object_operation(self, previous_ids, previous_bodies):
        """Capture real outputs even for tools which execute before entering replay."""
        new = [f for f in self.timeline.features if f.feature_id not in previous_ids]
        if not new:
            return
        history = self.object_history
        if len(new) == 1:
            feat = new[0]
            touched = list(getattr(feat, '_last_body_outputs', []))
            if touched:
                history.outputs[feat.feature_id] = touched
            if feat.feature_type in ('extrude', 'revolve', 'sweep', 'pipe', 'loft', 'hole', 'fillet'):
                feat.target_body_ids = [bid for bid in touched if bid in getattr(feat, '_last_body_inputs', previous_bodies)]
            history.owners.pop(feat.feature_id, None)
        pending = history.insert_after
        if pending:
            oid, anchor = pending
            history.insert_after = None
            anchor_index = history.index(self, anchor)
            available = self.step_states.get(anchor_index + 1, {}) if anchor_index is not None else {}
            for feature in new:
                if any(bid not in available for bid in history.body_inputs(feature)):
                    raise ValueError('This operation needs a body created after the insertion point')
            self.timeline.features = [f for f in self.timeline.features if f.feature_id not in {n.feature_id for n in new}]
            index = history.index(self, anchor)
            if index is None:
                raise ValueError('Insertion source no longer exists')
            self.timeline.features[index + 1:index + 1] = new
            history.markers.pop(oid, None)
            self.timeline.marker_index = len(self.timeline.features)
            self.timeline.clear_cache()
            self.timeline.recompute(self)
        history.sync(self)
        if self.timeline._place_linked_objects(history):
            self.timeline.recompute(self)     # the original got a new step: its links copy the new result
        history.active_id = history.owners[new[-1].feature_id]
        if history.target_object_id is not None:
            history.target_object_id = history.active_id
        self.notify_changed()

    # ---- Undo / redo ------------------------------------------------------------
    UNDO_LIMIT = 200       # edits inside sketches
    DOC_UNDO_LIMIT = 100   # whole-document steps

    def snapshot(self) -> dict:
        """The whole document state as plain data. Big read-only data (imported meshes) is shared, not copied."""
        from omacad.io.exporter import Exporter
        data = Exporter.document_to_dict(self)
        memo = {}
        for f in data["timeline"]:
            for key in ("vertices", "triangles"):
                if key in f:
                    memo[id(f[key])] = f[key]
        return copy.deepcopy(data, memo)

    @staticmethod
    def _unchanged_steps(now: dict, then: dict) -> int:
        """How many steps from the start are the same in two snapshots, with everything they read besides the
        timeline: undo and redo keep those steps and their checkpoints instead of building them again."""
        shared = ("construction_planes", "parameters", "units", "curve_segments", "active_sketch")
        a, b = now.get("object_history", {}), then.get("object_history", {})
        if (any(now.get(k) != then.get(k) for k in shared) or now.get("active_sketch") is not None
                or a.get("markers") != b.get("markers")):
            return 0
        count = 0
        for old, new in zip(now["timeline"], then["timeline"]):
            fid = new.get("feature_id")
            if old != new or any(a.get(k, {}).get(fid) != b.get(k, {}).get(fid) for k in ("owners", "dependencies")):
                break
            count += 1
        return count

    def restore(self, snapshot: dict, keep_steps: int = 0) -> None:
        """Puts the document back to a snapshot, in place (same object, same listeners), and rebuilds the bodies.
        `keep_steps`: that many first steps are the same now (`_unchanged_steps`) and are not built again."""
        from omacad.io.exporter import Exporter
        memo = {}
        for f in snapshot.get("timeline", []):
            for key in ("vertices", "triangles"):
                if key in f:
                    memo[id(f[key])] = f[key]
        data = copy.deepcopy(snapshot, memo)
        self._restoring = True
        try:
            Exporter.apply_dict(self, data, keep_steps)
        finally:
            self._restoring = False

    def _history_changed(self) -> None:
        for fn in self.history_listeners:
            try:
                fn()
            except Exception as e:
                print(f"Error in history listener: {e}")

    def _push_doc_undo(self, label: str, before: dict) -> bool:
        if before == self.snapshot():
            return False
        self.undo_stack.append(("doc", label, before))
        del self.undo_stack[:-(self.UNDO_LIMIT + self.DOC_UNDO_LIMIT)]
        self.redo_stack.clear()
        self._history_changed()
        return True

    def record_sketch_change(self, sketch: Sketch, before: dict) -> bool:
        """Call after mutating a sketch with `before = sketch.to_dict()` taken first.
        Pushes an undo step only if something actually changed."""
        if before == sketch.to_dict():
            return False
        self.conflict_offer = None          # the sketch changed: an earlier offer no longer fits it
        self.undo_stack.append(("sketch", sketch.sketch_id, before))
        del self.undo_stack[:-(self.UNDO_LIMIT + self.DOC_UNDO_LIMIT)]
        self.redo_stack.clear()
        self._history_changed()
        return True

    def _swap_state(self, source: List, target: List) -> Optional[str]:
        while source:
            entry = source.pop()
            if entry[0] == "doc":
                _, label, snap = entry
                now = self.snapshot()
                target.append(("doc", label, now))
                self.restore(snap, self._unchanged_steps(now, snap))
                return label
            _, sketch_id, snap = entry
            sketch = self.sketches.get(sketch_id)
            if sketch is None:
                continue
            target.append(("sketch", sketch_id, sketch.to_dict()))
            sketch.restore_from_dict(snap)
            self.timeline.recompute(self)
            self.notify_changed()
            return sketch.name
        return None

    def placement_after(self, feature_id: str) -> Optional[np.ndarray]:
        """Where the object of a step has been moved since that step: the 4x4 matrix of the later Move steps of the
        same object (up to the replay marker), or None when it has not moved. A sketch, the edges a Fillet rounds
        or what a step added are shown with it, where the body is now, not where it was then."""
        history = self.object_history
        index = history.index(self, feature_id)
        owner = history.owners.get(feature_id)
        if index is None or owner is None:
            return None
        m = np.eye(4)
        for f in self.timeline.features[index + 1:self.timeline.marker_index]:
            applied = getattr(f, "applied", None)
            if (f.feature_type in ("move", "joint") and not getattr(f, "copy_body", False) and not f.suppressed and not f.error
                    and applied is not None and history.owners.get(f.feature_id) == owner):
                m = applied @ m
        return None if np.allclose(m, np.eye(4), atol=1e-9) else m

    def sketch_placement(self, sketch_id: str) -> Optional[np.ndarray]:
        """`placement_after` the step of a finished sketch."""
        fid = next((f.feature_id for f in self.timeline.features
                    if f.feature_type == "sketch" and f.sketch.sketch_id == sketch_id), None)
        return self.placement_after(fid) if fid else None

    def step_changes(self, index: int):
        """(added, removed) material of timeline step `index` as manifolds (None where nothing), from the body
        states recorded before and after it. Steps beyond the replay marker have no states and give (None, None)."""
        before, after = self.step_states.get(index), self.step_states.get(index + 1)
        if before is None or after is None:
            return None, None
        added, removed = [], []
        for bid in set(before) | set(after):
            a, b = after.get(bid), before.get(bid)
            if a is None:
                removed.append(b)
            elif b is None:
                added.append(a)
            else:
                added.append(a - b)
                removed.append(b - a)
        def merge(parts):
            parts = [p for p in parts if not p.is_empty()]
            return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add) if parts else None
        return merge(added), merge(removed)

    def step_at_point(self, point, tol: float = 0.4) -> Optional[int]:
        """Index of the latest timeline step whose added or removed material touches `point` (a point on a
        body surface): the step that made that surface. None if no step claims it."""
        probe = m3d.Manifold.cube((tol, tol, tol), True).translate(tuple(float(c) for c in point))
        for i in range(len(self.timeline.features) - 1, -1, -1):
            if self.timeline.features[i].feature_type in ("sketch", "pattern"):
                continue
            for part in self.step_changes(i):
                if part is not None and not (probe ^ part).is_empty():
                    return i
        return None

    def undo(self) -> Optional[str]:
        name = busy.run("Undoing", lambda: self._swap_state(self.undo_stack, self.redo_stack))
        self._history_changed()
        return name

    def redo(self) -> Optional[str]:
        name = busy.run("Redoing", lambda: self._swap_state(self.redo_stack, self.undo_stack))
        self._history_changed()
        return name

    @staticmethod
    def _entry_label(entry) -> str:
        return entry[1] if entry[0] == "doc" else "Sketch Edit"

    def undo_label(self) -> Optional[str]:
        return self._entry_label(self.undo_stack[-1]) if self.undo_stack else None

    def redo_label(self) -> Optional[str]:
        return self._entry_label(self.redo_stack[-1]) if self.redo_stack else None

    @undoable("Box")
    def add_box(self, length: float, width: float, height: float, center: Any = False, name: Optional[str] = None,
                plane_origin: Any = None, plane_normal: Any = None, plane_u: Any = None, plane_v: Any = None,
                wall_thickness: float = 0.0, outer_round: float = 0.0, outer_round_kind: str = "fillet",
                inner_round: float = 0.0, inner_round_kind: str = "fillet", taper_angle: float = 0.0,
                translation: Any = None, lip_height: float = 0.0, lip_step: float = 0.0,
                bottom_thickness: float = 0.0, honeycomb: bool = False, honeycomb_size: float = 4.0,
                honeycomb_wall: float = 1.2, honeycomb_margin: float = 2.0, is_lid: bool = False,
                clearance: float = 0.2, lid_top: float = 2.0, tab_size: float = 4.0, snap_size: float = 0.6,
                slot_length: float = 0.0, slot_width: float = 0.0) -> Body:
        feat_id = self._feature_id("box")
        feat_name = name or f"Box {len([f for f in self.timeline.features if f.feature_type == 'box']) + 1}"
        feat = BoxFeature(feat_id, feat_name, length, width, height, center,
                          plane_origin=plane_origin, plane_normal=plane_normal, plane_u=plane_u, plane_v=plane_v,
                          wall_thickness=wall_thickness, outer_round=outer_round, outer_round_kind=outer_round_kind,
                          inner_round=inner_round, inner_round_kind=inner_round_kind, taper_angle=taper_angle,
                          translation=translation, lip_height=lip_height, lip_step=lip_step,
                          bottom_thickness=bottom_thickness, honeycomb=honeycomb, honeycomb_size=honeycomb_size,
                          honeycomb_wall=honeycomb_wall, honeycomb_margin=honeycomb_margin, is_lid=is_lid,
                          clearance=clearance, lid_top=lid_top, tab_size=tab_size, snap_size=snap_size,
                          slot_length=slot_length, slot_width=slot_width)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    @undoable("Cylinder")
    def add_cylinder(self, radius: float, height: float, center: Any = False, name: Optional[str] = None,
                     plane_origin: Any = None, plane_normal: Any = None, plane_u: Any = None, plane_v: Any = None,
                     wall_thickness: float = 0.0, outer_round: float = 0.0, outer_round_kind: str = "fillet",
                     inner_round: float = 0.0, inner_round_kind: str = "fillet", taper_angle: float = 0.0,
                     translation: Any = None) -> Body:
        feat_id = self._feature_id("cylinder")
        feat_name = name or f"Cylinder {len([f for f in self.timeline.features if f.feature_type == 'cylinder']) + 1}"
        feat = CylinderFeature(feat_id, feat_name, radius, height, center,
                               plane_origin=plane_origin, plane_normal=plane_normal, plane_u=plane_u, plane_v=plane_v,
                               wall_thickness=wall_thickness, outer_round=outer_round, outer_round_kind=outer_round_kind,
                               inner_round=inner_round, inner_round_kind=inner_round_kind, taper_angle=taper_angle,
                               translation=translation)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    @undoable("Prism")
    def add_prism(self, across_flats: float, height: float, sides: int = 6, center: Any = False,
                  name: Optional[str] = None, **params) -> Body:
        """A regular prism (hexagon by default), with the same options as `add_cylinder`."""
        feat_id = self._feature_id("prism")
        label = "Hexagon" if int(sides) == 6 else "Prism"
        feat_name = name or f"{label} {len([f for f in self.timeline.features if f.feature_type == 'prism']) + 1}"
        feat = PrismFeature(feat_id, feat_name, across_flats, height, center, sides=sides, **params)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    @undoable("Cone")
    def add_cone(self, radius: float, top_radius: float, height: float, center: Any = False, name: Optional[str] = None,
                 **params) -> Body:
        """A cone (top radius 0) or frustum, placed like a Cylinder (Björn #46)."""
        feat_id = self._feature_id("cone")
        feat_name = name or f"Cone {len([f for f in self.timeline.features if f.feature_type == 'cone']) + 1}"
        feat = ConeFeature(feat_id, feat_name, radius, height, center, top_radius=top_radius, **params)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    def _add_body_step(self, feat) -> Any:
        """Adds a step that makes or changes bodies, builds it and hides the sketches it used."""
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @undoable("Sweep")
    def add_sweep(self, sketch_id: str, profile_idx: int, path, operation: str = "new_body", twist: float = 0.0,
                  extra_profiles=None):
        """Sweep a profile (and more profiles of the same sketch) along a path: path = (sketch id, [entity ids])."""
        n = len([f for f in self.timeline.features if f.feature_type == "sweep"]) + 1
        return self._add_body_step(SweepFeature(self._feature_id("sweep"), f"Sweep {n}", sketch_id, profile_idx,
                                                path, operation, twist, extra_profiles))

    @undoable("Pipe")
    def add_pipe(self, path, diameter: float, thickness: float = 0.0, operation: str = "new_body"):
        n = len([f for f in self.timeline.features if f.feature_type == "pipe"]) + 1
        return self._add_body_step(PipeFeature(self._feature_id("pipe"), f"Pipe {n}", path, diameter, thickness,
                                               operation))

    @undoable("Loft")
    def add_loft(self, profiles, operation: str = "new_body", twist: float = 0.0, smooth: bool = False):
        """Loft through profiles [(sketch id, profile index), ...] in that order."""
        sections = [LoftFeature.section_ref(self, sid, idx) for sid, idx in profiles]
        n = len([f for f in self.timeline.features if f.feature_type == "loft"]) + 1
        return self._add_body_step(LoftFeature(self._feature_id("loft"), f"Loft {n}", sections, operation, twist, smooth=smooth))

    @undoable("Sphere")
    def add_sphere(self, radius: float, name: Optional[str] = None, translation: Any = None, **params) -> Body:
        feat_id = self._feature_id("sphere")
        feat_name = name or f"Sphere {len([f for f in self.timeline.features if f.feature_type == 'sphere']) + 1}"
        feat = SphereFeature(feat_id, feat_name, radius, translation=translation, **params)
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    @undoable("Lithophane")
    def add_lithophane(self, name: Optional[str] = None, translation: Any = None, **params) -> Body:
        """A picture as a lit wall; `params` are LithophaneFeature.PARAMS (image_data from encode_picture)."""
        feat_id = self._feature_id("lithophane")
        n = len([f for f in self.timeline.features if f.feature_type == "lithophane"]) + 1
        feat = LithophaneFeature(feat_id, name or f"Lithophane {n}", translation=translation, **params)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return self.bodies[f"body_{feat_id}"]

    @undoable("Thread")
    def add_thread(
        self,
        diameter: float,
        pitch: float,
        length: float,
        is_female: bool = False,
        clearance: float = 0.0,
        profile: str = "trapezoidal_45",
        taper_lead_in: bool = True,
        taper_turns: float = 0.75,
        target_body_id: Optional[str] = None,
        operation: str = "new_body",
        name: Optional[str] = None,
        plane_origin: Any = None,
        plane_normal: Any = None,
        plane_u: Any = None,
        plane_v: Any = None,
        anchor: str = "bottom",
        anchor_gap: float = 0.0,
        host_length: Optional[float] = None,
        follow_host: bool = False,
        host_offset: float = 0.0,
        run_out: bool = False,
        exprs: Optional[Dict[str, str]] = None,
    ) -> Optional[Body]:
        feat_id = self._feature_id("thread")
        feat_name = name or f"Thread {len([f for f in self.timeline.features if f.feature_type == 'thread']) + 1}"
        feat = ThreadFeature(
            feat_id,
            feat_name,
            diameter=diameter,
            pitch=pitch,
            length=length,
            is_female=is_female,
            clearance=clearance,
            profile=profile,
            taper_lead_in=taper_lead_in,
            taper_turns=taper_turns,
            target_body_id=target_body_id,
            operation=operation,
            plane_origin=plane_origin,
            plane_normal=plane_normal,
            plane_u=plane_u,
            plane_v=plane_v,
            anchor=anchor,
            anchor_gap=anchor_gap,
            host_length=host_length,
            follow_host=follow_host,
            host_offset=host_offset,
            run_out=run_out,
        )
        if exprs:
            feat.exprs = {k: v for k, v in exprs.items() if v}
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        if target_body_id and target_body_id in self.bodies and operation != "new_body":
            return self.bodies[target_body_id]
        body_id = f"body_{feat_id}"
        return self.bodies.get(body_id)

    @undoable("Cut Thread")
    def cut_thread(
        self,
        target_body_id: Union[str, Sequence[str]],
        pin_body_id: str,
        pitch: float = 2.0,
        profile: str = "trapezoidal_45",
        clearance: float = 0.2,
        chamfer: float = 1.0,
        keep_screw: bool = True,
        taper_lead_in: bool = True,
        exprs: Optional[Dict[str, str]] = None,
        target_body_ids: Optional[Sequence[str]] = None,
    ) -> Optional[CutThreadFeature]:
        """Thread a placed cylinder pin, cut it into one or more target bodies, and apply clearance + chamfer."""
        raw_ids = (
            list(target_body_ids)
            if target_body_ids is not None
            else (list(target_body_id) if isinstance(target_body_id, (list, tuple, set)) else [target_body_id])
        )
        ids = [bid for bid in dict.fromkeys(raw_ids) if bid in self.bodies and bid != pin_body_id]
        if not ids or pin_body_id not in self.bodies:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "cut_thread"]) + 1
        feat = CutThreadFeature(
            self._feature_id("cut_thread"),
            f"Cut Thread {n}",
            ids[0],
            pin_body_id,
            pitch=pitch,
            profile=profile,
            clearance=clearance,
            chamfer=chamfer,
            keep_screw=keep_screw,
            taper_lead_in=taper_lead_in,
            target_body_ids=ids,
        )
        if exprs:
            feat.exprs = {k: v for k, v in exprs.items() if v}
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat


    def refresh_sketch_references(self, sketch: Sketch, body_ids=None) -> None:
        """Face outlines of the bodies that exist now (or only `body_ids`), so regions bounded by them can be profiles."""
        if body_ids is None:
            if getattr(sketch, "parent_body_id", None) and sketch.parent_body_id in self.bodies:
                bodies = [self.bodies[sketch.parent_body_id]]
            else:
                bodies = list(self.bodies.values())
        else:
            bodies = [self.bodies[b] for b in body_ids if b in self.bodies]
        sketch.reference_segments = in_plane_edges(bodies, sketch.plane)
        sketch.solve_profiles()

    def _feature_id(self, prefix: str) -> str:
        """A new step id: "<prefix>_<n>", never one already in the history (ids counted from the length repeat after a delete)."""
        taken = {f.feature_id for f in self.timeline.features}
        n = len(self.timeline.features) + 1
        while f"{prefix}_{n}" in taken:
            n += 1
        return f"{prefix}_{n}"

    def _sketch_id(self):
        """A new sketch id and its number, unused by open sketches and by sketch steps rolled back or suppressed."""
        taken = set(self.sketches) | {f.sketch.sketch_id for f in self.timeline.features if f.feature_type == "sketch"}
        n = len(self.sketches) + 1
        while f"sketch_{n}" in taken:
            n += 1
        return f"sketch_{n}", n

    @undoable("Start Sketch")
    def start_sketch(self, plane_name: str = "XY") -> Sketch:
        plane = self.origin_planes.get(plane_name.upper(), self.origin_planes["XY"])
        sketch_id, n = self._sketch_id()
        sketch = Sketch(sketch_id, f"Sketch {n}", plane)
        self.refresh_sketch_references(sketch)
        self.active_sketch = sketch
        self.sketches[sketch_id] = sketch
        self.notify_changed()
        return sketch

    @undoable("Start Sketch")
    def start_sketch_on_plane(self, plane: SketchPlane) -> Sketch:
        """Starts a sketch on an arbitrary plane (origin plane or body face)."""
        sketch_id, n = self._sketch_id()
        sketch = Sketch(sketch_id, f"Sketch {n}", plane)
        face = getattr(plane, "face", None)
        if face is not None:
            from omacad.model.sketch_rotate import face_centroid
            sketch.face_center = face_centroid(plane, face.tris)
        if face is not None and getattr(face, "body_id", None):
            sketch.parent_body_id = face.body_id
        self.refresh_sketch_references(sketch)
        if getattr(plane, "name", "") == "FACE" and self.auto_include_edges:
            sketch.include_reference_edges()   # the face outline can be used like drawn lines (offset, snap, draw on)
        self.active_sketch = sketch
        self.sketches[sketch_id] = sketch
        self.notify_changed()
        return sketch

    @undoable("Face to Sketch")
    def face_to_sketch(self, face):
        """A flat body face as a sketch (its outline, holes included) so it can be extruded like any
        profile: pull it into the body to cut a pocket, or out to build up. Returns (sketch, profile
        index). The same face reuses its sketch."""
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        plane = SketchPlane.from_face(face.normal, face.origin)
        o = np.asarray(plane.origin, dtype=float)
        ua, va = np.asarray(plane.u_axis, dtype=float), np.asarray(plane.v_axis, dtype=float)
        tris = [Polygon([(float((p - o) @ ua), float((p - o) @ va)) for p in tri]) for tri in face.tris]
        shape = unary_union([t for t in tris if t.is_valid and t.area > 0]).buffer(0)
        if shape.geom_type == "MultiPolygon":
            shape = max(shape.geoms, key=lambda g: g.area)
        shape = shape.simplify(1e-6)
        c = shape.representative_point()
        key = (round(float(face.normal[0]), 4), round(float(face.normal[1]), 4), round(float(face.normal[2]), 4),
               round(float(np.dot(face.normal, face.origin)), 3), round(shape.area, 2), round(c.x, 2), round(c.y, 2))

        def best_profile(sk):
            return min(range(len(sk.profiles)), key=lambda i: abs(sk.profiles[i].area - shape.area)) if sk.profiles else None

        for sk in self.sketches.values():
            if sk.face_key == key and sk.profiles:
                return sk, best_profile(sk)
        n = len([k for k in self.sketches.values() if k.face_key]) + 1
        sketch_id, _ = self._sketch_id()
        sk = Sketch(sketch_id, f"Face {n}", plane)
        sk.face_key = key
        from omacad.model.sketch_rotate import face_centroid
        sk.face_center = face_centroid(plane, face.tris)
        if getattr(face, "body_id", None):
            sk.parent_body_id = face.body_id
        sk.visible = False  # a helper: it only supplies the outline for extruding
        self.refresh_sketch_references(sk)
        sk.add_loop(list(shape.exterior.coords)[:-1])
        for ring in shape.interiors:
            sk.add_loop(list(ring.coords)[:-1])
        self.sketches[sketch_id] = sk
        self.timeline.add_feature(SketchFeature(f"feat_{sketch_id}", sk.name, sk))
        self.notify_changed()
        return sk, best_profile(sk)

    @staticmethod
    def _sketches_used_by(feat) -> list:
        """Sketches a step reads besides its `sketch_id`: a Sweep's or Pipe's path, a Loft's profiles."""
        out = []
        path = getattr(feat, "path", None)
        if isinstance(path, tuple) and path:
            out.append(path[0])
        out += [s[0] for s in getattr(feat, "sections", None) or []]
        return out

    def hide_used_sketches(self) -> None:
        """Sketches that already made a solid (extrude/revolve/sweep/loft/pipe) are hidden so they stop cluttering
        the view; the eye in the browser shows them again."""
        used = {getattr(f, "sketch_id", None) for f in self.timeline.features
                if f.feature_type in ("extrude", "revolve", "emboss", "sweep")}
        for f in self.timeline.features:
            if f.feature_type in ("sweep", "pipe", "loft"):
                used.update(self._sketches_used_by(f))
        for sk in self.sketches.values():
            if sk.sketch_id in used and sk is not self.active_sketch:
                sk.visible = False

    @undoable("Finish Sketch")
    def finish_sketch(self) -> Optional[Sketch]:
        if not self.active_sketch:
            return None
        sketch = self.active_sketch
        self.active_sketch = None
        # Add to timeline if not already there
        feat_id = f"feat_{sketch.sketch_id}"
        if not any(f.feature_id == feat_id for f in self.timeline.features):
            feat = SketchFeature(feat_id, sketch.name, sketch)
            self.timeline.add_feature(feat)
        else:
            # an existing sketch was edited: everything built on it must follow
            self.timeline.recompute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return sketch

    @undoable("Duplicate Sketch")
    def duplicate_sketch(self, sketch_id: str) -> Optional[Sketch]:
        """A copy of a finished sketch on the same plane, as a new step at the end of the history (Björn #65);
        move or edit it afterwards like any sketch."""
        src = self.sketches.get(sketch_id)
        if src is None or src is self.active_sketch:
            return None
        new_id, _n = self._sketch_id()
        data = dict(src.to_dict(), sketch_id=new_id, name=f"{src.name} (copy)")
        sketch = Sketch.from_dict(data)
        sketch.visible = True
        sketch.solve_profiles()
        self.sketches[new_id] = sketch
        self.timeline.add_feature(SketchFeature(f"feat_{new_id}", sketch.name, sketch))
        self.notify_changed()
        return sketch

    @undoable("Copy Sketch to Plane")
    def add_linked_sketch(self, source_sketch_id: str, target_plane_spec: Any, scale: float = 1.0, name: Optional[str] = None) -> Optional[Sketch]:
        """Creates an associative / parametric copy of a sketch on another plane with optional scale."""
        src = self.sketches.get(source_sketch_id)
        if src is None:
            return None
        from omacad.model.features.linked_sketch import LinkedSketchFeature
        new_id, n = self._sketch_id()
        feat_id = self._feature_id("linked_sk")
        feat_name = name or f"{src.name} (linked copy)"
        feat = LinkedSketchFeature(feat_id, feat_name, source_sketch_id, new_id, target_plane_spec, scale=scale)
        self.timeline.add_feature(feat)
        self.timeline.recompute(self)
        self.notify_changed()
        return self.sketches.get(new_id)

    @undoable("Scale Sketch")
    def scale_sketch(self, sketch_id: str, scale: float, pivot=(0.0, 0.0), entity_ids=None) -> bool:
        """Scales sketch entities and dimensions in place."""
        sketch = self.sketches.get(sketch_id)
        if not sketch:
            return False
        from omacad.model.sketch_scale import scale_sketch_entities
        ids = entity_ids if entity_ids is not None else [e.entity_id for e in sketch.entities]
        before = sketch.to_dict()
        scale_sketch_entities(sketch, ids, scale, pivot)
        if self.record_sketch_change(sketch, before):
            self.timeline.recompute(self)
            self.notify_changed()
            return True
        return False

    def edit_sketch(self, sketch_id: str) -> Optional[Sketch]:
        sketch = self.sketches.get(sketch_id)
        if sketch:
            sketch.visible = True
            self.active_sketch = sketch
            self.notify_changed()
            return sketch
        return None

    @undoable("Fillet")
    def add_fillet(self, edges, size: float, kind: str = "fillet", exprs=None, chamfer_type: str = "equal",
                   size2: float = 0.0, angle: float = 45.0, flip: bool = False, edge_sizes=None) -> FilletFeature:
        """Fillet or chamfer the given edges ((p0, p1) world coordinates each). A chamfer can have two distances
        (`size2`) or a distance and an angle, like Fusion's Chamfer types. `edge_sizes` gives edges their own
        radius (one entry per edge, None = `size`)."""
        n = len([f for f in self.timeline.features if f.feature_type == "fillet"]) + 1
        feat_id = self._feature_id("fillet")
        feat = FilletFeature(feat_id, f"{'Chamfer' if kind == 'chamfer' else 'Fillet'} {n}", edges, size, kind,
                             chamfer_type, size2, angle, flip, edge_sizes=edge_sizes)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @undoable("Pattern")
    def add_pattern(self, source_ids, kind: str = "linear", exprs=None, **params) -> PatternFeature:
        """Copy what the given steps did (evenly spaced, mirrored or around an axis)."""
        self.timeline.recompute(self)  # makes sure the before/after states of the steps are current
        n = len([f for f in self.timeline.features if f.feature_type == "pattern"]) + 1
        names = {"linear": "Pattern", "mirror": "Mirror", "circular": "Circular pattern", "fill": "Fill pattern"}
        feat = PatternFeature(self._feature_id("pattern"), f"{names.get(kind, 'Pattern')} {n}",
                              source_ids, kind, **params)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    @undoable("Extrude")
    def extrude_profile(
        self,
        sketch_id: str,
        profile_idx: int,
        distance: float,
        operation: str = "new_body",
        name: Optional[str] = None,
        direction: str = "one_side",
        distance2: float = 0.0,
        extra_profiles=None,
        extra_refs=None,
        holes=None,
        start_offset: float = 0.0,
        twist: float = 0.0,
    ) -> None:
        feat_id = self._feature_id("extrude")
        feat_name = name or f"Extrude {len([f for f in self.timeline.features if f.feature_type == 'extrude']) + 1}"
        feat = ExtrudeFeature(feat_id, feat_name, sketch_id, profile_idx, distance, operation, direction, distance2,
                              extra_profiles=extra_profiles, extra_refs=extra_refs, holes=holes,
                              start_offset=start_offset, twist=twist)
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()

    @undoable("Emboss")
    def add_emboss(self, sketch_id: str, profile_idx: int, depth: float = 1.0, flip: bool = False, dx: float = 0.0,
                   dy: float = 0.0, rotation: float = 0.0, wrap: bool = True, extra_profiles=None, extra_refs=None, exprs=None):
        """Fusion's Emboss: raise (depth > 0) or press in (depth < 0) the chosen sketch profiles from the face they sit on."""
        feat_id = self._feature_id("emboss")
        feat_name = f"Emboss {len([f for f in self.timeline.features if f.feature_type == 'emboss']) + 1}"
        feat = EmbossFeature(feat_id, feat_name, sketch_id, profile_idx, depth, flip=flip, dx=dx, dy=dy, rotation=rotation,
                             wrap=wrap, extra_profiles=extra_profiles, extra_refs=extra_refs)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @undoable("Revolve")
    def add_revolve(self, sketch_id: str, profile_idx: int, axis=("v",), angle: float = 360.0, operation: str = "new_body",
                    direction: str = "one_side", angle2: float = 0.0, extra_profiles=None, exprs=None):
        feat_id = self._feature_id("revolve")
        feat_name = f"Revolve {len([f for f in self.timeline.features if f.feature_type == 'revolve']) + 1}"
        feat = RevolveFeature(feat_id, feat_name, sketch_id, profile_idx, operation=operation, axis=axis, angle=angle,
                              direction=direction, angle2=angle2, extra_profiles=extra_profiles)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @undoable("Hole")
    def add_hole(self, points, exprs=None, **params) -> HoleFeature:
        feat_id = self._feature_id("hole")
        feat = HoleFeature(feat_id, f"Hole {len([f for f in self.timeline.features if f.feature_type == 'hole']) + 1}", points, **params)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    def select_body(self, body_id: Optional[str], multi: bool = False) -> None:
        if not multi:
            for b in self.bodies.values():
                b.selected = False
            self.selected_body_ids = []

        if body_id and body_id in self.bodies:
            self.bodies[body_id].selected = True
            if body_id not in self.selected_body_ids:
                self.selected_body_ids.append(body_id)

        self.notify_changed()

    # ---- Parameters ---------------------------------------------------------------------
    def evaluate_parameters(self, params=None):
        """(values, errors). Parameters may refer to ones defined later; cycles and unknown names
        are reported per parameter."""
        pending = list(self.parameters if params is None else params)
        values: Dict[str, float] = {}
        progress = True
        while pending and progress:
            progress = False
            for q in list(pending):
                try:
                    values[q.name] = exprlib.evaluate(q.expr, values)
                except ValueError:
                    continue
                pending.remove(q)
                progress = True
        errors: Dict[str, str] = {}
        for q in pending:
            try:
                exprlib.evaluate(q.expr, values)
            except ValueError as e:
                msg = str(e)
                errors[q.name] = "circular or unresolved reference" if msg.startswith("unknown name") else msg
        return values, errors

    def parameter_values(self) -> Dict[str, float]:
        return self.evaluate_parameters()[0]

    def validate_parameters(self, params) -> List[str]:
        """Problems that make a parameter list unusable (empty/duplicate/reserved names, errors)."""
        problems, seen = [], set()
        for q in params:
            if not exprlib.is_valid_name(q.name):
                problems.append(f"'{q.name}' is not a valid parameter name (letters, digits and _, not starting with a digit; "
                                f"x, e, pi and function names are reserved).")
            elif q.name in seen:
                problems.append(f"The name '{q.name}' is used twice.")
            seen.add(q.name)
        _, errors = self.evaluate_parameters(params)
        problems += [f"{n}: {m}" for n, m in errors.items()]
        return problems

    @undoable("Change Parameters")
    def set_parameters(self, params) -> List[str]:
        """Replaces the parameter list and rebuilds the model. Returns problems (nothing is changed then)."""
        problems = self.validate_parameters(params)
        if problems:
            return problems
        old = self.parameters
        self.parameters = [Parameter(q.name.strip(), q.expr.strip(), q.comment) for q in params]
        # a renamed/removed parameter that is still used would leave formulas dangling: report it
        dangling = self.unresolved_formulas()
        if dangling:
            self.parameters = old
            return dangling
        self.timeline.recompute(self)
        self.notify_changed()
        return []

    def is_new_parameter_name(self, text: str) -> bool:
        """`text` is a bare name that could become a new parameter (valid, not yet defined)."""
        name = (text or "").strip()
        return exprlib.is_valid_name(name) and all(q.name != name for q in self.parameters)

    def define_parameter(self, name: str, value: float) -> bool:
        """Adds parameter `name` = `value` (request #229: a name typed into a dimension field that does not exist yet
        becomes a parameter with the value the dimension has, so it shows up in Change Parameters)."""
        name = (name or "").strip()
        if not self.is_new_parameter_name(name):
            return False
        v = round(float(value), 4)
        self.parameters.append(Parameter(name, f"{v:g}" if abs(v) < 1e15 else repr(v)))
        exprlib.set_variables(self.parameter_values())
        return True

    def missing_parameters(self) -> List[Parameter]:
        """Dimensions/steps whose formula is just a name nobody defined (older files, #229): that parameter, with
        the value the dimension/step has now. Nothing is changed."""
        found: Dict[str, Parameter] = {}

        def add(text, value):
            name = (text or "").strip()
            if name not in found and self.is_new_parameter_name(name):
                v = round(float(value), 4)
                found[name] = Parameter(name, f"{v:g}")
        for sk in self.sketches.values():
            for d in sk.dimensions:
                if d.expr:
                    add(d.expr, d.value)
        for f in self.timeline.features:
            for key, e in f.exprs.items():
                val = getattr(f, key, None)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    add(e, val)
        return list(found.values())

    def unresolved_formulas(self) -> List[str]:
        values = self.parameter_values()
        bad = []
        for sk in self.sketches.values():
            for d in sk.dimensions:
                if d.expr:
                    try:
                        exprlib.evaluate(d.expr, values)
                    except ValueError as e:
                        bad.append(f"{sk.name} {d.dim_id} uses '{d.expr}': {e}")
        for f in self.timeline.features:
            for key, e in f.exprs.items():
                try:
                    exprlib.evaluate(e, values)
                except ValueError as err:
                    bad.append(f"{f.name} {key} uses '{e}': {err}")
        return bad

    def refresh_parameters(self) -> List[str]:
        """Re-evaluates every formula against the current parameters and updates dimensions and steps."""
        values, errors = self.evaluate_parameters()
        exprlib.set_variables(values)
        messages = [f"{n}: {m}" for n, m in errors.items()]
        for sk in list(self.sketches.values()):
            for dim in sk.dimensions:
                if dim.is_reference or not dim.expr:
                    continue
                try:
                    v = exprlib.evaluate(dim.expr, values)
                except ValueError as e:
                    messages.append(f"{sk.name} {dim.dim_id}: {e}")
                    continue
                if abs(v - dim.value) > 1e-9:
                    if not self._apply_dimension_value(sk, dim, v):
                        messages.append(f"{sk.name} {dim.dim_id}: {self.last_message}")
        for f in self.timeline.features:
            for key, e in f.exprs.items():
                try:
                    v = float(exprlib.evaluate(e, values))
                    old = getattr(f, key)
                    if isinstance(old, int) and not isinstance(old, bool):
                        v = max(3, round(v)) if key == "sides" else round(v)   # counts stay whole numbers
                    setattr(f, key, v)
                except (ValueError, AttributeError) as err:
                    messages.append(f"{f.name} {key}: {err}")
        if messages:
            self.last_message = "; ".join(messages)
        return messages

    def _apply_dimension_value(self, sketch, dim, value: float) -> bool:
        """Sets a dimension and lets the solver move the geometry; restores it if that is impossible."""
        before = sketch.to_dict()
        if value <= 0.001 and dim.dim_type != "PT_LINE_DIST":
            self.last_message = "value must be positive"
            return False
        if not sketch.set_dimension_value(dim.dim_id, value):
            return False
        push_value(sketch, dim)
        res = self._solve_anchored(sketch, dim)
        if not res.ok:
            sketch.restore_from_dict(before)
            self.last_message = res.message
            return False
        return True

    # ---- Editing the history (timeline) ----------------------------------------------
    def object_step_to(self, object_id: str, feature_id=None):
        """Inspect one object's history without rolling back unrelated objects."""
        history = self.object_history
        history.sync(self)
        obj = history.objects[object_id]
        if feature_id is not None and feature_id not in obj.feature_ids:
            raise ValueError("The step does not belong to this object")
        history.active_id = object_id
        history.markers[object_id] = feature_id
        self.timeline.recompute(self)
        self.notify_changed()

    def object_fast_forward(self, object_id: str):
        self.object_history.markers.pop(object_id, None)
        self.timeline.recompute(self)
        self.notify_changed()

    def object_insert_after(self, object_id: str, feature_id: str):
        self.object_step_to(object_id, feature_id)
        self.object_history.insert_after = (object_id, feature_id)

    @undoable("Move to new object")
    def move_to_new_object(self, feature_id: str) -> str:
        """Moves a step out of its object into a new one of its own (Björn #103), e.g. the sketch of a lid drawn on the
        box's rim. Later steps of the old object come along when they build on what moves: a new body from a moved
        sketch, or steps that only work on bodies made by moved steps. Returns the new object's id."""
        history = self.object_history
        history.sync(self)
        index = history.index(self, feature_id)
        old = history.owners.get(feature_id)
        if index is None or old is None:
            raise ValueError("The step no longer exists")
        if len(history.objects[old].feature_ids) < 2:
            raise ValueError("The step is the whole object already")
        feats = self.timeline.features
        moved, sketch_ids, made = [], set(), set()

        def take(f):
            moved.append(f.feature_id)
            if f.feature_type == "sketch":
                sketch_ids.add(f.sketch.sketch_id)
            created = getattr(f, "created_body_id", f"body_{f.feature_id}")
            if created in history.outputs.get(f.feature_id, []):
                made.add(created)

        take(feats[index])
        for f in feats[index + 1:]:
            if history.owners.get(f.feature_id) != old:
                continue
            new_body = getattr(f, "operation", None) == "new_body" or f.feature_type in ("box", "cylinder", "cone", "prism", "sphere", "lithophane")
            bodies = set(history.body_inputs(f))
            if (new_body and sketch_ids & set(history.sketch_inputs(f))) or (bodies and bodies <= made):
                take(f)
        new_id = f"object_moved_{feature_id}"
        for fid in moved:
            history.owners[fid] = new_id
        history.names[new_id] = feats[index].name
        history.markers.pop(old, None)
        history.active_id = new_id
        self.timeline.recompute(self)
        self.notify_changed()
        return new_id

    @undoable("Linked copy")
    def branch_object(self, feature_id: str, body_id: str, linked=True):
        from omacad.model.features.branch import BranchFeature
        index = self.object_history.index(self, feature_id)
        if index is None:
            raise ValueError("The source step no longer exists")
        self.timeline.recompute(self)
        source = self.step_states.get(index + 1, {}).get(body_id)
        if source is None:
            raise ValueError("The source step has no body result")
        source_obj = self.object_history.objects.get(self.object_history.owners.get(feature_id))
        base = source_obj.name if source_obj is not None else self.timeline.features[index].name
        name = base + (" Linked copy" if linked else " Copy")
        fid = self._feature_id("branch" if linked else "copy")
        self.object_history.insert_after = None
        if linked:
            # a link is the original itself, from whichever of its steps it was made: it starts from the object as
            # it stands now and follows every later change (an older state = Independent copy of that step)
            owner = self.object_history.owners.get(feature_id)
            latest = dict((b, s) for s, b in self.object_history.copy_sources(self, owner))
            feature = BranchFeature(fid, name, latest.get(body_id, feature_id), body_id, follow=True, beside=True)
        else:
            from omacad.model.features.branch import free_offset
            others = [b.manifold for b in self.bodies.values() if b.visible and b.manifold is not None]
            offset = free_offset(source, others)    # free of everything
            # its own steps, as the body stood after the source step, so all its settings can be changed
            self.timeline.marker_index = len(self.timeline.features)
            copied = self._copy_body_steps(body_id, upto=index + 1)
            if copied is not None:
                self.move_body(copied, dx=offset)
                return self.bodies.get(copied)
            mesh = source.translate((offset, 0.0, 0.0)).to_mesh64()   # a plain body: nothing to rebuild it from
            feature = ImportMeshFeature(fid, name, mesh.vert_properties[:, :3].tolist(), mesh.tri_verts.tolist())
        self.timeline.marker_index = len(self.timeline.features)
        self.timeline.add_feature(feature)
        self.timeline.recompute(self)
        self.object_history.active_id = self.object_history.owners[fid]
        self.notify_changed()
        return self.bodies.get('body_' + fid)

    @undoable("Add to favorites")
    def add_favorite(self, ref, group: str) -> bool:
        """Stars a value (see `favorites`) in the group of that name, made if new. A value sits in one group only."""
        ref, group = list(ref), group.strip()
        if not group:
            return False
        for g in self.favorites:
            if ref in g["items"]:
                g["items"].remove(ref)
        target = next((g for g in self.favorites if g["name"] == group), None)
        if target is None:
            target = {"name": group, "items": []}
            self.favorites.append(target)
        target["items"].append(ref)
        self.favorites = [g for g in self.favorites if g["items"]]
        self.notify_changed()
        return True

    @undoable("Remove from favorites")
    def remove_favorite(self, ref) -> bool:
        ref = list(ref)
        found = any(ref in g["items"] for g in self.favorites)
        for g in self.favorites:
            if ref in g["items"]:
                g["items"].remove(ref)
        self.favorites = [g for g in self.favorites if g["items"]]
        self.notify_changed()
        return found

    @undoable("Rename favorites group")
    def rename_favorite_group(self, old: str, new: str) -> bool:
        new = new.strip()
        group = next((g for g in self.favorites if g["name"] == old), None)
        if group is None or not new or any(g["name"] == new for g in self.favorites if g is not group):
            self.notify_changed()
            return False
        group["name"] = new
        self.notify_changed()
        return True

    @undoable("Remove favorites group")
    def remove_favorite_group(self, name: str) -> bool:
        before = len(self.favorites)
        self.favorites = [g for g in self.favorites if g["name"] != name]
        self.notify_changed()
        return len(self.favorites) != before

    def favorite_group_of(self, ref) -> Optional[str]:
        return next((g["name"] for g in self.favorites if list(ref) in g["items"]), None)

    def set_sketch_text(self, sketch_id: str, entity_id: str, text: str) -> bool:
        """New wording for a sketch text (from the browser); the steps built on it follow. One undo step."""
        from omacad.model.sketch import SketchText
        sketch = self.sketches.get(sketch_id)
        ent = next((e for e in sketch.entities if e.entity_id == entity_id), None) if sketch else None
        if not isinstance(ent, SketchText) or not text.strip():
            return False
        before = sketch.to_dict()
        ent.text = text
        sketch.solve_profiles()
        if self.record_sketch_change(sketch, before):
            self.timeline.recompute(self)
            self.notify_changed()
        return True

    def set_polygon_sides(self, sketch_id: str, group_id: str, sides: int) -> bool:
        """Change the number of sides of a regular polygon in a sketch. One undo step."""
        sketch = self.sketches.get(sketch_id)
        if not sketch:
            return False
        before = sketch.to_dict()
        if not sketch.set_polygon_sides(group_id, sides):
            return False
        if self.record_sketch_change(sketch, before):
            self.timeline.recompute(self)
            self.notify_changed()
        return True

    @undoable("Rename object")
    def rename_object(self, object_id: str, name: str):
        if object_id not in self.object_history.objects or not name.strip():
            return False
        if self.object_history.objects[object_id].name == name.strip():
            return True
        self.object_history.names[object_id] = name.strip()
        self.notify_changed()
        return True

    @undoable("Edit feature dimension")
    def edit_feature_dimension(self, feature_id: str, key: str, text: str):
        from omacad.model.feature_parameters import normalize_parameter_text
        text = normalize_parameter_text(key, text)
        index = self.object_history.index(self, feature_id)
        if index is None:
            raise ValueError("The feature no longer exists")
        feature = self.timeline.features[index]
        if key not in self.EDITABLE.get(feature.feature_type, ()):
            raise ValueError("This parameter is read-only")
        old = getattr(feature, key)
        if isinstance(old, bool) or not isinstance(old, (float, int)):
            raise ValueError("Use the feature editor for this parameter")
        value = exprlib.evaluate(text, self.parameter_values())
        if not math.isfinite(value):
            raise ValueError("Enter a finite value")
        if key in ('length', 'width', 'height', 'radius', 'diameter', 'pitch', 'across_flats') and value <= 0:
            raise ValueError('This dimension must be greater than zero')
        if isinstance(old, int) and value != int(value):
            raise ValueError("Enter a whole number")
        formulas = dict(feature.exprs)
        if exprlib.is_plain_number(text):
            formulas.pop(key, None)
        else:
            formulas[key] = text
        return self.edit_feature(index, **{key: int(value) if isinstance(old, int) else value}, exprs=formulas)

    @undoable("Edit hole dimension")
    def edit_hole_dimension(self, feature_id: str, point_idx: int, ref_idx: int, text: str):
        from omacad.model.feature_parameters import normalize_parameter_text
        text = normalize_parameter_text("length", text)
        index = self.object_history.index(self, feature_id)
        if index is None:
            raise ValueError("The feature no longer exists")
        feature = self.timeline.features[index]
        if feature.feature_type != "hole":
            raise ValueError("Not a hole feature")
        if not (0 <= point_idx < len(feature.points)):
            raise ValueError("Point index out of range")
        pt = feature.points[point_idx]
        refs = pt.get("refs", [])
        if not (0 <= ref_idx < len(refs)):
            raise ValueError("Reference edge out of range")
        value = exprlib.evaluate(text, self.parameter_values())
        if not math.isfinite(value) or value < 0:
            raise ValueError("Enter a positive value")

        # Copy points and update the target reference distance and/or formula
        import copy
        new_points = copy.deepcopy(feature.points)
        target_pt = new_points[point_idx]
        target_refs = target_pt.get("refs", [])
        ref = target_refs[ref_idx]
        ref["dist"] = float(value)
        ref["expr"] = None if exprlib.is_plain_number(text) else text

        # Recalculate 3D origin on the placement plane
        plane_info = target_pt.get("plane")
        if plane_info and len(target_refs) >= 1:
            o = np.asarray(plane_info["origin"], dtype=float)
            n = np.asarray(plane_info["normal"], dtype=float)
            ua = np.asarray(plane_info.get("u_axis", [1, 0, 0]), dtype=float)
            va = np.asarray(plane_info.get("v_axis", [0, 1, 0]), dtype=float)
            cur_origin = np.asarray(target_pt["origin"], dtype=float)
            rel = cur_origin - o
            cur_uv = np.array([float(rel @ ua), float(rel @ va)])

            if len(target_refs) >= 2:
                r1 = target_refs[0]
                r2 = target_refs[1]
                p1, p2 = np.array(r1["p1"]), np.array(r1["p2"])
                v1 = p2 - p1
                dir1 = v1 / max(float(np.linalg.norm(v1)), 1e-12)
                norm1 = np.array([-dir1[1], dir1[0]])
                side1 = 1.0 if (cur_uv - p1) @ norm1 >= 0 else -1.0
                k1 = p1 @ norm1 + side1 * r1["dist"]

                p3, p4 = np.array(r2["p1"]), np.array(r2["p2"])
                v2 = p4 - p3
                dir2 = v2 / max(float(np.linalg.norm(v2)), 1e-12)
                norm2 = np.array([-dir2[1], dir2[0]])
                side2 = 1.0 if (cur_uv - p3) @ norm2 >= 0 else -1.0
                k2 = p3 @ norm2 + side2 * r2["dist"]

                try:
                    A = np.vstack([norm1, norm2])
                    b = np.array([k1, k2])
                    new_uv = np.linalg.solve(A, b)
                    new_w = o + ua * new_uv[0] + va * new_uv[1]
                    target_pt["origin"] = new_w.tolist()
                except Exception:
                    pass
            elif len(target_refs) == 1:
                r1 = target_refs[0]
                p1, p2 = np.array(r1["p1"]), np.array(r1["p2"])
                v1 = p2 - p1
                dir1 = v1 / max(float(np.linalg.norm(v1)), 1e-12)
                norm1 = np.array([-dir1[1], dir1[0]])
                side1 = 1.0 if (cur_uv - p1) @ norm1 >= 0 else -1.0
                k1 = p1 @ norm1 + side1 * r1["dist"]
                t = float((cur_uv - p1) @ dir1)
                new_uv = p1 + t * dir1 + norm1 * (side1 * r1["dist"])
                new_w = o + ua * new_uv[0] + va * new_uv[1]
                target_pt["origin"] = new_w.tolist()

        feature.points = new_points
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    EDITABLE = {
        "box": ("length", "width", "height", "center", "plane_origin", "plane_normal", "plane_u", "plane_v",
                "wall_thickness", "outer_round", "outer_round_kind", "inner_round", "inner_round_kind", "taper_angle"),
        "cylinder": ("radius", "height", "center", "plane_origin", "plane_normal", "plane_u", "plane_v",
                     "wall_thickness", "outer_round", "outer_round_kind", "inner_round", "inner_round_kind", "taper_angle"),
        "prism": ("across_flats", "sides", "height", "center", "plane_origin", "plane_normal", "plane_u", "plane_v",
                  "wall_thickness", "outer_round", "outer_round_kind", "inner_round", "inner_round_kind", "taper_angle"),
        "sphere": ("radius", "center", "plane_origin", "plane_normal", "plane_u", "plane_v", "wall_thickness"),
        "cone": ("radius", "top_radius", "height", "center", "plane_origin", "plane_normal", "plane_u", "plane_v",
                 "wall_thickness"),
        "sweep": ("sketch_id", "profile_idx", "extra_profiles", "path", "operation", "twist"),
        "pipe": ("path", "diameter", "thickness", "operation"),
        "loft": ("sections", "operation", "twist", "smooth"),
        "extrude": ("sketch_id", "profile_idx", "distance", "direction", "distance2", "start_offset", "operation", "twist"),
        "emboss": ("sketch_id", "profile_idx", "depth", "flip", "dx", "dy", "rotation", "wrap"),
        "revolve": ("sketch_id", "profile_idx", "segments", "operation", "axis", "angle", "direction", "angle2", "extra_profiles"),
        "combine": ("target_body_id", "tool_body_id", "operation", "keep_tool"),
        "fillet": ("size", "kind", "chamfer_type", "size2", "angle", "flip"),
        "thread": ("diameter", "pitch", "length", "is_female", "clearance", "profile", "taper_lead_in", "taper_turns", "target_body_id", "operation", "plane_origin", "plane_normal", "plane_u", "plane_v", "anchor", "anchor_gap", "host_length", "grow", "follow_host", "host_offset", "run_out"),
        "pattern": ("source_ids", "kind", "axis1", "count1", "spacing1", "axis2", "count2", "spacing2",
                    "mirror_mode", "about", "angle", "rotation_axis", "axis_origin", "axis_direction"),
        "split_body": ("target_body_id", "plane_id", "plane_origin", "plane_normal"),
        "lip_joint": ("style", "height", "width", "clearance", "snap_fit"),
        "lid": ("clearance", "thickness", "overlap", "direction", "edge_kind", "edge_size",
                "grip", "grip_size", "grip_height", "groove", "grip_count", "grip_length", "grip_points",
                "follow_edges"),
        "shell": ("thickness", "direction", "thickness2", "open_faces"),
        "wavy_slices": WavySlicesFeature.PARAMS,
        "lithophane": LithophaneFeature.PARAMS,
        "knurl": KnurlFeature.PARAMS,
        "japandi": JapandiFeature.PARAMS,
        "offset_face": ("distance", "faces"),
        "honeycomb": HoneycombFeature.PARAMS,
        "hole": ("points", "hole_type", "diameter", "depth", "through", "cb_diameter", "cb_depth", "cs_diameter", "cs_angle", "tip", "tip_angle", "chamfer", "chamfer_angle", "chamfer_depth"),
        "move": ("target_body_id", "dx", "dy", "dz", "rx", "ry", "rz", "pivot", "from_point", "to_point", "copy_body"),
        "linked_sketch": ("scale",),
    }

    @undoable("Edit Feature")
    def edit_feature(self, index: int, **params) -> bool:
        """Changes the parameters of a step and rebuilds everything after it."""
        if not (0 <= index < len(self.timeline.features)):
            return False
        feat = self.timeline.features[index]
        allowed = self.EDITABLE.get(feat.feature_type, ())
        retarget = ('operation' in allowed and 'operation' in params and params['operation'] != getattr(feat, 'operation', None)
                    and hasattr(feat, 'target_body_ids'))
        if retarget:
            del feat.target_body_ids
        changed = False
        if "exprs" in params:  # formulas for fields; fields without one go back to plain numbers
            new = {k: v for k, v in (params.pop("exprs") or {}).items() if k in allowed and v}
            if new != feat.exprs:
                feat.exprs = new
                changed = True
        for key, value in params.items():
            if key == "sides":
                value = max(3, int(round(value)))       # a prism needs at least three sides, as when it was made
            if key in allowed and getattr(feat, key) != value:
                setattr(feat, key, float(value) if isinstance(getattr(feat, key), float) else value)
                changed = True
        if changed:
            self.timeline.recompute(self)
            if retarget and feat.operation != 'new_body':
                feat.target_body_ids = [bid for bid in getattr(feat, '_last_body_outputs', [])
                                        if bid in getattr(feat, '_last_body_inputs', [])]
                for oid, obj in self.object_history.objects.items():
                    if any(bid in obj.body_ids for bid in feat.target_body_ids):
                        self.object_history.owners[feat.feature_id] = oid
                        break
            elif retarget:
                self.object_history.owners[feat.feature_id] = 'object_' + feat.feature_id
            self.notify_changed()
        return changed

    @undoable("Rename")
    def rename_feature(self, index: int, name: str) -> bool:
        name = name.strip()
        if not name or not (0 <= index < len(self.timeline.features)):
            return False
        feat = self.timeline.features[index]
        feat.name = name
        if isinstance(feat, SketchFeature):
            feat.sketch.name = name
        self.timeline.recompute(self)  # bodies take their name from the feature that made them
        self.notify_changed()
        return True

    @undoable("Suppress")
    def toggle_suppress(self, index: int) -> bool:
        """Switches a step off/on without deleting it."""
        if not (0 <= index < len(self.timeline.features)):
            return False
        feat = self.timeline.features[index]
        feat.suppressed = not feat.suppressed
        self.timeline.recompute(self)
        self.notify_changed()
        return feat.suppressed

    def dependents_of(self, index: int) -> list:
        """Indices of later steps that need step `index` (extrudes of a sketch, combines/modifies of its bodies)."""
        feats = self.timeline.features
        feat = feats[index]
        self.object_history.sync(self)
        out = [j for j in range(index + 1, len(feats))
               if feat.feature_id in self.object_history.dependencies.get(feats[j].feature_id, [])]
        body_ids = {f"body_{feat.feature_id}"}
        for j in range(index + 1, len(feats)):
            other = feats[j]
            sketch_refs = [r[0] for r in list(getattr(other, "extra_refs", None) or []) + list(getattr(other, "holes", None) or [])]
            sketch_refs += self._sketches_used_by(other)
            feat_sketch_id = getattr(feat, "target_sketch_id", None) or (feat.sketch.sketch_id if isinstance(feat, SketchFeature) else None)
            uses_sketch = (feat_sketch_id is not None
                           and feat_sketch_id in [getattr(other, "sketch_id", None), getattr(other, "source_sketch_id", None)] + sketch_refs)
            uses_body = (
                getattr(other, "target_body_id", None) in body_ids
                or getattr(other, "tool_body_id", None) in body_ids
                or (other.feature_type == "pattern" and feat.feature_id in (getattr(other, "source_ids", None) or []))
                or any(isinstance(f, dict) and f.get("thread_id") == feat.feature_id   # Offset Face on this thread
                       for f in getattr(other, "faces", None) or [])
            )
            if uses_sketch or uses_body:
                out.append(j)
        return sorted(set(out))

    @undoable("Delete Feature")
    def delete_feature(self, index: int, with_dependents: bool = True) -> list:
        """Removes a step (and, by default, the steps built on it). Returns the removed names."""
        if not (0 <= index < len(self.timeline.features)):
            return []
        doomed = {index} | (set(self.dependents_of(index)) if with_dependents else set())
        # dependents of dependents (e.g. a combine of a body made by a deleted extrude)
        grew = True
        while grew and with_dependents:
            grew = False
            for i in sorted(doomed):
                for j in self.dependents_of(i):
                    if j not in doomed:
                        doomed.add(j)
                        grew = True
        removed = [self.timeline.features[i].name for i in sorted(doomed)]
        t = self.timeline
        t.marker_index -= sum(1 for i in doomed if i < t.marker_index)
        t.features = [f for i, f in enumerate(t.features) if i not in doomed]
        t.marker_index = max(0, min(t.marker_index, len(t.features)))
        self.timeline.recompute(self)
        self.notify_changed()
        return removed

    def object_delete_indexes(self, object_id: str) -> list:
        """Timeline indexes removed when a whole object (Box 1, Split Body 1 r, …) is deleted: all its own steps
        plus every step built on them."""
        obj = self.object_history.objects.get(object_id)
        if obj is None:
            return []
        doomed = {i for i in (self.object_history.index(self, fid) for fid in obj.feature_ids) if i is not None}
        grew = True
        while grew:
            grew = False
            for i in sorted(doomed):
                for j in self.dependents_of(i):
                    if j not in doomed:
                        doomed.add(j)
                        grew = True
        return sorted(doomed)

    @undoable("Delete Object")
    def delete_object(self, object_id: str) -> list:
        """Removes an object from the browser: all its steps (and what is built on them) in one undo step."""
        doomed = set(self.object_delete_indexes(object_id))
        if not doomed:
            return []
        t = self.timeline
        removed = [t.features[i].name for i in sorted(doomed)]
        t.marker_index -= sum(1 for i in doomed if i < t.marker_index)
        t.features = [f for i, f in enumerate(t.features) if i not in doomed]
        t.marker_index = max(0, min(t.marker_index, len(t.features)))
        self.selected_body_ids = []
        self.timeline.recompute(self)
        self.notify_changed()
        return removed

    @undoable("Rename")
    def rename_item(self, kind: str, item_id: str, name: str) -> bool:
        """Renames a sketch, body, section or construction plane. The creating feature is renamed too, so the name survives
        recompute, save and load."""
        name = name.strip()
        if not name:
            return False
        if kind == "sketch":
            sketch = self.sketches.get(item_id)
            if not sketch:
                return False
            sketch.name = name
            for f in self.timeline.features:
                if isinstance(f, SketchFeature) and f.sketch is sketch:
                    f.name = name
        elif kind == "section":
            if item_id not in self.sections:
                return False
            self.sections[item_id]["name"] = name
        elif kind == "cplane":
            if item_id not in self.construction_planes:
                return False
            self.construction_planes[item_id]["name"] = name
        elif kind == "body":
            body = self.bodies.get(item_id)
            if not body:
                return False
            body.name = name
            for f in self.timeline.features:
                if f"body_{f.feature_id}" == item_id:
                    f.name = name
                    if hasattr(f, "new_body_name"):
                        f.new_body_name = name
        else:
            return False
        self.notify_changed()
        return True


    @undoable("Combine")
    def combine_bodies(self, target_id: str, tool_id: str, operation: str = "join", keep_tool: bool = False):
        """Join / Cut / Intersect two bodies as one history step (the tool body goes away unless `keep_tool`)."""
        from omacad.model.features.boolean import CombineFeature
        if target_id == tool_id or target_id not in self.bodies or tool_id not in self.bodies:
            return None
        feat = CombineFeature(self._feature_id("combine"), f"Combine ({operation})", target_id, tool_id,
                              operation, keep_tool=keep_tool)
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    @undoable("Join")
    def join_bodies(self, body_ids: List[str]):
        """Joins all the given bodies into the first one (a right-click with several bodies selected)."""
        ids = [b for b in dict.fromkeys(body_ids) if b in self.bodies]
        if len(ids) < 2:
            return None
        target = ids[0]
        for other in ids[1:]:
            self.combine_bodies(target, other, "join")
        self.select_body(target)
        return self.bodies.get(target)

    @undoable("Split Body")
    def split_body(self, body_id: str, plane_id: str, new_body_name: Optional[str] = None,
                   lip: Optional[Dict[str, Any]] = None) -> Optional[SplitBodyFeature]:
        """Splits an existing body using an offset (construction) plane or origin plane into two separate bodies."""
        if body_id not in self.bodies:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "split_body"]) + 1
        feat_id = self._feature_id("split")
        plane_origin, plane_normal = None, None
        if plane_id in self.construction_planes:
            cp = self.construction_planes[plane_id]
            plane_origin = list(cp["origin"])
            plane_normal = list(cp["normal"])
        elif plane_id in self.origin_planes:
            op = self.origin_planes[plane_id]
            plane_origin = list(op.origin)
            plane_normal = list(op.normal)
        source_name = self.bodies[body_id].name
        copy_id = self._copy_body_steps(body_id)
        if copy_id is not None:
            # #219/#220: the far half becomes its own object with a copy of every step that built the body, so
            # both halves keep all their parameters and editing one never reshapes the other.
            name = f"Split Body {n}"
            feat = SplitBodyFeature(feat_id, name, body_id, plane_id, plane_origin=plane_origin,
                                    plane_normal=plane_normal, keep="front", other_body_id=copy_id)
            self.timeline.add_feature(feat)
            other = SplitBodyFeature(self._feature_id("split"), name, copy_id, plane_id, plane_origin=plane_origin,
                                     plane_normal=plane_normal, keep="back", other_body_id=body_id)
            self.timeline.add_feature(other)
            history = self.object_history
            maker = next(f for f in self.timeline.features if copy_id in history.outputs.get(f.feature_id, []))
            maker.name = new_body_name or f"{source_name} (Split)"   # the body is named after the step that made it
            copy_object = history.owners.get(maker.feature_id)
            if copy_object:
                history.owners[other.feature_id] = copy_object
                history.names[copy_object] = new_body_name or f"{source_name} (Split)"
            if lip:
                self._add_lip_features(n, body_id, copy_id, plane_id, plane_origin, plane_normal, lip, history, copy_object)
            self.timeline.recompute(self)
            self.notify_changed()
            return feat
        # A body without steps (nothing to copy): cut a saved copy, both halves in one step as before.
        source_body = self.bodies[body_id].manifold.to_mesh()
        frozen_source = {
            "vertices": np.asarray(source_body.vert_properties[:, :3], dtype=np.float32).tolist(),
            "triangles": np.asarray(source_body.tri_verts, dtype=np.int32).tolist(),
        }
        feat = SplitBodyFeature(
            feat_id, f"Split Body {n}", body_id, plane_id,
            plane_origin=plane_origin, plane_normal=plane_normal,
            new_body_name=new_body_name, frozen_source=frozen_source,
        )
        self.timeline.add_feature(feat)
        feat.execute(self)
        if lip:
            self._add_lip_features(n, body_id, feat.result_body_id, plane_id, plane_origin, plane_normal, lip)
            self.timeline.recompute(self)
        self.notify_changed()
        return feat

    def _add_lip_features(self, n: int, front_id: str, back_id: str, plane_id: str,
                          plane_origin, plane_normal, lip: Dict[str, Any],
                          history=None, copy_object=None) -> None:
        lip_on = lip.get("lip_on", "back")
        style = lip.get("style", "inner")
        snap_fit = bool(lip.get("snap_fit", False))
        height = float(lip.get("height", 5.0))
        width = float(lip.get("width", 0.0))
        clearance = float(lip.get("clearance", 0.2))
        exprs = lip.get("exprs")
        lip_bid = front_id if lip_on == "front" else back_id
        pocket_bid = back_id if lip_on == "front" else front_id
        lip_feat = LipJointFeature(
            self._feature_id("lip"), f"Lip {n}", lip_bid, "lip", plane_id,
            plane_origin=plane_origin, plane_normal=plane_normal,
            height=height, width=width, clearance=clearance, style=style, snap_fit=snap_fit, exprs=exprs,
        )
        self.timeline.add_feature(lip_feat)
        pocket_feat = LipJointFeature(
            self._feature_id("lip"), f"Lip Pocket {n}", pocket_bid, "pocket", plane_id,
            plane_origin=plane_origin, plane_normal=plane_normal,
            height=height, width=width, clearance=clearance, style=style, snap_fit=snap_fit, exprs=exprs,
        )
        self.timeline.add_feature(pocket_feat)
        if history is not None and copy_object:
            history.owners[lip_feat.feature_id if lip_bid == back_id else pocket_feat.feature_id] = copy_object

    @undoable("Make a lid")
    def add_lid(self, body_id, **parameters):
        from omacad.model.features.lid import LidFeature
        if body_id not in self.bodies:
            raise ValueError("Select a body first.")
        feat = LidFeature(self._feature_id("lid"), self.bodies[body_id].name + " lid", body_id, **parameters)
        feat.execute(self)
        self.timeline.add_feature(feat)
        self.notify_changed()
        return feat

    @undoable("Shell")
    def add_shell(self, body_id: str, thickness: float, open_faces=None, exprs=None, direction: str = "inside", thickness2: float = 2.0) -> Optional[ShellFeature]:
        """Hollows out the body with a given wall thickness, optionally leaving selected faces open."""
        if body_id not in self.bodies:
            return None
        self.timeline.recompute(self)  # Shell reads the body's history (step_states): it must be current, as on reload
        n = len([f for f in self.timeline.features if f.feature_type == "shell"]) + 1
        feat_id = self._feature_id("shell")
        feat = ShellFeature(feat_id, f"Shell {n}", body_id, thickness, open_faces=open_faces, direction=direction, thickness2=thickness2)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @undoable("Knurl")
    def add_knurl(self, body_id: str, faces, exprs=None, **params) -> Optional[KnurlFeature]:
        """Cuts a knurl into round faces of a body. Raises ValueError, and adds no step, if no face can take it."""
        target = self.bodies.get(body_id)
        if target is None or not faces:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "knurl"]) + 1
        feat = KnurlFeature(self._feature_id("knurl"), f"Knurl {n}", body_id, faces, **params)
        solid, feat.teeth, feat.notes = apply_knurl(target.manifold, feat.faces, feat.params())
        if not feat.teeth:
            raise ValueError(feat.notes[0] if feat.notes else "No face could take a knurl.")
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        target.manifold = solid
        target.update_render_mesh()
        self.notify_changed()
        return feat

    @undoable("Japandi")
    def add_japandi(self, body_id: str, faces, exprs=None, **params) -> Optional[JapandiFeature]:
        """Adds ribs or grooves along round faces of a body. Raises ValueError, and adds no step, if no face can take them."""
        target = self.bodies.get(body_id)
        if target is None or not faces:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "japandi"]) + 1
        feat = JapandiFeature(self._feature_id("japandi"), f"Japandi {n}", body_id, faces, **params)
        solid, feat.ribs, feat.notes = apply_japandi(target.manifold, feat.faces, feat.params())
        if not feat.ribs:
            raise ValueError(feat.notes[0] if feat.notes else "No face could take Japandi ribs.")
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        target.manifold = solid
        target.update_render_mesh()
        self.notify_changed()
        return feat

    @undoable("Wavy Slices")
    def add_wavy_slices(self, body_id: str, waves: int = 12, slice_height: float = 2.0, amplitude: float = 2.0,
                        phase_shift: float = 15.0, offset: float = 0.0, exprs=None) -> Optional[WavySlicesFeature]:
        """Rebuilds the body as stacked layers with wavy edges. Raises ValueError, and adds no step, if the values
        give no usable body."""
        target = self.bodies.get(body_id)
        if target is None:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "wavy_slices"]) + 1
        feat = WavySlicesFeature(self._feature_id("wavy_slices"), f"Wavy Slices {n}", body_id, waves, slice_height,
                                 amplitude, phase_shift, offset)
        solid = feat.build(target.manifold)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        target.manifold = solid
        target.update_render_mesh()
        self.hide_used_sketches()
        self.notify_changed()
        return feat

    @staticmethod
    def _moves_after(feats, i):
        """Where a thread made by step i may have been moved to since (translations; a turn ends the search)."""
        shifts, here = [(0.0, 0.0, 0.0)], np.zeros(3)
        for g in feats[i + 1:]:
            if g.feature_type == "move" and not g.suppressed:
                if abs(g.rx) > 1e-4 or abs(g.ry) > 1e-4 or abs(g.rz) > 1e-4:
                    break
                here = here + (g.dx, g.dy, g.dz)
                shifts.append(tuple(here))
        return shifts

    def thread_at(self, point, normal):
        """The whole thread under a picked surface point as a face reference (kind "thread"), or None. Works anywhere on
        the thread (flank, crest, the wall between the turns), also on a body that was cut with it (#249)."""
        feats = self.timeline.features
        for i in range(len(feats) - 1, -1, -1):
            f = feats[i]
            if f.feature_type != "thread" or f.suppressed or getattr(f, "error", None):
                continue
            for shift in self._moves_after(feats, i):
                sign = int(f.on_zone(np.asarray(point, float) - shift, normal)[0])
                if sign:
                    return {"kind": "thread", "thread_id": f.feature_id, "sign": sign, "shift": [float(x) for x in shift]}
        return None

    def thread_triangles(self, ref, mesh) -> np.ndarray:
        """(N, 3, 3) triangles of a body's render mesh that lie on the thread reference, for highlighting."""
        tri = np.asarray(mesh.vertices, dtype=float).reshape(-1, 3, 3)
        f = next((f for f in self.timeline.features if f.feature_id == ref["thread_id"]), None)
        if f is None or not len(tri):
            return tri[:0]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        return tri[f.on_zone(tri.mean(axis=1) - np.asarray(ref["shift"], float), n) == ref["sign"]]

    def _thread_offset(self, faces):
        """(thread feature, sign, shift) when every picked face belongs to the same thread: its coil, or the wall between
        the turns (a coaxial cylinder inside the threaded length). Else None."""
        if not faces or any(r.get("kind") not in ("surface", "cylinder") for r in faces):
            return None
        feats = self.timeline.features
        for i, f in enumerate(feats):
            if f.feature_type != "thread" or f.suppressed:
                continue
            shifts = self._moves_after(feats, i)
            hits = [f.surface_sign(r["point"], r["normal"], shifts) if r["kind"] == "surface" else f.cylinder_sign(r, shifts)
                    for r in faces]
            keys = {(sign, tuple(shift) if shift is not None else None) for sign, shift in hits}
            if len(keys) == 1 and hits[0][0] != 0:
                return f, hits[0][0], hits[0][1]
        return None

    def thread_faces(self, faces):
        """The picked faces as one thread reference when they all belong to the same thread (see `_thread_offset`):
        Offset Face then cuts or adds a grown/shrunk copy of the threaded zone on this body only; else None."""
        if faces and all(r.get("kind") == "thread" for r in faces):
            return list(faces)                             # picked as a whole thread (`thread_at`)
        hit = self._thread_offset(faces)
        if hit is None:
            return None
        feat, sign, shift = hit
        return [{"kind": "thread", "thread_id": feat.feature_id, "sign": int(sign), "shift": [float(x) for x in shift]}]

    @undoable("Offset Face")
    def add_offset_face(self, body_id: str, faces, distance: float, exprs=None) -> Optional[OffsetFaceFeature]:
        """Moves the given faces of a body by `distance` (+ adds material, - removes it)."""
        if body_id not in self.bodies or not faces:
            return None
        faces = self.thread_faces(faces) or faces    # a thread: only this body changes, the other part keeps its size
        n = len([f for f in self.timeline.features if f.feature_type == "offset_face"]) + 1
        feat = OffsetFaceFeature(self._feature_id("offset_face"), f"Offset Face {n}", body_id, faces, distance)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    @undoable("Jar with Lid")
    def add_jar(self, spec) -> Dict[str, str]:
        """A threaded jar and its screw lid (see model/jar.py) as one undo step: {"jar": body id, "lid": body id}."""
        from omacad.model.jar import build_jar
        return build_jar(self, spec)

    @undoable("Cells")
    def add_honeycomb(self, body_id: str, faces, exprs=None, **params) -> Optional[HoneycombFeature]:
        """Cuts a lattice of cells (shape, size, wall, margin, depth or through, angle) into faces of a body."""
        if body_id not in self.bodies or not faces:
            return None
        n = len([f for f in self.timeline.features if f.feature_type == "honeycomb"]) + 1
        feat = HoneycombFeature(self._feature_id("honeycomb"), f"Cells {n}", body_id, faces, **params)
        feat.exprs = dict(exprs or {})
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    @undoable("Move")
    def move_body(
        self,
        body_id: str,
        dx: float = 0.0,
        dy: float = 0.0,
        dz: float = 0.0,
        rx: float = 0.0,
        ry: float = 0.0,
        rz: float = 0.0,
        pivot: str = "center",
        exprs: Optional[dict] = None,
        from_point: Optional[dict] = None,
        to_point: Optional[dict] = None,
        copy_body: bool = False,
        linked: bool = False,
    ) -> Optional[MoveFeature]:
        """Translates and rotates a 3D solid body parametrically (optionally point to point, see MoveFeature).
        `copy_body`: move a copy instead; `linked` makes it a linked copy that follows the original (#159)."""
        if body_id not in self.bodies:
            return None
        if copy_body and linked:
            link = self._linked_copy_in_place(body_id)
            if link is not None:     # the move then places the link; it moves along behind the original's new steps
                body_id, copy_body = link, False
        if copy_body:
            copied = self._copy_body_steps(body_id)
            if copied is not None:     # a copy with its own steps; else the old copy (a plain body)
                body_id, copy_body = copied, False
        n = len([f for f in self.timeline.features if f.feature_type == "move"]) + 1
        feat_id = self._feature_id("move")
        target_name = self.bodies[body_id].name
        feat = MoveFeature(feat_id, f"Move {target_name} ({n})", body_id, dx, dy, dz, rx, ry, rz, pivot=pivot,
                           from_point=from_point, to_point=to_point, copy_body=copy_body)
        if exprs:
            feat.exprs = exprs
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    @undoable("Joint")
    def add_joint(
        self,
        target_body_id: str,
        ref_body_id: Optional[str] = None,
        joint_type: str = "revolute",
        origin: Any = (0.0, 0.0, 0.0),
        axis: Any = (0.0, 0.0, 1.0),
        value: float = 0.0,
        limits_enabled: bool = True,
        min_limit: float = 0.0,
        max_limit: float = 90.0,
        name: str = "",
        smart_ref: Optional[dict] = None,
    ) -> Optional[JointFeature]:
        """Creates a kinematic joint (Revolute or Slider) connecting target_body to ref_body with min/max limits."""
        if target_body_id not in self.bodies:
            return None
        n = len([f for f in self.timeline.features if getattr(f, "feature_type", "") == "joint"]) + 1
        feat_id = self._feature_id("joint")
        target_name = self.bodies[target_body_id].name
        type_label = "Hinge" if joint_type == "revolute" else "Slider"
        feat_name = name or f"{type_label} {target_name} ({n})"
        feat = JointFeature(
            feat_id, feat_name, target_body_id,
            ref_body_id=ref_body_id,
            joint_type=joint_type,
            origin=origin,
            axis=axis,
            value=value,
            limits_enabled=limits_enabled,
            min_limit=min_limit,
            max_limit=max_limit,
            smart_ref=smart_ref,
        )
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    def set_joint_value(self, feat_id: str, val: float, recompute: bool = True) -> bool:
        """Sets the live value of a joint feature, clamping to its limits."""
        for feat in self.timeline.features:
            if feat.feature_id == feat_id and isinstance(feat, JointFeature):
                feat.set_value(val)
                if recompute:
                    self.timeline.recompute(self)
                    self.notify_changed()
                return True
        return False

    @property
    def joints(self) -> List[JointFeature]:
        return [f for f in self.timeline.features if getattr(f, "feature_type", "") == "joint"]

    def _linked_copy_in_place(self, body_id: str) -> Optional[str]:
        """A linked copy (BranchFeature, follow=True) of `body_id` right where the original is, for Move's linked copy
        (#159). Returns the copy's body id, or None when the body has no step to link to."""
        from omacad.model.features.branch import BranchFeature
        self.timeline.recompute(self)
        history = self.object_history
        owner = next((oid for oid, o in history.objects.items() if body_id in o.body_ids), None)
        source = dict((b, s) for s, b in history.copy_sources(self, owner)).get(body_id) if owner else None
        if source is None:
            return None
        obj = history.objects.get(owner)
        name = (obj.name if obj is not None else self.bodies[body_id].name) + " Linked copy"
        fid = self._feature_id("branch")
        history.insert_after = None
        self.timeline.marker_index = len(self.timeline.features)
        self.timeline.add_feature(BranchFeature(fid, name, source, body_id, follow=True, beside=False))
        self.timeline.recompute(self)
        return "body_" + fid if "body_" + fid in self.bodies else None

    def _copy_body_steps(self, body_id: str, upto: Optional[int] = None) -> Optional[str]:
        """Copies every step that built `body_id` (its sketches too; only the first `upto` steps count, else those
        before the marker) as a new object at the marker, with new ids, so the copy has its own parameters and editing
        it leaves the original alone (Björn #108). A linked copy's original is copied along, so the copy no longer
        follows it. Any other body those steps leave (a link's original, the other half of a split) is removed after
        them: the copy is one body. Returns the copy's body id, or None when the body has no steps to copy."""
        from omacad.io.exporter import Exporter
        self.timeline.recompute(self)
        history = self.object_history
        marker = self.timeline.marker_index
        feats = self.timeline.features[:marker if upto is None else upto]
        needed, sketches, picked = {body_id}, set(), []
        for f in reversed(feats):
            sid = f.sketch.sketch_id if f.feature_type == "sketch" else None
            if not (needed & set(history.outputs.get(f.feature_id, [])) or sid in sketches):
                continue
            picked.append(f)
            needed |= set(history.body_inputs(f))
            sketches |= set(history.sketch_inputs(f))
            if f.feature_type == "branch":
                needed.add(f.source_body_id)
        if not picked or not any(body_id in history.outputs.get(f.feature_id, []) and
                                 (getattr(f, "created_body_id", f"body_{f.feature_id}") == body_id) for f in picked):
            return None
        picked.reverse()
        taken_f = {f.feature_id for f in self.timeline.features}
        taken_s = set(self.sketches) | {f.sketch.sketch_id for f in self.timeline.features if f.feature_type == "sketch"}

        def fresh(prefix, taken, n):
            while f"{prefix}_{n}" in taken:
                n += 1
            taken.add(f"{prefix}_{n}")
            return f"{prefix}_{n}"

        ids = {}
        for f in picked:
            if f.feature_type == "sketch":
                sid = fresh("sketch", taken_s, len(self.sketches) + 1)
                ids[f.sketch.sketch_id] = sid
                new = ids[f.feature_id] = fresh("feat", taken_f, 0) if f"feat_{sid}" in taken_f else f"feat_{sid}"
                taken_f.add(new)
            else:
                new = ids[f.feature_id] = fresh(f.feature_id.rsplit("_", 1)[0], taken_f, len(self.timeline.features) + 1)
                ids[getattr(f, "created_body_id", f"body_{f.feature_id}")] = f"body_{new}"

        def remap(value):
            if isinstance(value, str):
                return ids.get(value, value)
            if isinstance(value, list):
                return [remap(v) for v in value]
            if isinstance(value, dict):
                return {k: remap(v) for k, v in value.items()}
            return value

        data = Exporter.document_to_dict(self)
        clones = []
        for f, f_data in zip(picked, (data["timeline"][self.timeline.features.index(f)] for f in picked)):
            c = remap(copy.deepcopy(f_data))
            c["feature_id"] = ids[f.feature_id]
            if f.feature_type == "sketch":
                c["sketch"]["name"] = c["name"] = f"{f.name} (copy)"
                before = self.step_states.get(self.timeline.features.index(f), {})
                c["reference_bodies"] = remap(list(before))
            elif getattr(f, "created_body_id", f"body_{f.feature_id}") == body_id:
                c["name"] = f"{f.name} Copy"
            clones.append(c)
        for n, other in enumerate(self._bodies_left_by(picked, body_id), 1):
            clones.append({"feature_id": fresh("delete", taken_f, len(self.timeline.features) + 1), "feature_type": "delete_body",
                           "name": f"Remove other body {n}", "suppressed": False, "target_body_id": ids[other]})
        source = history.owners.get(next(f.feature_id for f in picked if f.feature_type != "sketch"))
        object_id = f"object_{clones[0]['feature_id']}"
        owners = data["object_history"]["owners"]
        for c in clones:
            owners[c["feature_id"]] = object_id
        source_name = history.objects[source].name if source in history.objects else self.bodies[body_id].name
        data["object_history"]["names"][object_id] = f"{source_name} Copy"
        data["object_history"]["active_id"] = object_id
        data["timeline"][marker:marker] = clones
        data["marker_index"] = marker + len(clones)
        Exporter.apply_dict(self, data)
        return ids[body_id]

    def _bodies_left_by(self, steps, body_id: str) -> List[str]:
        """The bodies `steps` make that still stand after them, other than `body_id`. Only bodies made by the steps
        themselves: a step can also touch a body it did not make, and that one belongs to the original."""
        left = {}
        for f in steps:
            if f.suppressed:
                continue
            created = getattr(f, "created_body_id", f"body_{f.feature_id}")
            if created in self.object_history.outputs.get(f.feature_id, []):
                left[created] = True
            if f.feature_type == "delete_body":
                left.pop(f.target_body_id, None)
            elif f.feature_type == "combine" and not f.keep_tool:
                left.pop(f.tool_body_id, None)
            elif f.feature_type == "cut_thread" and not f.keep_screw:
                left.pop(f.pin_body_id, None)
        left.pop(body_id, None)
        return list(left)

    @undoable("Lay flat")
    def lay_face_on(self, body_id: str, face_normal, face_origin, plane_point, plane_normal) -> Optional[MoveFeature]:
        """Turns and moves a body so that one of its flat faces lies on a plane (the face then points
        against the plane's normal, like a part resting on it). Done as a normal Move step."""
        from omacad.model.geometry import rotation_aligning, euler_xyz_degrees
        body = self.bodies.get(body_id)
        if body is None or body.render_mesh is None:
            return None
        n = np.asarray(face_normal, dtype=float)
        n = n / np.linalg.norm(n)
        pn = np.asarray(plane_normal, dtype=float)
        pn = pn / np.linalg.norm(pn)
        R = rotation_aligning(n, -pn)
        rx, ry, rz = euler_xyz_degrees(R)
        centre = (np.asarray(body.render_mesh.bounds_min, dtype=float) + np.asarray(body.render_mesh.bounds_max, dtype=float)) * 0.5
        moved = centre + R @ (np.asarray(face_origin, dtype=float) - centre)
        shift = pn * float((np.asarray(plane_point, dtype=float) - moved) @ pn)   # only along the plane normal
        return self.move_body(body_id, float(shift[0]), float(shift[1]), float(shift[2]), rx, ry, rz, pivot="center")

    @undoable("Import")
    def import_mesh(
        self,
        name: str,
        vertices: List[List[float]],
        triangles: List[List[int]],
        source_file: str = "",
    ) -> ImportMeshFeature:
        """Adds an imported 3D mesh (e.g. from 3MF) as a parametric solid body."""
        feat_id = self._feature_id("import")
        feat = ImportMeshFeature(feat_id, name, vertices, triangles, source_file=source_file)
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.notify_changed()
        return feat

    # ---- Canvases / Reference Images ----------------------------------------
    @undoable("Insert Canvas")
    def add_canvas(self, name: str, plane_id: str, image_data: str, width_mm: float, height_mm: float,
                   origin_uv: Tuple[float, float] = (0.0, 0.0), rotation_deg: float = 0.0,
                   opacity: float = 0.5, visible: bool = True, face_plane=None) -> str:
        cid = f"canvas_{len(self.canvases) + 1}"
        while cid in self.canvases:
            cid += "_"
        self.canvases[cid] = {
            "name": name or f"Canvas {len(self.canvases) + 1}",
            "plane_id": plane_id,
            "face_plane": face_plane,
            "image_data": image_data,
            "width_mm": float(width_mm),
            "height_mm": float(height_mm),
            "origin_uv": [float(origin_uv[0]), float(origin_uv[1])],
            "rotation_deg": float(rotation_deg),
            "opacity": float(opacity),
            "visible": bool(visible),
        }
        self.notify_changed()
        return cid

    @undoable("Edit Canvas")
    def update_canvas(self, cid: str, **kw) -> None:
        if cid in self.canvases:
            self.canvases[cid].update(kw)
            self.notify_changed()

    @undoable("Delete Canvas")
    def delete_canvas(self, cid: str) -> None:
        if self.canvases.pop(cid, None) is not None:
            self.notify_changed()

    def toggle_canvas_visibility(self, cid: str) -> None:
        if cid in self.canvases:
            self.canvases[cid]["visible"] = not self.canvases[cid].get("visible", True)
            self.notify_changed()

    def toggle_body_visibility(self, body_id: str) -> None:
        if body_id in self.bodies:
            self.bodies[body_id].visible = not self.bodies[body_id].visible
            self.notify_changed()

    DEFAULT_BODY_COLOR = [0.72, 0.77, 0.82, 1.0]

    @undoable("Construction Body")
    def set_body_construction(self, body_id: str, on: bool) -> None:
        """A construction body stays in the model as a helper: drawn dull and see-through, never hit by the mouse."""
        if on:
            self.construction_bodies.add(body_id)
        else:
            self.construction_bodies.discard(body_id)
        if body_id in self.bodies:
            self.bodies[body_id].construction = on
            if self.bodies[body_id].selected:
                self.select_body(None)
        self.notify_changed()

    @undoable("Change Body Color")
    def set_body_color(self, body_id: str, color: Optional[List[float]]) -> None:
        """Sets a body's color [r, g, b, a] (0..1) or resets to default if None."""
        if color is None:
            self.body_colors.pop(body_id, None)
            if body_id in self.bodies:
                self.bodies[body_id].color = list(self.DEFAULT_BODY_COLOR)
        else:
            rgba = [float(c) for c in color]
            if len(rgba) == 3:
                rgba.append(1.0)
            self.body_colors[body_id] = rgba
            if body_id in self.bodies:
                self.bodies[body_id].color = list(rgba)
        self.notify_changed()

    @undoable("Attach 3MF Part")
    def set_print_part(self, part_body_id: str, main_body_id: Optional[str]) -> bool:
        """Attaches `part_body_id` to `main_body_id` so 3MF export keeps them fused as parts of one slicer object
        (or detaches when `main_body_id` is None)."""
        if part_body_id not in self.bodies:
            return False
        if not main_body_id or main_body_id == part_body_id:
            self.print_parts.pop(part_body_id, None)
            self.notify_changed()
            return True
        if main_body_id not in self.bodies:
            return False
        # Prevent cycles by walking from main_body_id to its root
        cur = main_body_id
        seen = {part_body_id}
        while cur in self.print_parts and self.print_parts[cur] in self.bodies:
            if cur in seen:
                return False
            seen.add(cur)
            cur = self.print_parts[cur]
        if cur in seen:
            return False
        self.print_parts[part_body_id] = cur
        self.notify_changed()
        return True

    @staticmethod
    def angled_plane(normal, origin, distance: float = 0.0, angle: float = 0.0, axis_point=None, axis_dir=None):
        """(origin, normal) of a plane turned `angle` degrees about an axis lying in the base plane and then moved
        `distance` along its own normal (Fusion's Plane at Angle + Offset Plane in one). The axis runs through
        `axis_point` (default: `origin`) along `axis_dir` (projected into the base plane); angle 0 = a plain offset."""
        n = np.asarray(normal, dtype=float)
        n = n / np.linalg.norm(n)
        p = np.asarray(origin if axis_point is None else axis_point, dtype=float)
        if abs(angle) > 1e-12 and axis_dir is not None:
            d = np.asarray(axis_dir, dtype=float)
            d = d - n * float(d @ n)
            if np.linalg.norm(d) > 1e-9:
                d = d / np.linalg.norm(d)
                a = math.radians(float(angle))
                n = n * math.cos(a) + np.cross(d, n) * math.sin(a) + d * float(d @ n) * (1 - math.cos(a))
                n = n / np.linalg.norm(n)
        else:
            p = np.asarray(origin, dtype=float)
        return p + n * float(distance), n

    @undoable("Offset Plane")
    def add_construction_plane(self, base_plane, distance: float, name: str = None, origin=None,
                               angle: float = 0.0, axis_point=None, axis_dir=None) -> str:
        """A plane parallel to `base_plane`, `distance` mm along its normal; with `angle` it is first turned about
        the axis (`axis_point`, `axis_dir`) lying in the base plane (Björn #51).

        `origin` optionally supplies an in-plane-shifted base point.
        """
        pid = f"plane_{len(self.construction_planes) + 1}"
        while pid in self.construction_planes:
            pid += "_"
        plane_origin, n = self.angled_plane(base_plane.normal, base_plane.origin if origin is None else origin,
                                            distance, angle, axis_point, axis_dir)
        if distance < 0:
            n = -n
        self.construction_planes[pid] = {"name": name or f"Plane {len(self.construction_planes) + 1}",
                                         "origin": [float(x) for x in plane_origin], "normal": [float(x) for x in n], "visible": True}
        self.notify_changed()
        return pid

    @undoable("Section View")
    def add_section(self, origin, normal, offset: float, flip: bool = False, name: str = None, activate: bool = True) -> str:
        sid = f"section_{len(self.sections) + 1}"
        while sid in self.sections:
            sid += "_"
        self.sections[sid] = {"name": name or f"Section {len(self.sections) + 1}", "origin": [float(x) for x in origin],
                              "normal": [float(x) for x in normal], "offset": float(offset), "flip": bool(flip), "active": False}
        if activate:
            self.set_section_active(sid, True)
        else:
            self.notify_changed()
        return sid

    @undoable("Edit Section View")
    def update_section(self, sid: str, **kw) -> None:
        if sid in self.sections:
            self.sections[sid].update(kw)
            self.notify_changed()

    def set_section_active(self, sid: str, on: bool) -> None:
        if sid not in self.sections:
            return
        for k, v in self.sections.items():
            v["active"] = (k == sid) and on        # one section at a time
        self.notify_changed()

    @undoable("Delete Section View")
    def delete_section(self, sid: str) -> None:
        if self.sections.pop(sid, None) is not None:
            self.notify_changed()

    def active_section(self):
        return next(((k, v) for k, v in self.sections.items() if v.get("active")), None)

    def construction_plane(self, pid: str):
        from omacad.model.sketch import SketchPlane
        c = self.construction_planes[pid]
        plane = SketchPlane.from_face(np.array(c["normal"]), np.array(c["origin"]), name="PLANE")
        # from_face chooses a canonical origin on the normal through world
        # origin. Construction planes also store an in-plane centre for their
        # viewport marker, so retain that exact point.
        plane.origin = np.asarray(c["origin"], dtype=np.float32)
        return plane

    @undoable("Delete Plane")
    def delete_construction_plane(self, pid: str) -> None:
        if self.construction_planes.pop(pid, None) is not None:
            self.notify_changed()

    def set_origin_visibility(self, kind: str, name: str, visible: bool) -> None:
        """kind: "all" (the whole origin), "axis" (X/Y/Z) or "plane" (XY/XZ/YZ). View state, not an undo step."""
        if kind == "all":
            self.origin_vis["all"] = bool(visible)
        elif kind in ORIGIN_GROUPS and name in self.origin_vis[ORIGIN_GROUPS[kind]]:
            self.origin_vis[ORIGIN_GROUPS[kind]][name] = bool(visible)
            if visible:
                self.origin_vis["all"] = True   # turning one part on shows the origin again
        else:
            return
        self.notify_changed()

    def origin_visible(self, kind: str = "all", name: str = "") -> bool:
        """Is this part drawn? An axis or plane needs both its own switch and the master switch."""
        if kind == "all":
            return bool(self.origin_vis["all"])
        return bool(self.origin_vis["all"] and self.origin_vis[ORIGIN_GROUPS[kind]].get(name, False))

    def any_plane_visible(self) -> bool:
        """The eye on the browser's "Planes" branch: is any origin or construction plane drawn?"""
        return (any(self.origin_visible("plane", n) for n in self.origin_vis[ORIGIN_GROUPS["plane"]])
                or any(c.get("visible", True) for c in self.construction_planes.values()))

    def toggle_construction_plane(self, pid: str) -> None:
        if pid in self.construction_planes:
            self.construction_planes[pid]["visible"] = not self.construction_planes[pid]["visible"]
            self.notify_changed()

    def feature_index_for(self, kind: str, item_id: str) -> Optional[int]:
        """The timeline step that made a sketch or body (for "Find in Timeline"), or None."""
        for i, f in enumerate(self.timeline.features):
            if kind == "sketch" and f.feature_type == "sketch" and f.sketch.sketch_id == item_id:
                return i
            if kind == "sketch" and f.feature_type == "linked_sketch" and getattr(f, "target_sketch_id", None) == item_id:
                return i
            if kind == "body" and (f.feature_id == item_id[5:] or getattr(f, "body_id", None) == item_id):
                return i
        if kind == "body":
            return next((i for i, f in enumerate(self.timeline.features) if getattr(f, "target_body_id", None) == item_id), None)
        return None

    def set_group_visibility(self, group: str, visible: bool) -> None:
        """The eye on a browser group: show or hide everything in it ("bodies", "sketches", "canvases", "planes")."""
        if group == "bodies":
            for b in self.bodies.values():
                b.visible = visible
        elif group == "sketches":
            for s in self.sketches.values():
                s.visible = visible
        elif group == "canvases":
            for c in self.canvases.values():
                c["visible"] = visible
        elif group == "planes":
            for c in self.construction_planes.values():
                c["visible"] = visible
            for name in self.origin_vis[ORIGIN_GROUPS["plane"]]:
                self.origin_vis[ORIGIN_GROUPS["plane"]][name] = bool(visible)
            if visible:
                self.origin_vis["all"] = True
        else:
            return
        self.notify_changed()

    def _object_items(self, object_id: str):
        """Bodies and sketches of an object and of the objects its Combines used up (the eye on an object row)."""
        history = self.object_history
        features = {f.feature_id: f for f in self.timeline.features}
        items, todo = [], [object_id]
        while todo:
            obj = history.objects.get(todo.pop())
            if obj is None:
                continue
            items += [self.bodies[b] for b in obj.body_ids if b in self.bodies]
            items += [features[f].sketch for f in obj.feature_ids
                      if f in features and features[f].feature_type == "sketch"]
            todo += [oid for oid, o in history.objects.items() if o.parent_id == obj.object_id]
        return items

    def object_visible(self, object_id: str) -> bool:
        return any(item.visible for item in self._object_items(object_id))

    def select_object(self, object_id: str) -> None:
        """Select all of an object's visible, pickable bodies (a click on its row in the browser)."""
        obj = self.object_history.objects.get(object_id)
        ids = [b for b in (obj.body_ids if obj else []) if b in self.bodies and self.bodies[b].pickable]
        for b in self.bodies.values():
            b.selected = b.body_id in ids
        self.selected_body_ids = list(ids)
        self.notify_changed()

    def set_object_visibility(self, object_id: str, visible: bool) -> None:
        for item in self._object_items(object_id):
            item.visible = visible
        self.notify_changed()

    # ---- Object groups in browser (Björn #149, #150, #151) ------------------------
    @undoable("New object group")
    def create_object_group(
        self,
        name: str,
        object_ids: Optional[List[str]] = None,
        kind: Optional[str] = None,
        params: Optional[dict] = None,
        box_features: Optional[List[str]] = None,
        lid_features: Optional[List[str]] = None,
        star_bracket_features: Optional[List[str]] = None,
        script_path: Optional[str] = None,
        script_name: Optional[str] = None,
        group_id: Optional[str] = None,
    ) -> str:
        name = name.strip() or "Group"
        if object_ids:
            for oid in object_ids:
                self._remove_from_group_silent(oid)
        existing = next((g for g in self.object_groups if group_id and g["id"] == group_id), None)
        if existing is not None:
            existing["objects"] = list(object_ids or [])
            if kind is not None:
                existing["kind"] = kind
            if params is not None:
                existing["params"] = dict(params)
            if script_path is not None:
                existing["script_path"] = script_path
            if script_name is not None:
                existing["script_name"] = script_name
            self.notify_changed()
            return existing["id"]
        gid = group_id or f"group_{uuid.uuid4().hex[:8]}"
        entry = {
            "id": gid,
            "name": name,
            "objects": list(object_ids or []),
            "visible": True,
        }
        if kind is not None:
            entry["kind"] = kind
        if params is not None:
            entry["params"] = dict(params)
        if box_features is not None:
            entry["box_features"] = list(box_features)
        if lid_features is not None:
            entry["lid_features"] = list(lid_features)
        if star_bracket_features is not None:
            entry["star_bracket_features"] = list(star_bracket_features)
        if script_path is not None:
            entry["script_path"] = script_path
        if script_name is not None:
            entry["script_name"] = script_name
        self.object_groups.append(entry)
        self.notify_changed()
        return gid

    @undoable("Remove object group")
    def remove_object_group(self, group_id: str) -> bool:
        idx = next((i for i, g in enumerate(self.object_groups) if g["id"] == group_id), None)
        if idx is not None:
            self.object_groups.pop(idx)
            self.notify_changed()
            return True
        return False

    @undoable("Rename object group")
    def rename_object_group(self, group_id: str, new_name: str) -> bool:
        new_name = new_name.strip()
        if not new_name:
            return False
        for g in self.object_groups:
            if g["id"] == group_id:
                g["name"] = new_name
                self.notify_changed()
                return True
        return False

    def object_group_of(self, object_id: str) -> Optional[str]:
        for g in self.object_groups:
            if object_id in g.get("objects", []):
                return g["id"]
        return None

    def _remove_from_group_silent(self, object_id: str) -> None:
        for g in self.object_groups:
            if object_id in g.get("objects", []):
                g["objects"].remove(object_id)

    @undoable("Add to object group")
    def add_to_object_group(self, group_id: str, object_id: str) -> bool:
        self._remove_from_group_silent(object_id)
        for g in self.object_groups:
            if g["id"] == group_id:
                if object_id not in g["objects"]:
                    g["objects"].append(object_id)
                self.notify_changed()
                return True
        return False

    @undoable("Remove from object group")
    def remove_from_object_group(self, object_id: str) -> bool:
        removed = False
        for g in self.object_groups:
            if object_id in g.get("objects", []):
                g["objects"].remove(object_id)
                removed = True
        if removed:
            self.notify_changed()
        return removed

    def object_group_visible(self, group_id: str) -> bool:
        g = next((g for g in self.object_groups if g["id"] == group_id), None)
        return bool(g and g.get("visible", True))

    def set_object_group_visibility(self, group_id: str, visible: bool) -> None:
        for g in self.object_groups:
            if g["id"] == group_id:
                g["visible"] = visible
                for oid in g.get("objects", []):
                    self.set_object_visibility(oid, visible)
        self.notify_changed()

    def select_object_group(self, group_id: str) -> None:
        """Select all visible, pickable bodies belonging to all objects in the group (Björn #150)."""
        g = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not g:
            return
        group_body_ids = set()
        for oid in g.get("objects", []):
            obj = self.object_history.objects.get(oid)
            if obj:
                group_body_ids.update(b for b in obj.body_ids if b in self.bodies and self.bodies[b].pickable)
        for b in self.bodies.values():
            b.selected = b.body_id in group_body_ids
        self.selected_body_ids = [b for b in group_body_ids if b in self.bodies]
        self.notify_changed()

    def object_group_body_ids(self, group_id: str) -> List[str]:
        """Ids of every body that belongs to the objects of a group (Björn #158)."""
        g = next((g for g in self.object_groups if g["id"] == group_id), None)
        out: List[str] = []
        for oid in (g or {}).get("objects", []):
            obj = self.object_history.objects.get(oid)
            if obj:
                out.extend(b for b in obj.body_ids if b in self.bodies and b not in out)
        return out

    @undoable("Move group")
    def move_object_group(self, group_id: str, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> int:
        """Move every body of a group by the same offset, as one undo step (Björn #158). Returns how many moved."""
        n = 0
        for bid in self.object_group_body_ids(group_id):
            if self.move_body(bid, dx, dy, dz) is not None:
                n += 1
        return n

    def has_lids(self) -> bool:
        """True if there are any lid bodies in the document (Björn #151)."""
        return any(getattr(b, "is_lid", False) or b.body_id in self.lids or b.name.lower().endswith(" lid") or b.name.lower().endswith(" lock")
                   for b in self.bodies.values())

    def are_lids_visible(self) -> bool:
        """True if at least one lid is visible."""
        lids = [b for b in self.bodies.values() if getattr(b, "is_lid", False) or b.body_id in self.lids or b.name.lower().endswith(" lid") or b.name.lower().endswith(" lock")]
        return any(b.visible for b in lids) if lids else True

    @undoable("Toggle lids")
    def toggle_lids_visibility(self) -> bool:
        """Toggle visibility of all lid bodies (quick-hide button in viewport HUD) (Björn #151)."""
        lids = [b for b in self.bodies.values() if getattr(b, "is_lid", False) or b.body_id in self.lids or b.name.lower().endswith(" lid") or b.name.lower().endswith(" lock")]
        if not lids:
            return False
        any_vis = any(b.visible for b in lids)
        target = not any_vis
        for b in lids:
            b.visible = target
        self.notify_changed()
        return target

    def is_box_row_group(self, group_id: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        return og.get("kind") == "box_row" or og.get("name", "").startswith("Box in a row")

    def is_star_bracket_group(self, group_id: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        return og.get("kind") == "star_brackets" or og.get("name", "").startswith("Star brackets") or og.get("name", "").startswith("Julstjärna fästen")

    def is_script_group(self, group_id: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        return bool(og and og.get("kind") == "script" and og.get("script_path"))

    def script_group_params(self, group_id: str) -> dict:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og or og.get("kind") != "script":
            return {}
        return dict(og.get("params") or {})

    def script_group_param_spec(self, group_id: str, key: str):
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        script_path = og.get("script_path") if og else None
        if not script_path:
            return None
        from pathlib import Path
        from omacad.scripting.loader import read_info
        p = Path(script_path)
        if not p.is_file():
            return None
        info = read_info(p)
        if info.error:
            return None
        return next((param for param in info.params if param.name == key), None)

    @undoable("Edit Script Parameter")
    def edit_script_group_param(self, group_id: str, key: str, value_text: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og or og.get("kind") != "script":
            return False
        from pathlib import Path
        from omacad.model import expr as exprlib
        from omacad.scripting.loader import read_info
        from omacad.scripting.runner import ScriptRunError, run_script

        script_path = og.get("script_path")
        if not script_path or not Path(script_path).is_file():
            raise ValueError(f"Script file not found: {script_path or '(none)'}")
        info = read_info(Path(script_path))
        if info.error:
            raise ValueError(info.error)
        param = next((p for p in info.params if p.name == key), None)
        if param is None:
            raise ValueError(f"Unknown script parameter: {key}")

        text = str(value_text)
        if param.type in ("float", "int"):
            val = exprlib.evaluate(text, self.parameter_values())
            if not math.isfinite(val):
                raise ValueError("Enter a finite value")
            new_val = int(round(float(val))) if param.type == "int" else float(val)
            if param.min is not None and new_val < param.min:
                raise ValueError(f"{param.title} must be >= {param.min:g}")
            if param.max is not None and new_val > param.max:
                raise ValueError(f"{param.title} must be <= {param.max:g}")
        elif param.type == "bool":
            low = text.strip().lower()
            if low in ("1", "true", "yes", "on"):
                new_val = True
            elif low in ("0", "false", "no", "off"):
                new_val = False
            else:
                val = exprlib.evaluate(text, self.parameter_values())
                if not math.isfinite(val):
                    raise ValueError("Enter 1/0 or true/false")
                new_val = bool(round(float(val)))
        elif param.type == "choice":
            stripped = text.strip()
            matched = next((c for c in param.choices if c == stripped or str(c) == stripped), None)
            if matched is None:
                raise ValueError(f"Must be one of: {', '.join(str(c) for c in param.choices)}")
            new_val = matched
        else:
            new_val = text

        params = dict(og.get("params") or {})
        params[key] = new_val
        # Browser edits commit immediately. Trigger the dedicated Update preset
        # for scripts that otherwise reuse their last preview.
        if (key != "update" and any(p.name == "update" and p.type == "bool" for p in info.params)
                and any(p["values"] == {"update": True} for p in info.presets)):
            params["update"] = True
        og["params"] = params

        old_oids = list(og.get("objects", []))
        self.object_history.sync(self)
        doomed_oids = list(old_oids)
        seen_oids = set(doomed_oids)
        added = True
        while added:
            added = False
            for oid, obj in self.object_history.objects.items():
                if oid not in seen_oids and obj.parent_id in seen_oids:
                    seen_oids.add(oid)
                    doomed_oids.append(oid)
                    added = True
        old_bids = set()
        for oid in doomed_oids:
            obj = self.object_history.objects.get(oid)
            if obj:
                old_bids.update(obj.body_ids)
        for oid in doomed_oids:
            self.delete_object(oid)
        for bid in old_bids:
            self.bodies.pop(bid, None)
            self.body_colors.pop(bid, None)
            self.lids.discard(bid)
            self.print_parts.pop(bid, None)
            self.construction_bodies.discard(bid)
        for oid in doomed_oids:
            self.object_history.objects.pop(oid, None)
            self.object_history.names.pop(oid, None)
        og["objects"] = []
        self.selected_body_ids = []

        try:
            result = run_script(
                self,
                Path(script_path),
                values=params,
                name=og.get("script_name") or og.get("name"),
                group_id=group_id,
            )
        except ScriptRunError as e:
            raise ValueError(e.result.error or "Script execution failed") from e

        og["params"] = dict(result.values)
        self.notify_changed()
        return True

    def star_bracket_features(self, group_id: str) -> List[Any]:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return []
        feat_map = {f.feature_id: f for f in self.timeline.features if f.feature_type == "star_bracket"}
        feats = []
        if og.get("star_bracket_features"):
            for fid in og["star_bracket_features"]:
                if fid in feat_map:
                    feats.append(feat_map[fid])
            if feats:
                return feats
        self.object_history.sync(self)
        for oid in og.get("objects", []):
            obj = self.object_history.objects.get(oid)
            if not obj:
                continue
            for fid in obj.feature_ids:
                f = feat_map.get(fid)
                if f and f not in feats:
                    feats.append(f)
        feats.sort(key=lambda f: (getattr(f, "translation", [0])[0] if getattr(f, "translation", None) else 0.0))
        return feats

    def star_bracket_group_params(self, group_id: str) -> dict:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return {}
        if og.get("params"):
            return dict(og["params"])
        feats = self.star_bracket_features(group_id)
        if not feats:
            return {}
        f0 = feats[0]
        inferred = {
            "assembled": bool(getattr(f0, "assembled", False)),
            "tube_length": float(getattr(f0, "tube_length", 250.0)),
            "tube_size": float(getattr(f0, "tube_size", 10.0)),
            "clearance": float(getattr(f0, "clearance", 0.25)),
            "wall_thickness": float(getattr(f0, "wall_thickness", 2.5)),
            "socket_depth": float(getattr(f0, "socket_depth", 25.0)),
            "hole_diameter": float(getattr(f0, "hole_diameter", 3.5)),
            "hole_offset": float(getattr(f0, "hole_offset", 12.0)),
            "double_holes": bool(getattr(f0, "double_holes", False)),
            "hole_spacing": float(getattr(f0, "hole_spacing", 15.0)),
            "reinforcement": bool(getattr(f0, "reinforcement", True)),
            "post": bool(getattr(f0, "post", False)),
            "post_height": float(getattr(f0, "post_height", 25.0)),
            "second_star": bool(getattr(f0, "second_star", False)),
            "cross_tube_length": float(getattr(f0, "cross_tube_length", 150.0)),
            "outer_angle": float(getattr(f0, "angle", 36.0)),
            "inner_angle": 108.0,
            "foot_width": float(getattr(f0, "foot_width", 40.0)),
            "foot_length": float(getattr(f0, "foot_length", 70.0)),
            "foot_thickness": float(getattr(f0, "foot_thickness", 4.0)),
            "foot_tube_angle": float(getattr(f0, "foot_tube_angle", 36.0)),
            "spacing": 30.0,
            "translation": list(getattr(f0, "translation", [0.0, 0.0, 0.0])),
        }
        for f in feats:
            if getattr(f, "part_type", "") == "inner":
                inferred["inner_angle"] = float(getattr(f, "angle", 108.0))
            elif getattr(f, "part_type", "") == "foot":
                inferred["foot_tube_angle"] = float(getattr(f, "foot_tube_angle", 36.0))
                inferred["foot_width"] = float(getattr(f, "foot_width", 40.0))
                inferred["foot_length"] = float(getattr(f, "foot_length", 70.0))
                inferred["foot_thickness"] = float(getattr(f, "foot_thickness", 4.0))
        og["params"] = inferred
        return inferred

    @undoable("Edit Star Brackets")
    def update_star_bracket_group(self, group_id: str, **new_params) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        params = dict(self.star_bracket_group_params(group_id))
        params.update(new_params)
        og["params"] = params

        assembled = bool(params.get("assembled", False))
        tube_len = float(params.get("tube_length", 250.0))
        tube_s = float(params.get("tube_size", 10.0))
        clr = float(params.get("clearance", 0.25))
        wall_t = float(params.get("wall_thickness", 2.5))
        depth = float(params.get("socket_depth", 25.0))
        h_dia = float(params.get("hole_diameter", 3.5))
        h_off = float(params.get("hole_offset", 12.0))
        double_h = bool(params.get("double_holes", False))
        h_spacing = float(params.get("hole_spacing", 15.0))
        reinf = bool(params.get("reinforcement", True))
        second_star = bool(params.get("second_star", False))
        cross_tube_len = float(params.get("cross_tube_length", 150.0))
        post = bool(params.get("post", False)) or second_star
        if second_star:
            params["post"] = True
        post_h = float(params.get("post_height", 25.0))
        outer_a = float(params.get("outer_angle", 36.0))
        inner_a = float(params.get("inner_angle", 108.0))
        fw = float(params.get("foot_width", 40.0))
        fl = float(params.get("foot_length", 70.0))
        ft = float(params.get("foot_thickness", 4.0))
        fta = float(params.get("foot_tube_angle", 36.0))
        spacing = float(params.get("spacing", 30.0))
        base_trans = list(params.get("translation", [0.0, 0.0, 0.0]))

        feats = self.star_bracket_features(group_id)
        inner_s = tube_s + clr
        span_outer = (inner_s / 2.0) / math.tan(math.radians(max(10.0, outer_a) / 2.0)) + depth + 10.0
        span_inner = (inner_s / 2.0) / math.tan(math.radians(max(10.0, inner_a) / 2.0)) + depth + 10.0
        step1 = span_outer + spacing
        step2 = step1 + span_inner + spacing
        step3 = step2 + 50.0 + spacing

        n_br = "10x" if second_star else "5x"
        n_tubes = "30x" if second_star else "10x"
        for f in feats:
            f.assembled = assembled
            f.tube_length = tube_len
            f.tube_size = tube_s
            f.clearance = clr
            f.wall_thickness = wall_t
            f.socket_depth = depth
            f.hole_diameter = h_dia
            f.hole_offset = h_off
            f.double_holes = double_h
            f.hole_spacing = h_spacing
            f.reinforcement = reinf
            f.post = post
            f.post_height = post_h
            f.second_star = second_star
            f.cross_tube_length = cross_tube_len
            f.foot_width = fw
            f.foot_length = fl
            f.foot_thickness = ft
            f.foot_tube_angle = fta
            f.outer_angle = outer_a
            f.inner_angle = inner_a
            if f.part_type == "outer":
                f.angle = outer_a
                f.name = f"Outer Brackets ({n_br})" if assembled else "Outer Bracket"
                f.translation = [0.0, 0.0, 0.0] if assembled else [base_trans[0], base_trans[1], base_trans[2]]
            elif f.part_type == "inner":
                f.angle = inner_a
                f.name = f"Inner Brackets ({n_br})" if assembled else "Inner Bracket"
                f.translation = [0.0, 0.0, 0.0] if assembled else [base_trans[0] + step1, base_trans[1], base_trans[2]]
            elif f.part_type == "foot":
                f.angle = fta
                f.name = "Foot Supports (2x)" if assembled else "Foot Support"
                f.translation = [0.0, 0.0, 0.0] if assembled else [base_trans[0] + step2, base_trans[1], base_trans[2]]
            elif f.part_type == "tubes":
                f.name = f"Aluminum Tubes ({n_tubes})" if assembled else "Aluminum Tube (sample)"
                f.translation = [0.0, 0.0, 0.0] if assembled else [base_trans[0] + step2, base_trans[1], base_trans[2]]

        self.timeline.clear_cache()
        self.timeline.recompute(self)

        self.object_history.sync(self)
        current_oids = []
        for f in feats:
            oid = self.object_history.owners.get(f.feature_id)
            if oid and oid not in current_oids:
                current_oids.append(oid)
        og["objects"] = current_oids

        self.notify_changed()
        return True

    @undoable("Edit Star Brackets")
    def edit_star_bracket_group_param(self, group_id: str, key: str, expr_text: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        from omacad.model import expr as exprlib
        val = exprlib.evaluate(expr_text, self.parameter_values())
        if not math.isfinite(val):
            raise ValueError("Enter a finite value")
        if key in ("tube_length", "tube_size", "wall_thickness", "socket_depth", "hole_diameter", "foot_width", "foot_length", "foot_thickness", "hole_spacing", "post_height", "cross_tube_length") and val <= 0:
            raise ValueError("This dimension must be greater than zero")
        if key in ("clearance", "spacing", "hole_offset") and val < 0:
            raise ValueError("This value cannot be negative")
        if key in ("outer_angle", "inner_angle", "foot_tube_angle") and (val < 5 or val > 175):
            raise ValueError("Angle must be between 5 and 175 degrees")
        if key in ("assembled", "double_holes", "reinforcement", "post", "second_star"):
            new_val = bool(round(float(val)))
            if key == "second_star" and new_val:
                return self.update_star_bracket_group(group_id, second_star=True, post=True, assembled=True)
            return self.update_star_bracket_group(group_id, **{key: new_val})
        elif key == "outer_angle":
            outer_val = float(val)
            inner_val = max(10.0, min(170.0, outer_val + 72.0))
            foot_ang = max(5.0, min(85.0, 54.0 - outer_val / 2.0))
            return self.update_star_bracket_group(group_id, outer_angle=outer_val, inner_angle=inner_val, foot_tube_angle=foot_ang)
        elif key == "inner_angle":
            inner_val = float(val)
            outer_val = max(10.0, min(160.0, inner_val - 72.0))
            foot_ang = max(5.0, min(85.0, 54.0 - outer_val / 2.0))
            return self.update_star_bracket_group(group_id, outer_angle=outer_val, inner_angle=inner_val, foot_tube_angle=foot_ang)
        else:
            new_val = float(val)
            return self.update_star_bracket_group(group_id, **{key: new_val})

    @undoable("Star Brackets")
    def add_star_brackets(
        self,
        tube_size: float = 10.0,
        tube_length: float = 250.0,
        clearance: float = 0.25,
        wall_thickness: float = 2.5,
        socket_depth: float = 25.0,
        hole_diameter: float = 3.5,
        hole_offset: float = 12.0,
        double_holes: bool = False,
        hole_spacing: float = 15.0,
        reinforcement: bool = True,
        post: bool = False,
        post_height: float = 25.0,
        second_star: bool = False,
        cross_tube_length: float = 150.0,
        outer_angle: float = 36.0,
        inner_angle: float = 108.0,
        foot_width: float = 40.0,
        foot_length: float = 70.0,
        foot_thickness: float = 4.0,
        foot_tube_angle: float = 36.0,
        assembled: bool = False,
        spacing: float = 30.0,
        translation: Any = None,
        group_name: Optional[str] = None,
    ) -> List[Body]:
        from omacad.model.features.star_bracket import StarBracketFeature
        second_star = bool(second_star)
        post = bool(post) or second_star
        base_trans = [float(x) for x in ((0.0, 0.0, 0.0) if translation is None else translation)]
        inner_s = float(tube_size) + float(clearance)
        span_outer = (inner_s / 2.0) / math.tan(math.radians(max(10.0, float(outer_angle)) / 2.0)) + float(socket_depth) + 10.0
        span_inner = (inner_s / 2.0) / math.tan(math.radians(max(10.0, float(inner_angle)) / 2.0)) + float(socket_depth) + 10.0
        step1 = span_outer + float(spacing)
        step2 = step1 + span_inner + float(spacing)
        step3 = step2 + 50.0 + float(spacing)

        created_bodies = []
        created_oids = []
        feature_ids = []
        existing_groups = len([g for g in self.object_groups if g["name"].startswith("Star brackets") or g["name"].startswith("Julstjärna fästen")])
        g_name = group_name or f"Star brackets {existing_groups + 1}"

        n_br = "10x" if second_star else "5x"
        n_tubes = "30x" if second_star else "10x"
        if assembled:
            specs = [
                ("outer", f"Outer Brackets ({n_br})", float(outer_angle), [0.0, 0.0, 0.0]),
                ("inner", f"Inner Brackets ({n_br})", float(inner_angle), [0.0, 0.0, 0.0]),
                ("tubes", f"Aluminum Tubes ({n_tubes})", 0.0, [0.0, 0.0, 0.0]),
            ]
        else:
            specs = [
                ("outer", "Outer Bracket", float(outer_angle), [base_trans[0], base_trans[1], base_trans[2]]),
                ("inner", "Inner Bracket", float(inner_angle), [base_trans[0] + step1, base_trans[1], base_trans[2]]),
                ("tubes", "Aluminum Tube (sample)", 0.0, [base_trans[0] + step2, base_trans[1], base_trans[2]]),
            ]

        for p_type, name, ang, trans in specs:
            fid = self._feature_id("star_bracket")
            feat = StarBracketFeature(
                fid, name, part_type=p_type,
                tube_size=tube_size, tube_length=tube_length, clearance=clearance, wall_thickness=wall_thickness,
                socket_depth=socket_depth, hole_diameter=hole_diameter, hole_offset=hole_offset,
                double_holes=double_holes, hole_spacing=hole_spacing, reinforcement=reinforcement,
                post=post, post_height=post_height,
                second_star=second_star, cross_tube_length=cross_tube_length,
                angle=ang, outer_angle=outer_angle, inner_angle=inner_angle,
                foot_width=foot_width, foot_length=foot_length,
                foot_thickness=foot_thickness, foot_tube_angle=foot_tube_angle,
                assembled=assembled, translation=trans,
            )
            self.timeline.add_feature(feat)
            feature_ids.append(fid)
            feat.execute(self)
            body = self.bodies.get(f"body_{fid}")
            if body:
                created_bodies.append(body)
            self.object_history.sync(self)
            oid = self.object_history.owners.get(fid)
            if oid and oid not in created_oids:
                created_oids.append(oid)

        group_params = {
            "assembled": bool(assembled),
            "tube_length": float(tube_length),
            "tube_size": float(tube_size),
            "clearance": float(clearance),
            "wall_thickness": float(wall_thickness),
            "socket_depth": float(socket_depth),
            "hole_diameter": float(hole_diameter),
            "hole_offset": float(hole_offset),
            "double_holes": bool(double_holes),
            "hole_spacing": float(hole_spacing),
            "reinforcement": bool(reinforcement),
            "post": bool(post),
            "post_height": float(post_height),
            "second_star": bool(second_star),
            "cross_tube_length": float(cross_tube_length),
            "outer_angle": float(outer_angle),
            "inner_angle": float(inner_angle),
            "foot_width": float(foot_width),
            "foot_length": float(foot_length),
            "foot_thickness": float(foot_thickness),
            "foot_tube_angle": float(foot_tube_angle),
            "spacing": float(spacing),
            "translation": list(base_trans),
        }

        if created_oids:
            self.create_object_group(
                g_name,
                created_oids,
                kind="star_brackets",
                params=group_params,
                star_bracket_features=feature_ids,
            )

        self.notify_changed()
        return created_bodies

    def box_row_features(self, group_id: str) -> Tuple[List[Any], List[Any]]:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return [], []
        feat_map = {f.feature_id: f for f in self.timeline.features if f.feature_type == "box"}
        box_feats = []
        lid_feats = []

        if og.get("box_features") or og.get("lid_features"):
            for fid in og.get("box_features", []):
                if fid in feat_map:
                    box_feats.append(feat_map[fid])
            for fid in og.get("lid_features", []):
                if fid in feat_map:
                    lid_feats.append(feat_map[fid])
            if box_feats:
                return box_feats, lid_feats

        self.object_history.sync(self)
        for oid in og.get("objects", []):
            obj = self.object_history.objects.get(oid)
            if not obj:
                continue
            for fid in obj.feature_ids:
                feat = feat_map.get(fid)
                if feat:
                    if getattr(feat, "is_lid", False):
                        if feat not in lid_feats:
                            lid_feats.append(feat)
                    else:
                        if feat not in box_feats:
                            box_feats.append(feat)

        box_feats.sort(key=lambda f: (getattr(f, "translation", [0])[0] if getattr(f, "translation", None) else 0.0))
        lid_feats.sort(key=lambda f: (getattr(f, "translation", [0])[0] if getattr(f, "translation", None) else 0.0))
        return box_feats, lid_feats

    def box_row_group_params(self, group_id: str) -> dict:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return {}
        if og.get("params"):
            p = dict(og["params"])
            if "snap_size" not in p:
                p["snap_size"] = 0.6
                og["params"]["snap_size"] = 0.6
            for k in ("slot_length", "slot_width"):
                if k not in p:
                    p[k] = 0.0
                    og["params"][k] = 0.0
            return p

        box_feats, lid_feats = self.box_row_features(group_id)
        if not box_feats:
            return {}
        f0 = box_feats[0]
        has_lid = bool(lid_feats)
        inner_z = box_row_inner_height(
            f0.height,
            bottom_thickness=getattr(f0, "bottom_thickness", 2.0),
            wall_thickness=getattr(f0, "wall_thickness", 2.0),
            has_lid=has_lid,
            lip_height=getattr(f0, "lip_height", 6.0),
            clearance=getattr(f0, "clearance", 0.2),
        )
        spacing = 0.0
        if len(box_feats) > 1:
            x0 = f0.translation[0] if getattr(f0, "translation", None) else 0.0
            x1 = box_feats[1].translation[0] if getattr(box_feats[1], "translation", None) else 0.0
            spacing = max(0.0, abs(x1 - x0) - f0.length)

        inferred = {
            "count": len(box_feats),
            "length": float(f0.length),
            "width": float(f0.width),
            "height": float(inner_z),
            "spacing": float(spacing),
            "wall_thickness": float(getattr(f0, "wall_thickness", 2.0)),
            "bottom_thickness": float(getattr(f0, "bottom_thickness", 2.0)),
            "outer_round": float(getattr(f0, "outer_round", 0.0)),
            "outer_round_kind": str(getattr(f0, "outer_round_kind", "fillet")),
            "inner_round": float(getattr(f0, "inner_round", 0.0)),
            "inner_round_kind": str(getattr(f0, "inner_round_kind", "fillet")),
            "honeycomb": bool(getattr(f0, "honeycomb", False)),
            "honeycomb_size": float(getattr(f0, "honeycomb_size", 5.0)),
            "honeycomb_wall": float(getattr(f0, "honeycomb_wall", 1.2)),
            "honeycomb_margin": float(getattr(f0, "honeycomb_margin", 2.0)),
            "has_lid": has_lid,
            "lip_height": float(getattr(f0, "lip_height", 6.0)),
            "lip_step": float(getattr(f0, "lip_step", 1.0)),
            "clearance": float(getattr(f0, "clearance", 0.2)),
            "lid_top": float(getattr(f0, "lid_top", 2.0)),
            "snap_size": float(getattr(f0, "snap_size", 0.6)),
            "slot_length": float(getattr(f0, "slot_length", 0.0)),
            "slot_width": float(getattr(f0, "slot_width", 0.0)),
            "tab_size": float(getattr(f0, "tab_size", 4.0)),
            "center": getattr(f0, "center", "bottom_center"),
            "plane_origin": getattr(f0, "plane_origin", None),
            "plane_normal": getattr(f0, "plane_normal", None),
            "plane_u": getattr(f0, "plane_u", None),
            "plane_v": getattr(f0, "plane_v", None),
            "translation": list(getattr(f0, "translation", [0.0, 0.0, 0.0])),
        }
        og["params"] = inferred
        return inferred

    @undoable("Edit Box in a row")
    def update_box_row_group(self, group_id: str, **new_params) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        params = dict(self.box_row_group_params(group_id))
        params.update(new_params)
        og["params"] = params

        n = max(1, int(params.get("count", 1)))
        length = float(params.get("length", 60.0))
        width = float(params.get("width", 40.0))
        height = float(params.get("height", 30.0))
        spacing = float(params.get("spacing", 0.0))
        wall_t = float(params.get("wall_thickness", 2.0))
        bot_t = float(params.get("bottom_thickness", 2.0))
        out_r = float(params.get("outer_round", 0.0))
        out_rk = str(params.get("outer_round_kind", "fillet"))
        in_r = float(params.get("inner_round", 0.0))
        in_rk = str(params.get("inner_round_kind", "fillet"))
        has_lid = bool(params.get("has_lid", False))
        lip_h = float(params.get("lip_height", 6.0))
        lip_s = float(params.get("lip_step", 1.0))
        clearance = float(params.get("clearance", 0.2))
        snap_sz = float(params.get("snap_size", 0.6))
        if "snap_size" not in new_params and "tab_size" in new_params:
            val = float(new_params["tab_size"])
            snap_sz = val if val <= 2.5 else 0.6
        tab_sz = snap_sz
        slot_l = float(params.get("slot_length", 0.0))
        slot_w = float(params.get("slot_width", 0.0))
        params["slot_length"] = slot_l
        params["slot_width"] = slot_w
        params["snap_size"] = snap_sz
        params["tab_size"] = snap_sz
        center = params.get("center", "bottom_center")
        base_trans = list(params.get("translation", [0.0, 0.0, 0.0]))

        outer_h = box_row_outer_height(
            height,
            bottom_thickness=bot_t,
            wall_thickness=wall_t,
            has_lid=has_lid,
            lip_height=lip_h,
            clearance=clearance,
        )

        step_x = length + spacing
        is_centered = (center is True or center == "center" or center == "bottom_center")
        center_offset = -((n - 1) * step_x) / 2.0 if is_centered else 0.0

        box_feats, lid_feats = self.box_row_features(group_id)

        # Handle count increase if needed
        while len(box_feats) < n:
            idx = len(box_feats)
            bx = base_trans[0] + center_offset + idx * step_x
            t_box = [bx, base_trans[1], base_trans[2]]
            b_feat_id = self._feature_id("box")
            b_feat = BoxFeature(
                b_feat_id, f"Box {idx + 1}", length, width, outer_h, center=center,
                plane_origin=params.get("plane_origin"), plane_normal=params.get("plane_normal"),
                plane_u=params.get("plane_u"), plane_v=params.get("plane_v"),
                wall_thickness=wall_t, bottom_thickness=bot_t,
                outer_round=out_r, outer_round_kind=out_rk,
                inner_round=in_r, inner_round_kind=in_rk,
                lip_height=(lip_h if has_lid else 0.0), lip_step=(lip_s if has_lid else 0.0),
                honeycomb=params.get("honeycomb", False),
                honeycomb_size=params.get("honeycomb_size", 5.0),
                honeycomb_wall=params.get("honeycomb_wall", 1.2),
                honeycomb_margin=params.get("honeycomb_margin", 2.0),
                tab_size=tab_sz, snap_size=snap_sz, translation=t_box,
                slot_length=slot_l, slot_width=slot_w,
            )
            self.timeline.add_feature(b_feat)
            box_feats.append(b_feat)

            if has_lid:
                l_feat_id = self._feature_id("box")
                l_feat = BoxFeature(
                    l_feat_id, f"Box {idx + 1} Lid", length, width, outer_h, center=center,
                    plane_origin=params.get("plane_origin"), plane_normal=params.get("plane_normal"),
                    plane_u=params.get("plane_u"), plane_v=params.get("plane_v"),
                    wall_thickness=wall_t, outer_round=out_r, outer_round_kind=out_rk,
                    inner_round=in_r, inner_round_kind=in_rk,
                    lip_height=lip_h, lip_step=lip_s, clearance=clearance,
                    honeycomb=params.get("honeycomb", False), honeycomb_size=params.get("honeycomb_size", 5.0),
                    honeycomb_wall=params.get("honeycomb_wall", 1.2), honeycomb_margin=params.get("honeycomb_margin", 2.0),
                    lid_top=params.get("lid_top", 2.0), tab_size=tab_sz, snap_size=snap_sz, is_lid=True,
                    slot_length=slot_l, slot_width=slot_w, translation=t_box,
                )
                self.timeline.add_feature(l_feat)
                lid_feats.append(l_feat)
                self.lids.add(l_feat_id)

        # Handle count decrease or lid removal if needed
        while len(box_feats) > n:
            extra_b = box_feats.pop()
            self.timeline.features = [f for f in self.timeline.features if f.feature_id != extra_b.feature_id]
            if extra_b.feature_id in self.bodies:
                del self.bodies[extra_b.feature_id]

        target_lids = n if has_lid else 0
        while len(lid_feats) > target_lids:
            extra_l = lid_feats.pop()
            self.timeline.features = [f for f in self.timeline.features if f.feature_id != extra_l.feature_id]
            if extra_l.feature_id in self.bodies:
                del self.bodies[extra_l.feature_id]
            self.lids.discard(extra_l.feature_id)

        # If has_lid turned on from previously False:
        while has_lid and len(lid_feats) < n:
            idx = len(lid_feats)
            bx = base_trans[0] + center_offset + idx * step_x
            t_box = [bx, base_trans[1], base_trans[2]]
            l_feat_id = self._feature_id("box")
            l_feat = BoxFeature(
                l_feat_id, f"Box {idx + 1} Lid", length, width, outer_h, center=center,
                plane_origin=params.get("plane_origin"), plane_normal=params.get("plane_normal"),
                plane_u=params.get("plane_u"), plane_v=params.get("plane_v"),
                wall_thickness=wall_t, outer_round=out_r, outer_round_kind=out_rk,
                inner_round=in_r, inner_round_kind=in_rk,
                lip_height=lip_h, lip_step=lip_s, clearance=clearance,
                honeycomb=params.get("honeycomb", False), honeycomb_size=params.get("honeycomb_size", 5.0),
                    honeycomb_wall=params.get("honeycomb_wall", 1.2), honeycomb_margin=params.get("honeycomb_margin", 2.0),
                    lid_top=params.get("lid_top", 2.0), tab_size=tab_sz, snap_size=snap_sz, is_lid=True,
                slot_length=slot_l, slot_width=slot_w, translation=t_box,
            )
            self.timeline.add_feature(l_feat)
            lid_feats.append(l_feat)
            self.lids.add(l_feat_id)

        # Update all active box features and lid features
        for i in range(n):
            bx = base_trans[0] + center_offset + i * step_x
            t_box = [bx, base_trans[1], base_trans[2]]
            bf = box_feats[i]
            bf.length = length
            bf.width = width
            bf.height = outer_h
            bf.wall_thickness = wall_t
            bf.bottom_thickness = bot_t
            bf.outer_round = out_r
            bf.outer_round_kind = out_rk
            bf.inner_round = in_r
            bf.inner_round_kind = in_rk
            bf.lip_height = (lip_h if has_lid else 0.0)
            bf.lip_step = (lip_s if has_lid else 0.0)
            bf.tab_size = tab_sz
            bf.snap_size = snap_sz
            bf.slot_length = slot_l
            bf.slot_width = slot_w
            bf.honeycomb = bool(params.get("honeycomb", False))
            bf.honeycomb_size = float(params.get("honeycomb_size", 5.0))
            bf.honeycomb_wall = float(params.get("honeycomb_wall", 1.2))
            bf.honeycomb_margin = float(params.get("honeycomb_margin", 2.0))
            bf.translation = t_box

            if has_lid and i < len(lid_feats):
                lf = lid_feats[i]
                lf.length = length
                lf.width = width
                lf.height = outer_h
                lf.wall_thickness = wall_t
                lf.outer_round = out_r
                lf.outer_round_kind = out_rk
                lf.inner_round = in_r
                lf.inner_round_kind = in_rk
                lf.lip_height = lip_h
                lf.lip_step = lip_s
                lf.clearance = clearance
                lf.tab_size = tab_sz
                lf.snap_size = snap_sz
                lf.slot_length = slot_l
                lf.slot_width = slot_w
                lf.honeycomb = bool(params.get("honeycomb", False))
                lf.honeycomb_size = float(params.get("honeycomb_size", 5.0))
                lf.honeycomb_wall = float(params.get("honeycomb_wall", 1.2))
                lf.honeycomb_margin = float(params.get("honeycomb_margin", 2.0))
                lf.translation = t_box

        og["box_features"] = [bf.feature_id for bf in box_feats]
        og["lid_features"] = [lf.feature_id for lf in lid_feats]

        self.timeline.clear_cache()
        self.timeline.recompute(self)

        self.object_history.sync(self)
        current_oids = []
        for bf in box_feats:
            oid = self.object_history.owners.get(bf.feature_id)
            if oid and oid not in current_oids:
                current_oids.append(oid)
        for lf in lid_feats:
            oid = self.object_history.owners.get(lf.feature_id)
            if oid and oid not in current_oids:
                current_oids.append(oid)
        og["objects"] = current_oids

        self.notify_changed()
        return True

    @undoable("Edit Box in a row")
    def edit_box_row_group_param(self, group_id: str, key: str, expr_text: str) -> bool:
        og = next((g for g in self.object_groups if g["id"] == group_id), None)
        if not og:
            return False
        from omacad.model import expr as exprlib
        val = exprlib.evaluate(expr_text, self.parameter_values())
        if not math.isfinite(val):
            raise ValueError("Enter a finite value")
        if key in ("length", "width", "height", "wall_thickness", "bottom_thickness", "count", "lip_height", "tab_size", "snap_size", "honeycomb_size", "honeycomb_wall") and val <= 0:
            raise ValueError("This dimension must be greater than zero")
        if key in ("outer_round", "inner_round", "spacing", "clearance", "slot_length", "slot_width", "honeycomb_margin") and val < 0:
            raise ValueError("This value cannot be negative")
        if key == "count":
            new_val = max(1, int(round(float(val))))
        elif key == "honeycomb":
            new_val = bool(round(float(val)))
        else:
            new_val = float(val)
        return self.update_box_row_group(group_id, **{key: new_val})

    @undoable("Box in a row")
    def add_box_row(
        self,
        count: int = 2,
        length: float = 60.0,
        width: float = 40.0,
        height: float = 30.0,
        spacing: float = 0.0,
        wall_thickness: float = 2.0,
        bottom_thickness: float = 2.0,
        outer_round: float = 0.0,
        outer_round_kind: str = "fillet",
        inner_round: float = 0.0,
        inner_round_kind: str = "fillet",
        honeycomb: bool = False,
        honeycomb_size: float = 5.0,
        honeycomb_wall: float = 1.2,
        honeycomb_margin: float = 2.0,
        has_lid: bool = False,
        lip_height: float = 6.0,
        lip_step: float = 1.0,
        clearance: float = 0.2,
        lid_top: float = 2.0,
        tab_size: float = 4.0,
        snap_size: float = 0.6,
        slot_length: float = 0.0,
        slot_width: float = 0.0,
        center: Any = "bottom_center",
        plane_origin: Any = None,
        plane_normal: Any = None,
        plane_u: Any = None,
        plane_v: Any = None,
        translation: Any = None,
        group_name: Optional[str] = None,
    ) -> List[Body]:
        """Creates boxes in a row with optional slide-over lids, grouped into an object group (Björn #151)."""
        n = max(1, int(count))
        base_trans = [float(x) for x in ((0.0, 0.0, 0.0) if translation is None else translation)]
        step_x = float(length) + float(spacing)
        is_centered = (center is True or center == "center" or center == "bottom_center")
        center_offset = -((n - 1) * step_x) / 2.0 if is_centered else 0.0

        outer_h = box_row_outer_height(
            height,
            bottom_thickness=bottom_thickness,
            wall_thickness=wall_thickness,
            has_lid=has_lid,
            lip_height=lip_height,
            clearance=clearance,
        )

        created_bodies = []
        created_oids = []
        box_feature_ids = []
        lid_feature_ids = []
        existing_groups = len([g for g in self.object_groups if g["name"].startswith("Box in a row")])
        g_name = group_name or f"Box in a row {existing_groups + 1}"

        for i in range(n):
            bx = base_trans[0] + center_offset + i * step_x
            by = base_trans[1]
            bz = base_trans[2]
            t_box = [bx, by, bz]

            box_name = f"Box {i + 1}"
            box_body = self.add_box(
                length, width, outer_h, center=center, name=box_name,
                plane_origin=plane_origin, plane_normal=plane_normal, plane_u=plane_u, plane_v=plane_v,
                wall_thickness=wall_thickness, bottom_thickness=bottom_thickness,
                outer_round=outer_round, outer_round_kind=outer_round_kind,
                inner_round=inner_round, inner_round_kind=inner_round_kind,
                lip_height=(lip_height if has_lid else 0.0),
                lip_step=(lip_step if has_lid else 0.0),
                honeycomb=honeycomb, honeycomb_size=honeycomb_size,
                honeycomb_wall=honeycomb_wall, honeycomb_margin=honeycomb_margin,
                tab_size=tab_size, snap_size=snap_size,
                slot_length=slot_length, slot_width=slot_width,
                translation=t_box,
            )
            created_bodies.append(box_body)
            last_feat = self.timeline.features[-1]
            box_feature_ids.append(last_feat.feature_id)
            self.object_history.sync(self)
            oid = self.object_history.owners.get(last_feat.feature_id)
            if oid and oid not in created_oids:
                created_oids.append(oid)

            if has_lid:
                lid_name = f"Box {i + 1} Lid"
                lid_body = self.add_box(
                    length, width, outer_h, center=center, name=lid_name,
                    plane_origin=plane_origin, plane_normal=plane_normal, plane_u=plane_u, plane_v=plane_v,
                    wall_thickness=wall_thickness,
                    outer_round=outer_round, outer_round_kind=outer_round_kind,
                    inner_round=inner_round, inner_round_kind=inner_round_kind,
                    lip_height=lip_height, lip_step=lip_step,
                    honeycomb=honeycomb, honeycomb_size=honeycomb_size, honeycomb_wall=honeycomb_wall, honeycomb_margin=honeycomb_margin,
                    clearance=clearance, lid_top=lid_top, tab_size=tab_size, snap_size=snap_size, is_lid=True,
                    slot_length=slot_length, slot_width=slot_width, translation=t_box,
                )
                lid_body.is_lid = True
                self.lids.add(lid_body.body_id)
                created_bodies.append(lid_body)
                last_feat = self.timeline.features[-1]
                lid_feature_ids.append(last_feat.feature_id)
                self.object_history.sync(self)
                lid_oid = self.object_history.owners.get(last_feat.feature_id)
                if lid_oid and lid_oid not in created_oids:
                    created_oids.append(lid_oid)

        group_params = {
            "count": n,
            "length": float(length),
            "width": float(width),
            "height": float(height),
            "spacing": float(spacing),
            "wall_thickness": float(wall_thickness),
            "bottom_thickness": float(bottom_thickness),
            "outer_round": float(outer_round),
            "outer_round_kind": str(outer_round_kind),
            "inner_round": float(inner_round),
            "inner_round_kind": str(inner_round_kind),
            "honeycomb": bool(honeycomb),
            "honeycomb_size": float(honeycomb_size),
            "honeycomb_wall": float(honeycomb_wall),
            "honeycomb_margin": float(honeycomb_margin),
            "has_lid": bool(has_lid),
            "lip_height": float(lip_height),
            "lip_step": float(lip_step),
            "clearance": float(clearance),
            "lid_top": float(lid_top),
            "snap_size": float(snap_size),
            "slot_length": float(slot_length),
            "slot_width": float(slot_width),
            "tab_size": float(tab_size),
            "center": center,
            "plane_origin": plane_origin,
            "plane_normal": plane_normal,
            "plane_u": plane_u,
            "plane_v": plane_v,
            "translation": base_trans,
        }

        if created_oids:
            self.create_object_group(
                g_name,
                created_oids,
                kind="box_row",
                params=group_params,
                box_features=box_feature_ids,
                lid_features=lid_feature_ids,
            )

        self.notify_changed()
        return created_bodies

    def toggle_sketch_visibility(self, sketch_id: str) -> None:
        if sketch_id in self.sketches:
            self.sketches[sketch_id].visible = not self.sketches[sketch_id].visible
            self.notify_changed()

    @undoable("Delete Body")
    def delete_body(self, body_id: str) -> None:
        """A real step in the history, so it survives a rebuild (and can be undone)."""
        body = self.bodies.get(body_id)
        if body is None:
            return
        feat = DeleteBodyFeature(self._feature_id("delete"), f"Delete {body.name}", body_id)
        self.timeline.add_feature(feat)
        feat.execute(self)
        self.selected_body_ids = [b for b in self.selected_body_ids if b in self.bodies]
        self.notify_changed()

    def _edit_spline(self, sketch_id: str, method: str, *args):
        sketch = self.sketches.get(sketch_id)
        if not sketch:
            raise KeyError(sketch_id)
        before = sketch.to_dict()
        try:
            result = getattr(sketch, method)(*args)
        except Exception:
            sketch.restore_from_dict(before)
            raise
        if self.record_sketch_change(sketch, before):
            self.timeline.recompute(self)
        return result

    def move_spline_point(self, sketch_id: str, entity_id: str, index: int, pos):
        """One undo step: moves a spline fit point."""
        return self._edit_spline(sketch_id, "move_spline_point", entity_id, index, pos)

    def insert_spline_point(self, sketch_id: str, entity_id: str, pos) -> int:
        """One undo step: adds a fit point on the curve nearest pos."""
        return self._edit_spline(sketch_id, "insert_spline_point", entity_id, pos)

    def set_spline_tangent(self, sketch_id: str, entity_id: str, index: int, vec):
        """One undo step: sets the tangent handle at a fit point."""
        return self._edit_spline(sketch_id, "set_spline_tangent", entity_id, index, vec)

    def delete_sketch_entities(self, sketch_id: str, entity_ids) -> int:
        """Deletes sketch entities and recomputes features that depend on the sketch."""
        sketch = self.sketches.get(sketch_id)
        if not sketch:
            return 0
        before = sketch.to_dict()
        n = sketch.delete_entities(entity_ids)
        self.record_sketch_change(sketch, before)
        if n:
            self.timeline.recompute(self)
            self.notify_changed()
        return n

    # ---- Constraints ---------------------------------------------------------
    DRIVING_DIMS = ("LENGTH", "DIAMETER", "RADIUS")

    def add_constraints(self, sketch_id: str, specs) -> bool:
        """specs: [(ctype, [entity ids], [point names])]. Solves immediately; on a conflict the
        dimensions of the involved entities are released once, and if it still fails the sketch is
        restored. The outcome message is left in self.last_message."""
        sketch = self.sketches.get(sketch_id)
        if not sketch or not specs:
            return False
        before = sketch.to_dict()
        for ctype, refs, pts in specs:
            sketch.constraints.append(SketchConstraint(sketch.new_constraint_id(), ctype, list(refs), list(pts)))
        res = solve_keeping_arcs(sketch, {r for _, refs, _ in specs for r in refs})
        if not res.ok and self._seed_relations(sketch, specs):     # e.g. Vertical on a line drawn level
            res = solve_keeping_arcs(sketch, {r for _, refs, _ in specs for r in refs})
        released = 0
        if res.ok and not all(relation_holds(sketch, c, r, p) for c, r, p in specs):
            # held (fixed) elements are skipped by the solver: a relation between them must already be true
            res = SolveResult(False, None, "The elements are fixed and do not meet this relation",
                              {r for _, refs, _ in specs for r in refs})
        if not res.ok:
            involved = {r for _, refs, _ in specs for r in refs}
            keep = [d for d in sketch.dimensions
                    if d.is_reference or not (d.target_entity_id in involved and d.dim_type in self.DRIVING_DIMS)]
            released = len(sketch.dimensions) - len(keep)
            if released:
                sketch.dimensions = keep
                res = solve_sketch(sketch)
                if res.ok and not all(relation_holds(sketch, c, r, p) for c, r, p in specs):
                    res = SolveResult(False, None, "The elements are fixed and do not meet this relation", involved)
        if not res.ok:
            sketch.restore_from_dict(before)
            self._note_conflicts(sketch, res)
            self.conflict_offer = self._conflict_offer(sketch, ("constraints", [(c, list(r), list(p)) for c, r, p in specs]), res)
            self.last_message = self._over_defined_text(res) + res.message + " - constraint not added."
            return False
        self.record_sketch_change(sketch, before)
        self.last_message = self.sketch_status(sketch) + (f" ({released} conflicting dimension(s) released)" if released else "")
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    def auto_constrain(self, sketch: Sketch, specs) -> int:
        """Adds constraints without notifying or recording undo (used inside a drawing step that
        records its own undo). Constraints that would not solve are dropped. Returns how many stuck."""
        added = 0
        for ctype, refs, pts in specs:
            c = SketchConstraint(sketch.new_constraint_id(), ctype, list(refs), list(pts))
            sketch.constraints.append(c)
            snapshot = sketch.to_dict()
            if solve_keeping_arcs(sketch, refs).ok:
                added += 1
            else:
                sketch.constraints.remove(c)
                sketch.restore_from_dict(snapshot)
        return added

    def extend_line_at(self, sketch_id: str, u: float, v: float, tol: float) -> bool:
        """Extend: the clicked line's nearest end grows to the first curve it meets (one undo step)."""
        from omacad.model.sketch_extend import apply_extend, extend_plan
        return self._sketch_edit(sketch_id, lambda sk: extend_plan(sk, u, v, tol), apply_extend,
                                 "Extend: click near the end of a line that points at another curve.")

    def break_line_at(self, sketch_id: str, u: float, v: float, tol: float) -> bool:
        """Break: cuts the clicked line in two there (at a crossing when one is near), one undo step."""
        from omacad.model.sketch_extend import apply_break, break_plan
        return self._sketch_edit(sketch_id, lambda sk: break_plan(sk, u, v, tol), apply_break,
                                 "Break: click a line where it should be cut (not at its ends).")

    def chamfer_sketch_corner(self, sketch_id: str, corner, line_a_id: str, line_b_id: str, distance: float) -> bool:
        """Sketch Chamfer: cuts the corner of two lines off at `distance` along each (one undo step)."""
        from omacad.model.sketch_extend import apply_chamfer, chamfer_plan
        return self._sketch_edit(sketch_id, lambda sk: chamfer_plan(sk, corner, line_a_id, line_b_id, distance),
                                 apply_chamfer, "Chamfer: pick a corner of two lines, with a distance shorter than both.")

    def _sketch_edit(self, sketch_id, plan_fn, apply_fn, miss: str) -> bool:
        sketch = self.sketches.get(sketch_id)
        plan = plan_fn(sketch) if sketch else None
        if not plan:
            self.last_message = miss
            return False
        before = sketch.to_dict()
        apply_fn(sketch, plan)
        if (sketch.constraints or any(d.dim_type in SOLVER_DIMS for d in sketch.dimensions)) and not solve_sketch(sketch).ok:
            sketch.restore_from_dict(before)
            self.last_message = "That would clash with the sketch's relations - nothing changed."
            return False
        sketch.solve_profiles()
        self.record_sketch_change(sketch, before)
        self.timeline.recompute(self)
        self.notify_changed()
        self.last_message = "Done. " + self.sketch_status(sketch)
        return True

    def remove_constraint(self, sketch_id: str, cid: str) -> bool:
        sketch = self.sketches.get(sketch_id)
        if not sketch or not any(c.cid == cid for c in sketch.constraints):
            return False
        before = sketch.to_dict()
        removed = [c for c in sketch.constraints if c.cid == cid]
        sketch.constraints = [c for c in sketch.constraints if c.cid != cid]
        for c in removed:
            if c.ctype == "OFFSET" and c.refs:
                ent = sketch.get_entity(c.refs[0])
                if ent is not None and getattr(ent, "offset_info", None):
                    ent.offset_info = None
        solve_sketch(sketch)
        self.record_sketch_change(sketch, before)
        if any(c.ctype == "OFFSET" for c in removed):
            self.last_message = "Offset constraint removed. Spline is now independent."
        else:
            self.last_message = "Constraint removed. " + self.sketch_status(sketch)
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    def remove_dimension(self, sketch_id: str, dim_id: str) -> bool:
        """Deletes a dimension (one undo step); the geometry stays where it is and becomes free to move."""
        sketch = self.sketches.get(sketch_id)
        if not sketch or not any(d.dim_id == dim_id for d in sketch.dimensions):
            return False
        before = sketch.to_dict()
        sketch.dimensions = [d for d in sketch.dimensions if d.dim_id != dim_id and d.follows != dim_id]
        solve_sketch(sketch)
        self.record_sketch_change(sketch, before)
        self.last_message = "Dimension deleted. " + self.sketch_status(sketch)
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    def _note_conflicts(self, sketch, res) -> None:
        """Remember the clashing elements so the view can show them in yellow for a moment (SolidWorks)."""
        import time
        ids = {i for i in getattr(res, "conflicts", ()) if sketch.get_entity(i) is not None}
        self.last_conflicts = (sketch.sketch_id, ids, time.monotonic()) if ids else None

    @staticmethod
    def _seed_relations(sketch, specs) -> bool:
        """Turns a line about its middle (same length) to the direction a Horizontal/Vertical asks for, so the
        solver starts near the answer: from a level line, the smallest change that makes it vertical is to shrink
        it to a point. True when something was turned."""
        turned = False
        for ctype, refs, _pts in specs:
            if ctype not in ("HORIZONTAL", "VERTICAL") or not refs:
                continue
            line = sketch.get_entity(refs[0])
            if not isinstance(line, SketchLine):
                continue
            (x1, y1), (x2, y2) = line.p1, line.p2
            half = math.hypot(x2 - x1, y2 - y1) / 2.0
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            if ctype == "HORIZONTAL":
                s_ = 1.0 if x2 >= x1 else -1.0
                line.p1, line.p2 = (mx - s_ * half, my), (mx + s_ * half, my)
            else:
                s_ = 1.0 if y2 >= y1 else -1.0
                line.p1, line.p2 = (mx, my - s_ * half), (mx, my + s_ * half)
            turned = True
        return turned

    CONFLICT_CANDIDATES = 16

    def _apply_request(self, sketch, request) -> "SolveResult":
        """Puts a refused relation or dimension into the sketch and solves (no undo step, no notification)."""
        kind, payload = request
        if kind == "constraints":
            for ctype, refs, pts in payload:
                sketch.constraints.append(SketchConstraint(sketch.new_constraint_id(), ctype, list(refs), list(pts)))
            involved = {r for _, refs, _ in payload for r in refs}
            res = solve_keeping_arcs(sketch, involved)
            if res.ok and not all(relation_holds(sketch, c, r, p) for c, r, p in payload):
                res = SolveResult(False, None, "fixed elements do not meet it", involved)
            if not res.ok and self._seed_relations(sketch, payload):
                res = solve_keeping_arcs(sketch, involved)
            if not res.ok:          # as add_constraints: the elements' own sizes are released once
                keep = [d for d in sketch.dimensions
                        if d.is_reference or not (d.target_entity_id in involved and d.dim_type in self.DRIVING_DIMS)]
                if len(keep) < len(sketch.dimensions):
                    sketch.dimensions = keep
                    res = solve_sketch(sketch)
            return res
        p = payload
        for ctype, refs, pts in p["extra_constraints"]:
            sketch.constraints.append(SketchConstraint(sketch.new_constraint_id(), ctype, list(refs), list(pts)))
        sketch.add_dimension(p["dim_type"], p["target"], p["value"], offset_distance=p["offset"],
                             refs=list(p["refs"]), pts=list(p["pts"]))
        dim = sketch.dimensions[-1]
        dim.expr, dim.moving_entity_id = p["expr"], p["moving_entity_id"]
        return self._solve_anchored(sketch, dim)

    def _conflict_offer(self, sketch, request, res) -> Optional[dict]:
        """The existing relations/dimensions on the clashing elements that, taken away, let the refused one in
        (tried one by one on the sketch, which is put back each time): what the view offers to replace."""
        kind, payload = request
        new_refs = ({r for _, refs, _ in payload for r in refs} if kind == "constraints"
                    else {payload["target"], *payload["refs"]})
        involved = set(getattr(res, "conflicts", ()) or ()) | new_refs
        cands = [("constraint", c.cid, c) for c in sketch.constraints if set(c.refs) & involved]
        cands += [("dimension", d.dim_id, d) for d in sketch.driving_dimensions
                  if ({d.target_entity_id, *d.refs} & involved)]
        choices = []
        snapshot = sketch.to_dict()
        for item_kind, item_id, item in cands[:self.CONFLICT_CANDIDATES]:
            try:
                self._remove_sketch_item(sketch, item_kind, item_id)
                if self._apply_request(sketch, request).ok:
                    choices.append({"kind": item_kind, "id": item_id, "label": self._item_label(sketch, item_kind, item)})
            except Exception:           # a trial only: whatever it hits, the sketch is put back below
                pass
            finally:
                sketch.restore_from_dict(snapshot)
        return {"sketch_id": sketch.sketch_id, "request": request, "choices": choices} if choices else None

    @staticmethod
    def _remove_sketch_item(sketch, kind: str, item_id: str) -> None:
        if kind == "constraint":
            sketch.constraints = [c for c in sketch.constraints if c.cid != item_id]
        else:
            sketch.dimensions = [d for d in sketch.dimensions if d.dim_id != item_id]

    @staticmethod
    def _item_label(sketch, kind: str, item) -> str:
        def name(eid):
            ent = sketch.get_entity(eid)
            return f"{ent.entity_type} {eid.rsplit('_', 1)[-1]}" if ent is not None else eid
        if kind == "constraint":
            what = item.ctype.replace("_", " ").title()
            return f"{what} on " + " and ".join(name(r) for r in item.refs[:2])
        what = {"LENGTH": "Length", "DIAMETER": "Diameter", "RADIUS": "Radius", "ANGLE": "Angle",
                "DISTANCE": "Distance", "HORIZ_DIST": "Horizontal distance", "VERT_DIST": "Vertical distance",
                "PT_LINE_DIST": "Distance"}.get(item.dim_type, item.dim_type.title())
        unit = "°" if item.dim_type == "ANGLE" else " mm"
        return f"{what} {item.value:g}{unit} on {name(item.target_entity_id)}"

    def replace_conflict(self, index: int) -> bool:
        """Takes away the chosen clashing relation/dimension and adds the refused one, as one undo step."""
        offer = self.conflict_offer
        if not offer or not 0 <= index < len(offer["choices"]):
            return False
        sketch = self.sketches.get(offer["sketch_id"])
        if sketch is None:
            return False
        choice = offer["choices"][index]
        before = sketch.to_dict()
        self._remove_sketch_item(sketch, choice["kind"], choice["id"])
        res = self._apply_request(sketch, offer["request"])
        if not res.ok:
            sketch.restore_from_dict(before)
            self.last_message = res.message + " - nothing changed."
            self.notify_changed()
            return False
        self.record_sketch_change(sketch, before)
        self.last_conflicts = None
        self.last_message = f"Replaced {choice['label']}. " + self.sketch_status(sketch)
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    @staticmethod
    def _over_defined_text(res) -> str:
        n = len(getattr(res, "conflicts", ()) or ())
        return f"Over defined: {n} element(s) shown in yellow clash. " if n else ""

    @staticmethod
    def sketch_status(sketch: Sketch) -> str:
        if sketch.dof is None or not sketch.entities:
            return ""
        return "Fully defined" if sketch.dof == 0 else f"Under defined ({sketch.dof} DOF)"

    def add_dimension_constraint(self, sketch_id: str, dim_type: str, target: str, value: float,
                                 refs=(), pts=(), offset: float = 12.0, expr: Optional[str] = None,
                                 moving_entity_id: Optional[str] = None, extra_constraints=()) -> bool:
        """Adds a driving dimension (angle, distance ...) and solves. Restores the sketch and returns
        False with a message if it conflicts with existing constraints."""
        sketch = self.sketches.get(sketch_id)
        if not sketch:
            return False
        before = sketch.to_dict()
        for ctype, constraint_refs, constraint_pts in extra_constraints:
            sketch.constraints.append(SketchConstraint(sketch.new_constraint_id(), ctype,
                                                       list(constraint_refs), list(constraint_pts)))
        tgt = next((e for e in sketch.entities if e.entity_id == target), None)
        if tgt is not None and getattr(tgt, "group", None) and dim_type in ("LENGTH", "DIAMETER", "RADIUS"):
            # a regular polygon has one size: a new side/corner-circle dimension replaces the old one
            members = {m.entity_id for m in sketch.group_entities(tgt)}
            sketch.dimensions = [d for d in sketch.dimensions
                                 if d.is_reference or not (d.target_entity_id in members and d.dim_type in ("LENGTH", "DIAMETER", "RADIUS"))]
        sketch.add_dimension(dim_type, target, value, offset_distance=offset, refs=list(refs), pts=list(pts))
        dim = sketch.dimensions[-1]
        dim.expr = expr
        dim.moving_entity_id = moving_entity_id
        if link_clearances(sketch, [dim]):
            sketch.dimensions.remove(dim)
            sketch.dimensions.append(dim)  # callers read the new dimension as the last one
        res = self._solve_anchored(sketch, dim)
        if not res.ok:
            sketch.restore_from_dict(before)
            self._note_conflicts(sketch, res)
            self.conflict_offer = self._conflict_offer(sketch, ("dimension", dict(
                dim_type=dim_type, target=target, value=value, refs=list(refs), pts=list(pts), offset=offset,
                expr=expr, moving_entity_id=moving_entity_id, extra_constraints=list(extra_constraints))), res)
            self.last_message = self._over_defined_text(res) + res.message + " - dimension not added."
            self.notify_changed()
            return False
        self.record_sketch_change(sketch, before)
        self.last_message = f"Added {dim.dim_id}. " + self.sketch_status(sketch)
        self.timeline.recompute(self)
        self.notify_changed()
        return True

    def _solve_anchored(self, sketch, dim) -> "SolveResult":
        """Solve holding the dimension's anchor still; if other constraints need that anchor to move
        (e.g. a diameter change that shifts a circle held at an edge distance) retry without it."""
        anchor = self._anchor_for(dim)
        if dim.dim_type == "LENGTH" and any(
            constraint.ctype == "CENTER" and dim.target_entity_id in constraint.refs
            for constraint in sketch.constraints
        ):
            anchor = {}  # width/height edits stay centred on their Center constraint axis
        ent = next((e for e in sketch.entities if e.entity_id == dim.target_entity_id), None)
        if isinstance(ent, SketchCircle) and dim.dim_type in ("DIAMETER", "RADIUS"):
            # Rim-to-line dimensions read the radius while building the solver system.
            # Seed all equal holes before that, so their clearances use the new size.
            linked = {ent.entity_id}
            pending = [ent.entity_id]
            while pending:
                current = pending.pop()
                for constraint in sketch.constraints:
                    if constraint.ctype == "EQUAL" and current in constraint.refs:
                        for eid in constraint.refs:
                            if eid not in linked:
                                linked.add(eid)
                                pending.append(eid)
            radius = dim.value / 2.0 if dim.dim_type == "DIAMETER" else dim.value
            for circle in sketch.entities:
                if isinstance(circle, SketchCircle) and circle.entity_id in linked:
                    circle.radius = radius
        if ent is not None and getattr(ent, "group", None) and dim.dim_type in ("LENGTH", "DIAMETER", "RADIUS"):
            ctr = next((m for m in sketch.group_entities(ent) if m.entity_type == "circle"), None)
            if ctr is not None:   # a polygon grows round its centre
                anchor = {"pinned": [(ctr.entity_id, "center")]}
        walls = follower_walls(sketch, dim)
        if walls:  # linked holes move to their own walls, the walls stay
            res = solve_sketch(sketch, **{**anchor, "fixed_ids": [*anchor.get("fixed_ids", []), *walls]})
            if res.ok:
                return res
        res = solve_sketch(sketch, **anchor)
        if not res.ok and anchor and (not dim.refs or dim.moving_entity_id is None):
            res = solve_sketch(sketch)
        return res

    @staticmethod
    def _anchor_for(dim) -> dict:
        """Hold the second picked object still while the first moves to meet it."""
        if any(r.startswith("ref:") for r in dim.refs):
            return {}  # measured to a fixed face edge: the dimensioned point is the only thing that can move
        if dim.refs and dim.dim_type in ("ANGLE", "PT_LINE_DIST", "DISTANCE", "HORIZ_DIST", "VERT_DIST"):
            if dim.moving_entity_id is not None:
                stationary = dim.target_entity_id if dim.moving_entity_id == dim.refs[0] else dim.refs[0]
                return {"fixed_ids": [stationary]}
            # Existing documents and model callers retain their historical anchor.
            if dim.dim_type == "ANGLE":
                return {"fixed_ids": [dim.target_entity_id]}
            if dim.dim_type == "PT_LINE_DIST":
                return {"fixed_ids": [dim.refs[0]]}
            if dim.pts:
                return {"pinned": [(dim.target_entity_id, dim.pts[0])]}
        if dim.dim_type == "LENGTH":
            return {"pinned": [(dim.target_entity_id, "p1")]}
        return {"pinned": [(dim.target_entity_id, "center")]}

    def update_dimension(self, sketch_id: str, dim_id: str, new_value: float, expr: Optional[str] = None) -> bool:
        """Parametrically updates a sketch dimension and recomputes all downstream timeline features."""
        sketch = self.sketches.get(sketch_id)
        dim = next((d for d in sketch.dimensions if d.dim_id == dim_id), None) if sketch else None
        if dim is not None and dim.is_reference:
            self.last_message = "Reference dimensions follow geometry. Convert to driving to edit the value."
            return False
        before = sketch.to_dict() if sketch else None
        if sketch and sketch.set_dimension_value(dim_id, new_value):
            dim = next((d for d in sketch.dimensions if d.dim_id == dim_id), None)
            if dim is not None:
                dim.expr = expr
                if dim.follows:
                    dim.follows = None  # edited on its own: this hole leaves its master's clearance
                else:
                    link_clearances(sketch, [dim])
                    push_value(sketch, dim)
            res = self._solve_anchored(sketch, dim) if dim is not None else solve_sketch(sketch)
            if not res.ok:
                sketch.restore_from_dict(before)
                self.last_message = res.message + " - dimension unchanged."
                self.notify_changed()
                return False
            self.record_sketch_change(sketch, before)
            self.timeline.recompute(self)
            self.notify_changed()
            return True
        return False
