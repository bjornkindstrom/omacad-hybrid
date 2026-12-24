"""Export > Timeline Video: which steps are shown, for how long, and that the design is left alone."""
import shutil

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.ui import media_export, timeline_video as tv
from tests.test_media_export import FakeView, _probe, _rgb


def design():
    """Two boxes, a sketch (nothing to see), then the second box cut out of the first."""
    doc = Document()
    a = doc.add_box(30, 30, 10)
    b = doc.add_box(10, 10, 30, translation=[10, 10, 0])
    doc.start_sketch()
    doc.finish_sketch()
    doc.combine_bodies(a.body_id, b.body_id, "cut")
    return doc


def volumes(stages):
    return [sorted(round(b.manifold.volume()) for b in stage.values()) for stage in stages]


def test_every_step_that_changes_a_body_is_a_stage():
    assert volumes(tv.build_stages(design())) == [[9000], [3000, 9000], [8000]]
    assert tv.build_stages(Document()) == []


def test_a_body_hidden_in_the_finished_design_stays_out():
    doc = Document()
    doc.add_box(30, 30, 10)
    hidden = doc.add_box(10, 10, 10, translation=[50, 0, 0])
    doc.bodies[hidden.body_id].visible = False
    assert volumes(tv.build_stages(doc)) == [[9000]]


def test_frames_follow_the_speed_and_everything_is_put_back():
    QApplication.instance() or QApplication([])
    doc = design()
    before = doc.snapshot()
    view = FakeView(doc)
    shown = []
    stages = tv.build_stages(doc)
    for _ in tv.timeline_frames(view, stages, 1.0, 10, turn=True):
        shown.append(stages.index(view.replay_bodies))
    assert shown == [0] * 10 + [1] * 10 + [2] * 30 and len(shown) == tv.frame_count(3, 1.0, 10)
    angles = np.unwrap(np.radians([a for a, _, _ in view.grabs]))
    assert np.allclose(np.diff(angles), np.radians(360 / (tv.SECONDS_PER_TURN * 10)))
    assert view.replay_bodies is None and view.azimuth == 30.0 and not view.capture_model_only
    assert doc.snapshot() == before


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_video_has_every_frame(tmp_path):
    QApplication.instance() or QApplication([])
    doc = design()
    path = tmp_path / "steps.gif"
    stages = tv.build_stages(doc)
    count = tv.frame_count(len(stages), 0.2, 15)
    assert media_export.write_video(tv.timeline_frames(FakeView(doc), stages, 0.2, 15, False), count, str(path))
    assert int(_probe(path)["nb_read_frames"]) == count


def test_real_view_draws_the_earlier_steps_and_then_the_document_again():
    from PySide6.QtTest import QTest
    from omacad.ui.viewport.viewport import Viewport3D
    app = QApplication.instance() or QApplication([])
    if app.platformName() in ("offscreen", "minimal"):
        pytest.skip("needs a display (GL)")
    doc = Document()
    doc.add_box(20, 20, 20)
    doc.add_box(20, 20, 20, translation=[40, 0, 0])
    view = Viewport3D(doc)
    view.resize(400, 300)
    view.show()
    try:
        QTest.qWait(1200)

        def drawn(image):
            rgb = _rgb(image)
            return int(np.any(rgb != rgb[0, 0], axis=2).sum())
        finished = drawn(media_export.model_image(view))
        sizes = [drawn(i) for i in tv.timeline_frames(view, tv.build_stages(doc), 0.1, 10, False)]
        assert 0 < sizes[0] < 0.8 * sizes[-1] and sizes[-1] == finished
        assert drawn(media_export.model_image(view)) == finished
    finally:
        view.close()
