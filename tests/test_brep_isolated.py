"""B-rep fillet/chamfer run in a helper process (omacad/model/brep/isolated.py): OpenCascade segfaulted the whole app
on a fillet of a shelled box's outer rim with r = the wall (crash 2026-12-13 13:42, coredump PID 2134501)."""
import math

import pytest

from omacad import applog
from omacad.model import brep
from omacad.model.document import Document

pytestmark = pytest.mark.skipif(not brep.available(), reason="cadquery-ocp not installed")

SHELLED = 50 * 50 * 25 - 46 * 46 * 23          # 50x50x25 box, 2 mm wall, top open
RIM = ((0.0, 0.0, 25.0), (50.0, 0.0, 25.0))      # outer top rim edge along X


@pytest.fixture
def brep_on():
    brep.set_enabled(True)
    yield
    brep.set_enabled(False)


def shelled_box(doc):
    from omacad.scripting.api import ScriptContext
    ctx = ScriptContext(doc)
    b = ctx.box(50, 50, 25)
    ctx.shell(b, 2.0, open_top=True)
    body = doc.bodies[b.id]
    assert body.is_brep and brep.volume(body.brep) == pytest.approx(SHELLED, rel=1e-9)
    return body


def rim_edge(shape):
    from omacad.model.brep import rounding
    (edge,) = [e for e in rounding.edges(shape)
               if abs(rounding.edge_points(e, (0.5,))[0] - (25.0, 0.0, 25.0)).max() < 1e-6]
    return edge


def test_opencascade_crash_on_rim_fillet_is_caught_and_the_helper_restarts(brep_on):
    """The exact crash: in this process it is a SIGSEGV (pytest would die here); in the helper it is OcctCrashed."""
    from omacad.model.brep import isolated, rounding
    shape = shelled_box(Document()).brep
    with pytest.raises(isolated.OcctCrashed):
        rounding.fillet(shape, [(rim_edge(shape), 2.0)])
    ok = rounding.fillet(shape, [(rim_edge(shape), 1.0)])         # a fresh helper takes the next job
    assert brep.volume(ok) == pytest.approx(SHELLED - 50 * (1 - math.pi / 4), rel=1e-9)


def test_fillet_feature_survives_the_crash_and_falls_back(brep_on):
    doc = Document()
    body = shelled_box(doc)
    doc.add_fillet([RIM], 2.0, "fillet")                           # crashed Omacad before 0.9.9.80.283
    assert "OpenCascade crashed" in applog.tail(20)
    assert body.body_id in doc.bodies
    doc.undo()
    doc.add_fillet([RIM], 1.0, "fillet")
    body = doc.bodies[body.body_id]
    assert body.is_brep and brep.volume(body.brep) == pytest.approx(SHELLED - 50 * (1 - math.pi / 4), rel=1e-9)


def test_helper_result_equals_in_process_result(brep_on):
    """Shape and edges survive the trip through the helper: same chamfer (two distances, flipped) both ways."""
    from omacad.model.brep import rounding
    shape = shelled_box(Document()).brep
    items = [(rim_edge(shape), 1.0)]
    here = rounding.chamfer_here(shape, items, 1.5, True)
    there = rounding.chamfer(shape, items, 1.5, True)
    assert brep.volume(there) == pytest.approx(brep.volume(here), rel=1e-12)
    assert brep.volume(there) == pytest.approx(SHELLED - 50 * 1.0 * 1.5 / 2, rel=1e-9)


def test_runs_in_process_when_the_helper_cannot_start(brep_on, monkeypatch):
    """A build where the helper does not start (frozen exe without freeze_support, ...) keeps B-rep fillets."""
    from omacad.model.brep import isolated, rounding
    isolated.shutdown()
    monkeypatch.setattr(isolated, "_start", lambda: (_ for _ in ()).throw(OSError("no spawn here")))
    monkeypatch.setattr(isolated, "_no_helper", "")
    shape = shelled_box(Document()).brep
    ok = rounding.fillet(shape, [(rim_edge(shape), 1.0)])
    assert isolated._no_helper and "no spawn here" in isolated._no_helper
    assert brep.volume(ok) == pytest.approx(SHELLED - 50 * (1 - math.pi / 4), rel=1e-9)
