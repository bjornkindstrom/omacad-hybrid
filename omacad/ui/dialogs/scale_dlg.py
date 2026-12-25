"""Dialog for Scale: a factor, or the size the body should get, for the whole body or per direction."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout

from omacad.model.features.transform import ScaleFeature
from omacad.ui.dialogs.base import BaseFeatureDialog, show_fields
from omacad.ui.expr_spin import ExprDoubleSpinBox

KEYS = ("fx", "fy", "fz")


class ScaleBodyDialog(BaseFeatureDialog):
    """The factor and the size say the same thing: changing one updates the other. `shapes` = {body id: solid as it is
    before the step}. The step stores factors; one that comes from a typed size is kept exact, not as shown."""

    changed = Signal()

    def __init__(self, doc, parent=None, body_id: str = "", shapes=None):
        super().__init__("Scale Body", parent)
        self.shapes = shapes if shapes is not None else {bid: b.manifold for bid, b in doc.bodies.items()}
        self._exact = [1.0, 1.0, 1.0]
        form = QFormLayout()
        self.cmb_target = QComboBox()
        for bid in self.shapes:
            self.cmb_target.addItem(doc.bodies[bid].name if bid in doc.bodies else bid, bid)
        self.cmb_target.setCurrentIndex(max(0, self.cmb_target.findData(body_id)))
        form.addRow("Body:", self.cmb_target)
        self.cmb_pivot = QComboBox()
        for label, key in (("Middle of underside", "bottom"), ("Body centre", "center"), ("Origin (0, 0, 0)", "origin")):
            self.cmb_pivot.addItem(label, key)
        self.cmb_pivot.setToolTip("The point that stays where it is. The middle of the underside keeps the body on the "
                                  "build plate.")
        form.addRow("Scale from:", self.cmb_pivot)
        self.chk_uniform = QCheckBox("Same in all directions")
        self.chk_uniform.setChecked(True)
        form.addRow(self.chk_uniform)

        self.factors, self.sizes = [], []
        for axis in "XYZ":
            spin = ExprDoubleSpinBox()
            spin.setRange(ScaleFeature.SMALLEST, ScaleFeature.LARGEST)
            spin.setDecimals(4)
            spin.setSingleStep(0.1)
            spin.setValue(1.0)
            spin.setToolTip("2 is twice as large, 0.5 half. Formulas and parameter names work.")
            self.factors.append(spin)
            form.addRow(f"Scale {axis}:", spin)
        for axis in "XYZ":
            spin = QDoubleSpinBox()
            spin.setRange(0.001, 100000.0)
            spin.setDecimals(3)
            spin.setSuffix(" mm")
            spin.setToolTip("The size the body gets. Type a size here to have the scale worked out.")
            self.sizes.append(spin)
            form.addRow(f"Size {axis}:", spin)
        self._label_x = form.labelForField(self.factors[0])
        show_fields(form, self.factors[1:], False)
        self.main_layout.addLayout(form)
        self._form = form
        self.add_buttons()

        for i in range(3):
            self.factors[i].valueChanged.connect(lambda _v, i=i: self._factor_typed(i))
            self.sizes[i].valueChanged.connect(lambda v, i=i: self._size_typed(i, v))
        self.chk_uniform.toggled.connect(self._uniform_toggled)
        self.cmb_target.currentIndexChanged.connect(self._refresh)
        self.cmb_pivot.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self._label_x.setText("Scale:")
        self._refresh()

    def body_id(self) -> str:
        return self.cmb_target.currentData() or ""

    def select_body(self, body_id: str) -> None:
        i = self.cmb_target.findData(body_id)
        if i >= 0:
            self.cmb_target.setCurrentIndex(i)

    def _original(self):
        bb = self.shapes[self.body_id()].bounding_box()
        return [bb[i + 3] - bb[i] for i in range(3)]

    def _factor_typed(self, i: int) -> None:
        self._exact[i] = self.factors[i].value()
        self._refresh()

    def _size_typed(self, i: int, size: float) -> None:
        j = 0 if self.chk_uniform.isChecked() else i
        self._exact[j] = min(max(size / self._original()[i], ScaleFeature.SMALLEST), ScaleFeature.LARGEST)
        with QSignalBlocker(self.factors[j]):
            self.factors[j].set_expression(repr(self._exact[j]))
        self._refresh(typed=i)

    def _uniform_toggled(self, on: bool) -> None:
        if not on:                                   # start from what is shown now
            for i in (1, 2):
                self._exact[i] = self._exact[0]
                with QSignalBlocker(self.factors[i]):
                    self.factors[i].set_expression(repr(self._exact[0]))
        show_fields(self._form, self.factors[1:], not on)
        self._label_x.setText("Scale:" if on else "Scale X:")
        self._refresh()

    def _refresh(self, *_, typed=None) -> None:
        """Shows the sizes the factors give (but leaves the field being typed in alone)."""
        if not self.body_id():
            return
        f = self.scale()
        for i, size in enumerate(self._original()):
            if i != typed:
                with QSignalBlocker(self.sizes[i]):
                    self.sizes[i].setValue(size * f[i])
                box = self.sizes[i].parentWidget()
                if hasattr(box, "sync"):
                    box.sync()                       # its slider heard nothing
        for spin in self.factors:
            box = spin.parentWidget()
            if hasattr(box, "sync"):
                box.sync()
        self.changed.emit()

    def scale(self) -> list:
        return [self._exact[0]] * 3 if self.chk_uniform.isChecked() else list(self._exact)

    def set_params(self, feat) -> None:
        self.chk_uniform.setChecked(feat.uniform)
        self.cmb_pivot.setCurrentIndex(max(0, self.cmb_pivot.findData(feat.pivot)))
        for i, key in enumerate(KEYS):
            self.factors[i].set_expression(feat.exprs.get(key) or repr(getattr(feat, key)))
            self._exact[i] = getattr(feat, key)
        self._refresh()

    def scaled(self):
        """The chosen body as the step will make it."""
        params = self.params()
        params.pop("exprs")
        return ScaleFeature("preview", "Scale", self.body_id(), **params).scaled(self.shapes[self.body_id()])

    def params(self) -> dict:
        """The arguments of Document.scale_body, without the body."""
        f = self.scale()
        used = 1 if self.chk_uniform.isChecked() else 3
        exprs = {k: s.expression() for k, s in list(zip(KEYS, self.factors))[:used] if s.expression()}
        return dict(zip(KEYS, f), uniform=self.chk_uniform.isChecked(), pivot=self.cmb_pivot.currentData(), exprs=exprs)
