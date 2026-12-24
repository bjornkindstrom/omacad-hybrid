"""Contextual sketch instructions, shared by the panel and viewport."""
STEPS = {
    "LINE": ("Pick the start point", "Pick the end point; click again to continue the chain"),
    "RECT": ("Pick the first corner", "Pick the opposite corner"),
    "ROUNDED_RECT": ("Pick the first corner", "Pick the opposite corner"),
    "CENTER_RECT": ("Pick the centre", "Pick a corner"),
    "CENTER_ROUNDED_RECT": ("Pick the centre", "Pick a corner"),
    "CIRCLE": ("Pick the centre", "Set the diameter"),
    "ELLIPSE": ("Pick the centre", "Set the major axis and angle", "Set the minor axis (full width)"),
    "SLOT": ("Pick the first centre", "Set the centre distance and angle", "Set the width; total length = centre distance + width"),
    "CENTER_ARC": ("Pick the centre", "Set the radius and start angle", "Set the sweep angle; negative turns clockwise"),
    "ARC": ("Pick the start point", "Pick the end point", "Set the radius or pick a point on the arc"),
    "POLYGON": ("Pick the centre", "Set the side length and number of sides"),
}


def tool_hint(view):
    tool = view.sketch_tool
    start = view.sketch_start_uv
    second = view.sketch_second_uv
    if tool in STEPS:
        steps = STEPS[tool]
        phase = 0 if start is None else 2 if second is not None and len(steps) > 2 else 1
        escape = "previous point" if second is not None else "cancel shape"
        keys = "Click: place point · Esc: leave tool" if start is None else f"Enter: confirm value / point · Tab: next field · Esc: clear typed values, then {escape}"
        return f"Step {phase + 1}/{len(steps)} — {steps[phase]}\n{keys}"
    if tool == "MOVE":
        phase = "place" if start is not None else getattr(view, "_move_phase", "pick")
        return {"pick": "Step 1/3 — Select elements. Enter: choose base point · Esc: cancel",
                "base": "Step 2/3 — Pick the base point, or type a displacement. Esc: cancel",
                "place": "Step 3/3 — Place the elements. Enter: apply · Esc: cancel"}.get(phase, "Place the elements. Enter: apply · Esc: cancel")
    if tool in ("SPLINE", "CONTROL_SPLINE"):
        return "Click to add a point. Enter / double-click: finish · Esc: cancel"
    if tool == "DIMENSION":
        return ("Place the dimension. Esc: cancel dimension" if getattr(view, "_dim_place", None)
                else "Select geometry to measure, then place the dimension. Esc: clear the pending selection")
    return None


def update_tool_hint(view):
    """Set the complete text once; unchanged frames do not relayout the panel."""
    hint = tool_hint(view)
    relation = snap_hint(view)
    if hint:
        view.tool_panel.set_hint(hint + ("\n" + relation if relation else ""))
    if view.tool_panel.hint.toolTip() != relation:
        view.tool_panel.hint.setToolTip(relation)


def snap_hint(view):
    """Describe snapping separately from the relations the tool will request."""
    from omacad.ui.viewport.pointer_mixin import _ctrl_held
    if not view.active_snap or view.active_snap.snap_type == "NONE":
        return ""
    target = view.active_snap.label or view.active_snap.snap_type.replace("_", " ").lower()
    if not view.sketch_palette.chk_auto_constraints.isChecked() or _ctrl_held():
        return f"Snap: {target} · position only (auto constraints off)"
    if view.sketch_tool == "LINE" and view.sketch_start_uv is not None and view.sketch_current_uv is not None:
        from omacad.model.sketch_entities import SketchLine
        line = SketchLine("__preview__", view.sketch_start_uv, view.sketch_current_uv)
        specs = view._auto_constrain_line(view.doc.active_sketch, line, preview=True)
        from omacad.model.sketch_relations import relation_name
        names = list(dict.fromkeys(relation_name(view.doc.active_sketch, kind) for kind, _, _ in specs))
        return f"Snap: {target} · " + ("adds " + ", ".join(names) if names else "position only; no matching automatic relation")
    return f"Snap: {target} · automatic relations enabled (Ctrl: position only)"
