"""Grips ("hullingar") that hold a slip-over lid on when the part is turned upside down (report 20261212-102916)."""
import pytest
import manifold3d as m3d
from omacad.io.exporter import Exporter
from omacad.model.features.lid import LidFeature
from omacad.model.document import Document

REPORT = "tests/data/lid_grip_box.omacad"


def _lid(source, **kw):
    return LidFeature("lid", "Lid", "source", **kw).build(source)


@pytest.mark.parametrize("grip", ["barbs", "bead", "ribs"])
def test_grips_reach_exactly_grip_size_past_the_wall(grip):
    doc = Exporter.load_project(REPORT)
    box = doc.bodies["body_box_1"].manifold          # 50 x 50 x 25, lid over the top 5 mm
    plain = _lid(box)
    lid = _lid(box, grip=grip, grip_size=0.3, grip_height=2.0)
    assert lid.status() == m3d.Error.NoError and len(lid.decompose()) == 1
    assert lid.bounding_box() == pytest.approx(plain.bounding_box())   # all inside the lid
    feat = LidFeature("x", "x", "x", grip=grip, grip_size=0.3, grip_height=2.0)
    heights, fractions = zip(*feat.grip_profile())
    peak = 20 + LidFeature.GRIP_START + heights[fractions.index(1.0)] - 0.02
    # the grip's tip lies grip_size inside the box wall at x = ±25
    probe = m3d.CrossSection.square((10, 0.2)).translate((20, -0.1))   # across the middle of the +X side
    inner = (lid.slice(peak) ^ probe).bounds()[0]
    assert inner == pytest.approx(25 - 0.3, abs=0.02)
    interference = (lid ^ box).volume()
    assert interference > 0
    # nothing below the land at the open edge and nothing touches the box with no grip
    assert (plain ^ box).volume() == pytest.approx(0)
    assert (lid ^ box ^ m3d.Manifold.cube((60, 60, LidFeature.GRIP_START - 0.01)).translate((-30, -30, 20))).volume() \
        == pytest.approx(0, abs=1e-9)


def test_faces_toward_the_roof_are_printable_at_45_degrees():
    for grip in ("barbs", "bead", "ribs"):
        for height in (0.2, 2.0, 4.0):
            feat = LidFeature("x", "x", "x", grip=grip, grip_size=0.3, grip_height=height)
            depth = feat.clearance + feat.grip_size
            pts = feat.grip_profile()
            for (z0, f0), (z1, f1) in zip(pts, pts[1:]):
                assert z1 > z0
                if f1 < f0:   # shrinks toward the roof = grows going up when printed roof down
                    assert (z1 - z0) >= depth * (f0 - f1) - 1e-9


def test_barbs_sit_in_the_middle_of_each_side_only():
    box = m3d.Manifold.cube((60, 30, 20))
    lid = _lid(box, grip="barbs")
    touch = (lid ^ box).decompose()
    assert len(touch) == 4
    for piece in touch:
        x0, y0, _, x1, y1, _ = piece.bounding_box()
        assert (x1 - x0 == pytest.approx(60.5 / 3, abs=0.1)) or (y1 - y0 == pytest.approx(30.5 / 3, abs=0.1))


def test_grip_too_tall_for_the_overlap_and_round_body():
    box = m3d.Manifold.cube((30, 30, 20))
    with pytest.raises(ValueError, match="overlap"):
        _lid(box, grip="bead", grip_height=6)
    cyl = m3d.Manifold.cylinder(20, 15, 15, 64)
    lid = _lid(cyl, grip="bead")
    assert len(lid.decompose()) == 1 and (lid ^ cyl).volume() > 0


def test_grip_saved_undone_and_edited():
    doc = Document()
    doc.add_box(30, 20, 20)
    bid = next(iter(doc.bodies))
    feat = doc.add_lid(bid, grip="barbs", grip_size=0.4)
    lid_id = "body_" + feat.feature_id
    volume = doc.bodies[lid_id].manifold.volume()
    data = Exporter.document_to_dict(doc) if hasattr(Exporter, "document_to_dict") else None
    again = Document()
    Exporter.apply_dict(again, data)
    again.timeline.recompute(again)
    lid = next(f for f in again.timeline.features if f.feature_type == "lid")
    assert (lid.grip, lid.grip_size) == ("barbs", 0.4)
    assert again.bodies[lid_id].manifold.volume() == pytest.approx(volume)
    doc.undo()
    assert lid_id not in doc.bodies
    doc.redo()
    assert doc.bodies[lid_id].manifold.volume() == pytest.approx(volume)


def test_dialog_grip_choice(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from omacad.ui.dialogs.lid_dlg import LidDialog
    from omacad.ui.feature_edit import edit_feature
    from omacad.ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    try:
        win.doc.add_box(30, 20, 20)
        win.doc.add_lid(next(iter(win.doc.bodies)), grip="bead")
        seen = {}

        def accept(dlg):
            seen["grip"] = dlg.grip.currentData()
            assert dlg.fields["grip_size"].isEnabled()
            dlg.grip.setCurrentIndex(dlg.grip.findData("ribs"))
            return 1
        monkeypatch.setattr(LidDialog, "exec", accept)
        assert edit_feature(win, win.doc, 1)
        assert seen["grip"] == "bead"
        assert win.doc.timeline.features[1].grip == "ribs"
        dlg = LidDialog(win.doc)
        assert not dlg.fields["grip_size"].isEnabled()
        assert dlg.values()[1]["grip"] == "none"
        dlg.close()
    finally:
        win.close()
        app.processEvents()
