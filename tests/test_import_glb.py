"""Tests for importing GLB/glTF mesh files with selectable mm or meter units."""
import numpy as np
import pytest
import trimesh
from PySide6.QtWidgets import QFileDialog, QInputDialog

from omacad.io.exporter import Exporter
from omacad.model.document import Document
from omacad.ui.controllers.file_session import FileSessionMixin


def test_import_glb_single_mesh_mm_and_meter(tmp_path):
    box = trimesh.creation.box(extents=(2.0, 4.0, 6.0))
    glb_path = tmp_path / "sample_box.glb"
    box.export(str(glb_path))

    doc_mm = Document()
    bodies_mm = Exporter.import_mesh_file(str(glb_path), doc_mm, unit="mm")
    assert len(bodies_mm) == 1
    assert bodies_mm[0].name == "sample_box"
    assert bodies_mm[0].manifold.volume() == pytest.approx(48.0, rel=1e-4)

    doc_m = Document()
    bodies_m = Exporter.import_mesh_file(str(glb_path), doc_m, unit="meter")
    assert len(bodies_m) == 1
    assert bodies_m[0].manifold.volume() == pytest.approx(48.0 * 1e9, rel=1e-4)


def test_import_glb_scene_applies_node_transforms(tmp_path):
    scene = trimesh.Scene()
    m1 = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    m2 = trimesh.creation.box(extents=(4.0, 4.0, 4.0))
    scene.add_geometry(m1, node_name="PartA", geom_name="BoxA")
    tf = np.eye(4)
    tf[:3, 3] = [25.0, 0.0, 0.0]
    scene.add_geometry(m2, node_name="PartB", geom_name="BoxB", transform=tf)

    glb_path = tmp_path / "assembly.glb"
    scene.export(str(glb_path))

    doc = Document()
    bodies = Exporter.import_glb(str(glb_path), doc, unit="mm")
    by_name = {b.name: b for b in bodies}
    assert set(by_name) == {"PartA", "PartB"}
    b_min_x = by_name["PartB"].manifold.bounding_box()[0]
    assert b_min_x == pytest.approx(23.0, abs=1e-4)


def test_import_glb_rejects_unknown_unit(tmp_path):
    glb_path = tmp_path / "box.glb"
    trimesh.creation.box(extents=(1.0, 1.0, 1.0)).export(str(glb_path))
    with pytest.raises(ValueError):
        Exporter.import_glb(str(glb_path), Document(), unit="inch")


class _DummySession(FileSessionMixin):
    def __init__(self):
        self.doc = Document()
        self.status_messages = []

        class _VP:
            def zoom_fit(self):
                pass

            def update(self):
                pass

        class _Lbl:
            def __init__(self, target):
                self._target = target

            def setText(self, text):
                self._target.append(text)

        self.viewport = _VP()
        self.status_label = _Lbl(self.status_messages)


def test_on_import_3mf_prompts_units_for_glb(tmp_path, monkeypatch):
    glb_path = tmp_path / "unit_box.glb"
    trimesh.creation.box(extents=(1.0, 1.0, 1.0)).export(str(glb_path))

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(glb_path), "3D Mesh Files"))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **kw: ("Metres (× 1000)", True))

    sess = _DummySession()
    sess.on_import_3mf()
    assert len(sess.doc.bodies) == 1
    body = next(iter(sess.doc.bodies.values()))
    assert body.manifold.volume() == pytest.approx(1e9, rel=1e-4)
    assert "unit_box.glb" in sess.status_messages[-1]


def test_import_glb_open_surface_mesh_renders_fallback(tmp_path):
    # An open box (top face removed) is not watertight so Manifold is empty,
    # but ImportMeshFeature should still build a RenderMesh for display.
    box = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    open_mesh = trimesh.Trimesh(vertices=box.vertices, faces=box.faces[:-2], process=False)
    glb_path = tmp_path / "open_box.glb"
    open_mesh.export(str(glb_path))

    doc = Document()
    bodies = Exporter.import_glb(str(glb_path), doc, unit="mm")
    assert len(bodies) == 1
    body = bodies[0]
    assert body.manifold.is_empty()
    assert body.render_mesh is not None
    assert len(body.render_mesh.vertices) == len(open_mesh.faces) * 3
    assert len(body.render_mesh.normals) == len(body.render_mesh.vertices)

