"""
Omacad - Right-Hand Inspector & Tool Host Panel
Provides a persistent right-hand dock for tool dialogs (Extrude, Fillet, Shell, etc.)
and displays live properties for bodies, sketches, measurements, and document statistics,
eliminating intrusive floating windows that block the 3D model.
"""

from PySide6.QtCore import Qt, Signal, QEvent, QTimer
from PySide6.QtWidgets import (
    QComboBox, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QFrame, QFormLayout, QLayout, QSizePolicy,
)
from omacad.model.document import Document
from omacad.ui import theme
from omacad.ui.theme import style
from omacad.model import build_plate, print_estimate
from omacad.model.hover_info import describe_edges, describe_faces
from omacad.ui.viewport.build_plate_mixin import printer_bed

PLACES = {"straight": "fits", "quarter": "fits turned 90°", "slanted": "fits slantwise", None: "too large"}


class InspectorPanel(QWidget):
    """Right-hand side panel hosting active tool dialogs and live model/sketch properties."""

    tool_changed = Signal()                      # a tool panel was docked or undocked
    variant_chosen = Signal(str)                 # the design overview's list of variants
    width_fitted = Signal(int)                   # the panel's new width (the ViewCube keeps clear of it)

    MIN_WIDTH, MAX_WIDTH, EDGE_GAP = 200, 380, 10

    def __init__(self, doc: Document, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.max_height = 10_000          # set by the main window: the room the panel may use

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header Bar (subtle floating card-style header)
        self.header = QWidget()
        style(self.header, "background-color: rgba(32, 34, 37, 0.85); border: 1px solid #33373D; border-radius: 6px; margin: 4px; padding: 4px 8px;",
              "QWidget { background: transparent; border: none; margin: 4px 4px 0 4px; padding: 6px 8px 0 8px; }")
        h_layout = QHBoxLayout(self.header)
        h_layout.setContentsMargins(8, 4, 8, 4)
        self.lbl_title = QLabel("INSPECTOR")
        style(self.lbl_title, "font-weight: bold; font-size: 11px; color: #8E95A0; letter-spacing: 0.5px; background: transparent;",
              "QLabel { color: @muted; font-size: 11px; font-weight: 600; letter-spacing: 1px; margin: 0; padding: 0; }")
        h_layout.addWidget(self.lbl_title)
        h_layout.addStretch()
        main_layout.addWidget(self.header)

        # Scroll Area for Content (transparent so only actual cards/dialogs show backgrounds)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        style(self.scroll, "QScrollArea { background: transparent; border: none; }")

        self.content_widget = QWidget()
        self.content_widget.setObjectName("InspectorContent")
        self.content_widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        style(self.content_widget, "QWidget#InspectorContent { background: transparent; }")
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.content_layout.setContentsMargins(6, 6, 6, 6)
        self.content_layout.setSpacing(8)

        self.setObjectName("InspectorPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        style(self, "QWidget#InspectorPanel { background: transparent; }",
              "QWidget#InspectorPanel { background-color: @surface; border: 1px solid @border; border-radius: 8px; }")

        # 1. Tool Dock Container (when a tool/dialog is active)
        self.tool_container = QWidget()
        self.tool_layout = QVBoxLayout(self.tool_container)
        self.tool_layout.setContentsMargins(0, 0, 0, 0)
        self.tool_layout.setSpacing(6)
        self.tool_container.hide()
        self.content_layout.addWidget(self.tool_container)

        # Sketch palette slot (filled by set_palette; shown only while a sketch is open)
        self.palette_layout = QVBoxLayout()
        self.palette_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.addLayout(self.palette_layout)

        # What the mouse rests on (a sketch line, a solid edge): its measures, shown above the context info
        self.hover_layout = QVBoxLayout()
        self.hover_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.addLayout(self.hover_layout)

        # 2. Properties & Info Container (when no tool is active or context info)
        self.info_container = QWidget()
        self.info_layout = QVBoxLayout(self.info_container)
        self.info_layout.setContentsMargins(0, 0, 0, 0)
        self.info_layout.setSpacing(8)
        self.content_layout.addWidget(self.info_container)

        self.content_layout.addStretch()
        self.scroll.setWidget(self.content_widget)
        self.content_widget.installEventFilter(self)       # a change in what is shown re-fits the panel to it
        main_layout.addWidget(self.scroll)

        self.current_tool_dlg = None
        self._relations_state = {}
        self._diagnostics_state = {}
        self.refresh_info()

    def eventFilter(self, obj, event):
        if obj is self.content_widget and event.type() == QEvent.Type.LayoutRequest:
            QTimer.singleShot(0, self, self.fit_to_content)
        return super().eventFilter(obj, event)

    def set_max_height(self, h: int):
        self.max_height = int(h)
        self.fit_to_content()

    def fit_to_content(self):
        """As tall and as wide as what is shown needs (so nothing has to be scrolled), but never taller than
        the room; the panel stays anchored to the right edge of the view it floats on."""
        content = self.content_widget.sizeHint()
        want_h = self.header.sizeHint().height() + 8 + content.height()
        h = max(100, min(want_h, self.max_height))
        w = max(content.width(), self.header.sizeHint().width())
        if want_h > h:                                   # it scrolls: leave room for the scroll bar
            w += self.scroll.verticalScrollBar().sizeHint().width()
        w = max(self.MIN_WIDTH, min(w, self.MAX_WIDTH))
        x = self.parentWidget().width() - w - self.EDGE_GAP if self.parentWidget() else self.x()
        x = max(self.EDGE_GAP, x)
        if (x, w, h) != (self.x(), self.width(), self.height()):
            self.setGeometry(x, self.y(), w, h)
        self.width_fitted.emit(w)

    def set_palette(self, palette):
        """Host the sketch palette at the top of the panel (it hides itself outside sketch mode)."""
        palette.embed()
        self.palette_layout.addWidget(palette)

    def dock_tool(self, dlg):
        """Docks a tool dialog into the side panel."""
        if self.current_tool_dlg is dlg:
            return

        previous = self.current_tool_dlg
        nested = getattr(dlg, "_nested", False)     # a short value prompt asked from inside the open tool
        if previous is not None:
            self.undock_tool(previous)
            if not nested:
                # a new tool ends the open one properly, as Cancel would: its preview, hidden bodies,
                # pick mode and "busy" flag are cleared by its own finish handler
                previous.reject()

        from omacad.ui.dialogs.base import auto_pair_rows
        from omacad.ui.numeric_slider import add_numeric_sliders
        auto_pair_rows(dlg)                         # two short values per row when nothing gets cut (the panel rule)
        add_numeric_sliders(dlg)

        self.current_tool_dlg = dlg
        dlg._embedded = False
        dlg._is_docked = True
        dlg.setParent(self.tool_container)
        dlg.setWindowFlags(Qt.WindowType.Widget)
        dlg.setMinimumWidth(0)
        dlg.setFixedWidth(358)
        dlg.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        dlg.unsetCursor()

        self.tool_layout.addWidget(dlg)
        self.tool_container.show()
        self.lbl_title.setText(dlg.windowTitle().upper() if theme.palette().studio else f"🛠️ {dlg.windowTitle().upper()}")
        dlg.show()
        from omacad.ui import ui_motion
        ui_motion.glide_in(dlg, self.tool_layout)       # fades in from a little below (off in Settings)

        # Hide background info when tool is active for clean focused UI
        self.info_container.hide()
        self.tool_changed.emit()

        def on_finished(*_):
            dlg._tool_done = True
            self.undock_tool(dlg)
            if nested and previous is not None and self.current_tool_dlg is None \
                    and not getattr(previous, "_tool_done", False):
                self.dock_tool(previous)            # back to the tool the prompt was asked from

        if not getattr(dlg, "_tool_finish_hooked", False):
            dlg._tool_finish_hooked = True
            dlg.finished.connect(on_finished)

    def undock_tool(self, dlg=None):
        if dlg is None:
            dlg = self.current_tool_dlg
        if dlg is not None and self.current_tool_dlg is dlg:
            self.tool_layout.removeWidget(dlg)
            dlg.hide()
            self.current_tool_dlg = None
            self.tool_container.hide()
            self.lbl_title.setText("INSPECTOR")
            self.info_container.show()
            self.refresh_info()
            self.tool_changed.emit()

    def _make_card(self, title: str, layout) -> QFrame:
        card = QFrame()
        card.setObjectName("InspectorCard")          # Studio Glass makes the cards see-through (_GLASS_CSS)
        style(card, "QFrame { background-color: rgba(30, 33, 38, 0.88); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; }",
              "QFrame { background-color: @surface; border: none; border-radius: 0; }")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 10)
        card_layout.setSpacing(6)

        icon_name, title = theme.studio_symbol(title)   # Studio icons: the heading's emoji becomes a line icon
        lbl_header = QLabel(title if theme.palette().studio else title.upper())   # Studio: calm sentence-case headings
        style(lbl_header, "font-size: 11px; font-weight: bold; color: #E26D28; letter-spacing: 0.5px; border: none; background: transparent;",
              "QLabel { color: @text; font-size: 16px; font-weight: 500; letter-spacing: 0; }")
        if icon_name:
            row = QHBoxLayout()
            row.setSpacing(8)
            pic = QLabel()
            pic.setPixmap(theme.tool_icon(icon_name, 20).pixmap(20, 20))
            style(pic, "border: none; background: transparent;")
            row.addWidget(pic)
            row.addWidget(lbl_header, 1)
            card_layout.addLayout(row)
        else:
            card_layout.addWidget(lbl_header)

        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        style(div, "background-color: #2D323B; height: 1px; border: none;", "QFrame { background-color: @border; }")
        card_layout.addWidget(div)

        card_layout.addLayout(layout)
        return card

    def show_hover(self, info) -> None:
        """Measures of the hovered element as (title, [(label, text)]); None clears the card."""
        while self.hover_layout.count():
            item = self.hover_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if info:
            title, rows = info
            form = QFormLayout()
            form.setContentsMargins(0, 4, 0, 0)
            form.setSpacing(6)
            for label, text in rows:
                value = QLabel(text)
                style(value, "color: #FFC83B; font-weight: bold; border: none; background: transparent;",
                      "QLabel { color: @accent; font-weight: bold; }")
                form.addRow(f"{label}:", value)
            self.hover_layout.addWidget(self._make_card(f"👆 {title}", form))

    @staticmethod
    def _rows(rows) -> QFormLayout:
        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(6)
        for label, text in rows:
            form.addRow(f"{label}:", QLabel(text))
        return form

    @staticmethod
    def _solid_rows(bodies) -> list:
        """[("Volume", text), ("Size", text)] of some bodies together; [] when none of them is a solid."""
        solids = [b.manifold for b in bodies if not b.manifold.is_empty()]
        if not solids:
            return []
        boxes = [s.bounding_box() for s in solids]
        size = [max(b[i + 3] for b in boxes) - min(b[i] for b in boxes) for i in range(3)]
        return [("Volume", f"{sum(s.volume() for s in solids):,.1f} mm³".replace(",", " ")),
                ("Size", " × ".join(f"{v:.1f}" for v in size) + " mm")]

    @staticmethod
    def _add_print_row(form, solids) -> None:
        solids = [s for s in solids if not s.is_empty()]
        if solids:
            label = QLabel(print_estimate.describe(solids))
            label.setToolTip(f"A rough estimate: {print_estimate.ASSUMED}. The slicer knows exactly.")
            form.addRow("Print:", label)

    def _variant_list(self) -> QComboBox:
        box, now = QComboBox(), self.doc.active_variant()
        if now is None:
            box.addItem("Changed")              # the parameters have values of their own
        box.addItems([v.name for v in self.doc.variants])
        box.setCurrentText(now or "Changed")
        box.setToolTip("Switch the model to another variant (Modify > Variants)")
        # later: switching rebuilds this card, and the list must not be deleted while it is telling
        box.textActivated.connect(lambda name: name != now and QTimer.singleShot(0, self, lambda: self.variant_chosen.emit(name)))
        return box

    def refresh_selection(self) -> None:
        """An edge or face was selected or let go in the view. An open tool covers the card: nothing to update."""
        if self.current_tool_dlg is None and self.doc.active_sketch is None:
            self.refresh_info()

    def refresh_info(self, selected_entities=None, measure_info=None):
        """Updates the context info based on document, selection, or sketch state."""
        viewport = self.parent() if hasattr(self.parent(), "highlight_sketch_entities") else None
        if selected_entities is None and viewport is not None:
            selected_entities = getattr(viewport, "selected_entities", None)
        if viewport is not None:
            viewport.highlight_sketch_entities()
        # Clear existing info widgets
        while self.info_layout.count():
            item = self.info_layout.takeAt(0)
            if item.widget():
                item.widget().hide()            # gone now, not at the next turn of the event loop
                item.widget().deleteLater()

        # A. Measure active?
        if measure_info:
            form = QFormLayout()
            form.setContentsMargins(0, 4, 0, 0)
            form.setSpacing(6)
            for line in measure_info:
                lbl = QLabel(line)
                style(lbl, "color: #FFC83B; font-weight: bold; font-size: 13px; border: none; background: transparent;",
                      "QLabel { color: @accent; font-weight: bold; font-size: 13px; }")
                form.addRow(lbl)
            self.info_layout.addWidget(self._make_card("📏 Measurement", form))
            return

        # B. Sketch mode active?
        sk = self.doc.active_sketch
        if sk is not None:
            form = QFormLayout()
            form.setContentsMargins(0, 4, 0, 0)
            form.setSpacing(6)

            plane_name = sk.plane.name if hasattr(sk.plane, "name") else "Sketch Plane"
            form.addRow("Plane:", QLabel(plane_name))

            # (how defined the sketch is: the chip at the top of the view says it, once)
            form.addRow("Elements:", QLabel(f"{len(sk.entities)}"))
            form.addRow("Constraints:", QLabel(f"{len(sk.constraints)}"))
            form.addRow("Dimensions:", QLabel(f"{len(sk.dimensions)}"))
            form.addRow("Profiles:", QLabel(f"{len(sk.profiles)}"))

            if selected_entities:
                n_sel = len(selected_entities)
                lbl_sel = QLabel(f"{n_sel} element(s) selected")
                style(lbl_sel, "color: #42A5F5; font-weight: bold; border: none; background: transparent;",
                      "QLabel { color: @accent; font-weight: bold; }")
                form.addRow("Selection:", lbl_sel)

            self.info_layout.addWidget(self._make_card(f"✏️ Sketch: {sk.name}", form))
            from omacad.ui.sketch_inspector import SketchRelationsWidget, SketchDiagnosticsWidget
            rel_layout = QVBoxLayout()
            rel_layout.setContentsMargins(0, 2, 0, 0)
            rel_layout.addWidget(SketchRelationsWidget(
                self.doc, sk, viewport=viewport, selected_entities=selected_entities, state=self._relations_state
            ))
            self.info_layout.addWidget(self._make_card("🔗 Relations & Dimensions", rel_layout))
            diag_layout = QVBoxLayout()
            diag_layout.setContentsMargins(0, 2, 0, 0)
            diag_layout.addWidget(SketchDiagnosticsWidget(
                self.doc, sk, viewport=viewport, state=self._diagnostics_state
            ))
            self.info_layout.addWidget(self._make_card("🔍 Geometry Check", diag_layout))
            return

        # C. Edges, faces or bodies selected?
        picked = None
        if viewport is not None and getattr(viewport, "selected_edges", None):
            picked = describe_edges(viewport.selected_edges)
        elif viewport is not None and getattr(viewport, "selected_faces", None):
            picked = describe_faces(self.doc, viewport.selected_faces)
        if picked:
            self.info_layout.addWidget(self._make_card(f"👆 {picked[0]}", self._rows(picked[1])))
            return

        selected_bodies = [self.doc.bodies[bid] for bid in self.doc.selected_body_ids if bid in self.doc.bodies]
        if len(selected_bodies) > 1:
            form = self._rows(self._solid_rows(selected_bodies))
            self._add_print_row(form, [b.manifold for b in selected_bodies])
            self.info_layout.addWidget(self._make_card(f"🧊 {len(selected_bodies)} bodies", form))
            return
        if selected_bodies:
            body = selected_bodies[0]
            form = QFormLayout()
            form.setContentsMargins(0, 4, 0, 0)
            form.setSpacing(6)

            if body.manifold.is_empty() and body.render_mesh is not None and len(body.render_mesh.vertices):
                b_min, b_max = body.render_mesh.bounds_min, body.render_mesh.bounds_max
                dx, dy, dz = float(b_max[0] - b_min[0]), float(b_max[1] - b_min[1]), float(b_max[2] - b_min[2])
                form.addRow("Mesh:", QLabel("Surface mesh (open)"))
                form.addRow("Size:", QLabel(f"{dx:.1f} × {dy:.1f} × {dz:.1f} mm"))
                form.addRow("Triangles:", QLabel(f"{len(body.render_mesh.vertices) // 3:,}".replace(",", " ")))
            else:
                vol = body.manifold.volume()
                area = body.manifold.surface_area()
                bbox = body.manifold.bounding_box()
                dx = bbox[3] - bbox[0]
                dy = bbox[4] - bbox[1]
                dz = bbox[5] - bbox[2]

                lbl_vol = QLabel(f"{vol:,.1f} mm³".replace(",", " "))
                style(lbl_vol, "color: #E0E0E0; font-weight: bold; border: none; background: transparent;")
                form.addRow("Volume:", lbl_vol)

                lbl_area = QLabel(f"{area:,.1f} mm²".replace(",", " "))
                form.addRow("Area:", lbl_area)

                form.addRow("Size:", QLabel(f"{dx:.1f} × {dy:.1f} × {dz:.1f} mm"))
                self._add_print_row(form, [body.manifold])
                if viewport is not None and viewport.build_plate_shown():
                    form.addRow("Printer:", QLabel(PLACES[build_plate.placement((dx, dy, dz), printer_bed())]))
                colour = self.doc.body_colors.get(body.body_id)
                if colour:
                    code = "#" + "".join(f"{round(c * 255):02X}" for c in colour[:3])
                    form.addRow("Colour:", QLabel(f'<span style="color:{code}">■</span> {code}'))
                form.addRow("Flat faces:", QLabel(f"{len(body.faces)}"))
                form.addRow("Edges:", QLabel(f"{len(body.edges)}"))

            self.info_layout.addWidget(self._make_card(("💎 B-rep body: " if getattr(body, "brep", None) is not None else "🧊 Body: ") + body.name, form))
            return

        # D. Document Overview (Nothing specifically selected)
        form_doc = QFormLayout()
        form_doc.setContentsMargins(0, 4, 0, 0)
        form_doc.setSpacing(6)
        form_doc.addRow("Document:", QLabel(self.doc.name))
        if self.doc.variants:
            form_doc.addRow("Variant:", self._variant_list())
        shown = [b for b in self.doc.bodies.values() if b.visible]
        for label, text in self._solid_rows(shown)[1:]:
            form_doc.addRow(f"{label}:", QLabel(text))
        self._add_print_row(form_doc, [b.manifold for b in shown])
        for label, items in (("Bodies", self.doc.bodies), ("Sketches", self.doc.sketches), ("Steps", self.doc.timeline.features),
                             ("Offset planes", self.doc.construction_planes), ("Canvases", self.doc.canvases)):
            if len(items):                      # what the design does not have is no news
                form_doc.addRow(f"{label}:", QLabel(f"{len(items)}"))
        self.info_layout.addWidget(self._make_card("📋 Design overview", form_doc))

        # Quick tips
        v_tips = QVBoxLayout()
        v_tips.setContentsMargins(0, 4, 0, 0)
        v_tips.setSpacing(4)
        tips = [
            "S - Command search",
            ". - Repeat the last tool",
            "Q - Press Pull (profile, face, edge)",
            "E - Extrude profile",
            "F - Fit View / Center",
            "N - Look at the face",
            "O - Select other (behind)",
            "Ctrl+drag / B - Box select",
            "Ctrl+H - Undo history",
            "Shift+I - Isolate the selection",
            "I - Measure tool",
            "Ctrl+P - Parameters",
            "Right-click face - Sketch / Extrude",
            "Right-click plane - Split body / Sketch",
        ]
        for tip in tips:
            lbl = QLabel(tip)
            style(lbl, "color: #8E95A0; font-size: 11px; border: none; background: transparent;")
            v_tips.addWidget(lbl)
        self.info_layout.addWidget(self._make_card("⚡ Shortcuts", v_tips))

