"""From model to print: Inspect > Print Check, Export > Open in Slicer and a sketch as DXF."""
from pathlib import Path

from omacad import applog, busy, slicers
from omacad.ui.settings import get_settings


def bodies_to_print(doc):
    """The selected bodies, else every visible one; helpers (construction bodies) are never printed."""
    real = [b for b in doc.bodies.values() if not b.construction]
    return [b for b in real if b.body_id in doc.selected_body_ids] or [b for b in real if b.visible]


def run_check(window) -> None:
    from PySide6.QtWidgets import QMessageBox
    from omacad.model import print_check
    from omacad.ui.dialogs import PrintCheckDialog
    if window.doc.active_sketch:
        window.on_finish_sketch()
    chosen = [b.body_id for b in bodies_to_print(window.doc)]
    if not chosen:
        QMessageBox.information(window, "Print Check", "There is no visible body to check.")
        return
    viewport = window.viewport
    values = {"angle": print_check.OVERHANG_DEG, "wall": print_check.MIN_WALL, "bed": list(print_check.BED)}
    values.update(get_settings().get("print_check") or {})
    scope = window.doc.bodies[chosen[0]].name if len(chosen) == 1 else f"{len(chosen)} bodies"
    dlg = PrintCheckDialog(values, scope, viewport)
    dlg.place(viewport.size())

    def mark(issues):
        viewport.set_preview(None)          # also drops anything still being prepared
        viewport.preview_mesh = print_check.highlight_mesh(issues)
        # one finding is drawn through the bodies ("cut"), as bodies overlap where nothing shows from outside
        viewport.preview_op = "cut" if len(issues) == 1 else "new_body"
        viewport.update()

    def check():
        limits = dlg.values()
        get_settings().set("print_check", {**(get_settings().get("print_check") or {}), **limits})    # keeps the printer's name
        viewport.update()                   # the build plate has the same size
        bodies = [window.doc.bodies[bid] for bid in chosen if bid in window.doc.bodies]
        issues = busy.run("Checking for printing…", lambda: print_check.check_bodies(
            bodies, limits["angle"], limits["wall"], limits["bed"]))
        dlg.show_issues(issues)
        window.status_label.setText(f"Print Check: {len(issues)} to look at." if issues else "Print Check: nothing found.")

    def finished(*_):
        viewport.set_preview(None)
        dlg.deleteLater()

    dlg.issues_chosen.connect(mark)
    dlg.check_requested.connect(check)
    dlg.slicer_requested.connect(lambda: open_in_slicer(window, chosen))
    dlg.finished.connect(finished)
    dlg.show()
    check()


def set_printer(window, bed, name=None) -> None:
    """The printer's size, for the build plate and Print Check alike; choosing one shows the plate."""
    from omacad.ui.printer_choice import store_bed
    store_bed(bed, name)
    if not get_settings().get("build_plate", False):
        window.viewport.toggle_build_plate()
    window.viewport.update()
    window.inspector.refresh_selection()


def fill_printer_menu(window, menu) -> None:
    """View > Printer: the known printers, the one in use ticked, and one's own size."""
    from omacad.model.build_plate import PRINTERS, printers_of
    from omacad.ui.viewport.build_plate_mixin import chosen_printer, printer_bed
    menu.clear()
    now = printer_bed()
    known = printers_of(now, chosen_printer())[:1]
    for name, bed in PRINTERS.items():
        act = menu.addAction(name)
        act.setCheckable(True)
        act.setChecked(name in known)
        act.triggered.connect(lambda _=False, b=bed, n=name: set_printer(window, b, n))
    menu.addSeparator()
    own = menu.addAction("Other size…" if known else f"Other size ({' × '.join(f'{v:g}' for v in now)} mm)…")
    own.setCheckable(True)
    own.setChecked(not known)
    own.triggered.connect(lambda: ask_printer_size(window))


def ask_printer_size(window) -> None:
    from PySide6.QtWidgets import QInputDialog
    from omacad.ui.viewport.build_plate_mixin import printer_bed
    text, ok = QInputDialog.getText(window, "Printer size", "Width × depth × height in mm:",
                                    text=" x ".join(f"{v:g}" for v in printer_bed()))
    if not ok:
        return
    bed = parse_size(text)
    if bed is None:
        window.status_label.setText("Printer size: write three sizes from 1 to 5000 mm, for example 256 x 256 x 256.")
        return
    set_printer(window, bed)


def parse_size(text: str):
    """[x, y, z] from "256 x 256 x 256" (also × or *, and a decimal comma); None if it is not a size."""
    import re
    parts = re.split(r"[x×*]", text.lower().replace("mm", "").replace(",", "."))
    try:
        size = [float(p) for p in parts]
    except ValueError:
        return None
    return size if len(size) == 3 and all(1.0 <= v <= 5000.0 for v in size) else None


def split_to_fit(window, body_id: str) -> None:
    """Split Body on a body too large for the printer, with a plane placed where the cut helps the most. Cancel takes
    the plane away again; with the split it is one undo step."""
    from omacad.model.build_plate import suggest_cut
    from omacad.ui.viewport.build_plate_mixin import printer_bed
    doc = window.doc
    cut = suggest_cut(doc.bodies[body_id].manifold.bounding_box(), printer_bed())
    if cut is None:
        return
    axis, position = cut
    base = doc.origin_planes[("YZ", "XZ", "XY")[axis]]
    if window.inspector.current_tool_dlg is not None:
        window.inspector.current_tool_dlg.reject()      # may take back a plane of its own first
    plane_id = doc.add_construction_plane(base, position * float(base.normal[axis]))
    made = doc.undo_stack[-1]
    window.prompt_split_body(body_id, plane_id)

    def finished(result):
        if result:
            doc.merge_undo(made, "Split Body")
        elif doc.undo_stack and doc.undo_stack[-1] is made:
            doc.undo_stack.pop()
            doc.construction_planes.pop(plane_id, None)
            doc.notify_changed()

    window.inspector.current_tool_dlg.finished.connect(finished)


def _choose_slicer(window, found: dict):
    """The only slicer there is, else the user's pick (the last one first)."""
    from PySide6.QtWidgets import QInputDialog
    names = list(found)
    if len(names) == 1:
        return names[0]
    last = get_settings().get("slicer")
    name, ok = QInputDialog.getItem(window, "Open in Slicer", "Slicer:", names,
                                    names.index(last) if last in names else 0, False)
    if ok:
        get_settings().set("slicer", name)
    return name if ok else None


def open_in_slicer(window, body_ids=None) -> bool:
    """Writes the bodies (chosen, else selected, else all visible) as 3MF and opens it in a slicer."""
    from PySide6.QtWidgets import QMessageBox
    from omacad.hybrid_paths import DATA_DIR
    from omacad.io.exporter import Exporter
    doc = window.doc
    ids = [bid for bid in body_ids or [b.body_id for b in bodies_to_print(doc)] if bid in doc.bodies]
    if not ids:
        QMessageBox.information(window, "Open in Slicer", "There is no visible body to open.")
        return False
    found = slicers.find_slicers()
    if not found:
        QMessageBox.information(window, "Open in Slicer", "No slicer was found (Bambu Studio, OrcaSlicer or PrusaSlicer). "
                                "File > Export All as 3MF saves a file that any slicer opens.")
        return False
    name = _choose_slicer(window, found)
    if name is None:
        return False
    title = doc.bodies[ids[0]].name if len(ids) == 1 else (Path(doc.name).stem if doc.name else "model")
    path = DATA_DIR / "slicer" / slicers.file_name(title)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not busy.run("Exporting 3MF…", lambda: Exporter.export_bodies_to_3mf(
                doc, ids, str(path), slots=name == "OrcaSlicer")):
            raise OSError("the 3MF file could not be written")
        slicers.open_file(found[name], path)
    except OSError as error:
        applog.log("slicer", f"{name}: {error!r}")
        QMessageBox.warning(window, "Open in Slicer", f"{name} could not be opened:\n{error}")
        return False
    window.status_label.setText(f"Opened in {name}: {path.name}")
    return True


def export_sketch_dxf(window, sketch_id: str) -> None:
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from omacad.io.dxf import sketch_to_dxf
    sketch = window.doc.sketches.get(sketch_id)
    if sketch is None:
        return
    text = sketch_to_dxf(sketch)
    if not text:
        QMessageBox.information(window, "Export Sketch as DXF", "The sketch has no curves to export.")
        return
    default = slicers.file_name(sketch.name)[:-4] + ".dxf"
    path, _ = QFileDialog.getSaveFileName(window, "Export Sketch as DXF", default, "DXF Files (*.dxf)")
    if not path:
        return
    if not path.lower().endswith(".dxf"):
        path += ".dxf"
    try:
        Path(path).write_text(text, encoding="ascii")
    except OSError as error:
        QMessageBox.warning(window, "Export Sketch as DXF", f"Could not save to:\n{path}\n{error}")
        return
    window.status_label.setText(f"Sketch saved as DXF: {path}")
