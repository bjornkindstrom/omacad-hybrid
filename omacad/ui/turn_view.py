"""A 3D view beside a guide that only turns and zooms."""
import hashlib

from PySide6.QtCore import QPointF, Qt

from omacad.model.document import Document
from omacad.ui.viewport import Viewport3D

MESHES = 300                # shapes to remember


class TurnView(Viewport3D):
    """Only turns and zooms: no tool, menu or key of the main view works here."""

    def __init__(self, name: str, parent=None):
        super().__init__(Document(name), parent)
        self.capture_model_only = True
        self.setMinimumSize(260, 200)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip("Drag to turn, scroll to zoom, double-click to see all of it.")
        self.azimuth, self.elevation = -60.0, 42.0
        self._from = QPointF()
        self._meshes = {}                                   # what is drawn of a solid, by its triangles

    def clear(self):
        doc = self.doc
        doc.timeline.features.clear()
        doc.timeline.marker_index = 0
        doc.bodies.clear()
        doc.body_colors.clear()

    def add(self, name, solid, color):
        doc = self.doc
        made = doc.add_preview_solid(name, solid).created_body_id
        # not `set_body_color`: that is an undo step, which looks for faces and edges to pick, and nothing is picked here
        self._reuse_mesh(doc.bodies[made])
        doc.body_colors[made] = doc.bodies[made].color = [*map(float, color[:3]), 1.0]

    def _reuse_mesh(self, body):
        """Most of it is the same as before a change: its edges and shading are not worked out again."""
        mesh = body.manifold.to_mesh64()
        key = hashlib.sha1(mesh.vert_properties.tobytes() + mesh.tri_verts.tobytes()).digest()
        drawn = self._meshes.pop(key, None)
        body.render_mesh = self._meshes[key] = body.render_mesh if drawn is None else drawn
        while len(self._meshes) > MESHES:                   # the one that was used longest ago
            del self._meshes[next(iter(self._meshes))]

    def fit(self):
        self.zoom_fit()
        self.update()

    def mousePressEvent(self, event):
        self._from = event.position()

    def mouseMoveEvent(self, event):
        if event.buttons():
            by, self._from = event.position() - self._from, event.position()
            self.azimuth -= by.x() * 0.4
            self.elevation = max(3.0, min(89.0, self.elevation + by.y() * 0.4))
            self.update()

    def mouseReleaseEvent(self, _event):
        pass

    def mouseDoubleClickEvent(self, _event):
        self.fit()

    def contextMenuEvent(self, _event):
        pass

    def keyPressEvent(self, event):
        event.ignore()

    def keyReleaseEvent(self, event):
        event.ignore()
