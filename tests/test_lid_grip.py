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
            assert dlg.fields["grip_size"].isEnabled() and dlg.groove.isEnabled()
            dlg.grip.setCurrentIndex(dlg.grip.findData("ribs"))
            assert not dlg.groove.isEnabled() and dlg.values()[1]["groove"] is False
            return 1
        monkeypatch.setattr(LidDialog, "exec", accept)
        assert edit_feature(win, win.doc, 1)
        assert seen["grip"] == "bead"
        assert win.doc.timeline.features[1].grip == "ribs"
        dlg = LidDialog(win.doc)
        assert not dlg.fields["grip_size"].isEnabled()
        assert dlg.values()[1]["grip"] == "none"
        dlg.grip.setCurrentIndex(dlg.grip.findData("barbs"))
        assert dlg.values()[1]["groove"] is True   # on by default: a grip on a smooth wall does not hold
        dlg.close()
    finally:
        win.close()
        app.processEvents()


@pytest.mark.parametrize("grip", ["barbs", "bead"])
def test_groove_in_the_body_takes_the_grip_with_clearance_all_round(grip):
    doc = Exporter.load_project(REPORT)
    box = doc.bodies["body_box_1"].manifold
    feat = LidFeature("x", "x", "x", grip=grip, groove=True)
    lid, groove = feat.parts(box)
    grooved = feat.cut_groove(box, groove)
    assert box.volume() - grooved.volume() > 0
    assert grooved.genus() == box.genus() and len(grooved.decompose()) == 1
    assert (lid ^ grooved).volume() == pytest.approx(0, abs=1e-9)   # seated, nothing presses
    assert (lid ^ box).volume() > 0                                  # but the grip catches the wall above it
    # the lid moved up by less than the clearance still clears; moved up by the grip's reach it hits the groove
    assert (lid.translate((0, 0, 0.2)) ^ grooved).volume() == pytest.approx(0, abs=1e-9)
    assert (lid.translate((0, 0, 1.0)) ^ grooved).volume() > 0
    # the groove's ceiling never rises steeper than 45 degrees (printed standing on its base)
    pts = feat.groove_profile()
    for (z0, r0), (z1, r1) in zip(pts, pts[1:]):
        assert z1 > z0 and (r0 - r1) <= (z1 - z0) + 1e-9


def test_ribs_and_no_groove_leave_the_body_alone():
    box = m3d.Manifold.cube((30, 30, 20))
    assert LidFeature("x", "x", "x", grip="ribs", groove=True).parts(box)[1] is None
    assert LidFeature("x", "x", "x", grip="barbs").parts(box)[1] is None


def test_groove_refused_when_the_wall_is_too_thin():
    thin = m3d.Manifold.cube((30, 30, 20)) - m3d.Manifold.cube((29.4, 29.4, 20)).translate((0.3, 0.3, 1))
    feat = LidFeature("x", "x", "x", grip="bead", groove=True)
    with pytest.raises(ValueError, match="too thin"):
        feat.checked(thin)


def test_document_cuts_groove_and_undo_restores_the_body():
    doc = Document()
    doc.add_box(30, 20, 20)
    bid = next(iter(doc.bodies))
    whole = doc.bodies[bid].manifold.volume()
    feat = doc.add_lid(bid, grip="barbs", groove=True)
    grooved = doc.bodies[bid].manifold.volume()
    assert grooved < whole
    assert (doc.bodies["body_" + feat.feature_id].manifold ^ doc.bodies[bid].manifold).volume() \
        == pytest.approx(0, abs=1e-9)
    doc.timeline.recompute(doc)
    assert doc.bodies[bid].manifold.volume() == pytest.approx(grooved)
    again = Document()
    Exporter.apply_dict(again, Exporter.document_to_dict(doc))
    again.timeline.recompute(again)
    assert again.bodies[bid].manifold.volume() == pytest.approx(grooved)
    doc.undo()
    assert doc.bodies[bid].manifold.volume() == pytest.approx(whole)
    # the lid stays its own object; the box keeps its object
    doc.redo()
    owners = doc.object_history.owners
    assert owners[feat.feature_id] != owners[doc.timeline.features[0].feature_id]
