"""Base modal dialog and docking runner for Omacad feature dialogs."""

from PySide6.QtCore import Qt, QEventLoop
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QDoubleSpinBox, QSpinBox, QSizePolicy
)
from omacad.ui.theme import style
from omacad.ui.theme_styles import _STUDIO_CSS

# The main window's right-hand panel; every tool dialog is docked there so none covers the model.
SIDE_HOST = None


def run_docked(dlg) -> int:
    """Like dlg.exec(), but the dialog sits cleanly in the right-hand side panel."""
    if SIDE_HOST is None:
        return QDialog.exec(dlg)
    SIDE_HOST.dock(dlg)
    loop = QEventLoop()
    dlg.finished.connect(loop.quit)
    loop.exec()
    return dlg.result()


# Studio tool panels (Chamfer in the design proposal): a heading, labels in muted text above their fields,
# grouped buttons at the bottom; the same rules for every tool built on this class.
_STUDIO_PANEL = _STUDIO_CSS + """
    QDialog { background-color: @surface; border: none; border-radius: 8px; }
    QLabel { color: @muted; font-size: 12px; }
    QLabel#StudioHeading { color: @text; font-size: 18px; font-weight: 500; }
    QCheckBox, QRadioButton { color: @text; }
    QFrame[frameShape="4"] { color: @border; }
"""


def studio_layout(dlg) -> None:
    """With a Studio theme: the panel gets its title as a heading and every form puts its labels above the fields.
    Only the layout changes; the fields, their order and their bindings stay as each tool built them."""
    from PySide6.QtWidgets import QFormLayout, QLabel
    from omacad.ui import theme
    if not theme.palette().studio:
        return
    for form in dlg.findChildren(QFormLayout):
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setVerticalSpacing(6)
    layout = dlg.layout()
    title = dlg.windowTitle().strip()
    if layout is not None and title and not dlg.findChild(QLabel, "StudioHeading"):
        heading = QLabel(title)
        heading.setObjectName("StudioHeading")
        layout.insertWidget(0, heading)


PAIR_FIELD_WIDTH = 160      # px a field may need to share a row with another in the docked panel
PANEL_CONTENT_WIDTH = 358 - 2 * 14 - 16   # docked panel width minus margins and a scroll bar
GROUP_BOX_INSET = 44                       # px a group box's frame and margins take from the width
PAIR_COLUMN_WIDTH = (358 - 2 * 14 - 8) // 2  # half the docked panel: what each field of a pair gets
PANEL_LABEL_PX = 13        # the docked panels' label size (Studio uses 12)
PAIR_LABEL_WIDTH = 158      # px a label may need above a half-width field: wider text would be cut, so it keeps its row


def _label_width(lab) -> int:
    if lab is None or not hasattr(lab, "text"):
        return 0
    from PySide6.QtGui import QFont, QFontMetrics
    lab.ensurePolished()
    text = lab.text().strip()
    font = QFont(lab.font())
    font.setPixelSize(PANEL_LABEL_PX)       # a label not yet in its panel lacks the panel's style: measure at both sizes
    return max(lab.fontMetrics().horizontalAdvance(text), QFontMetrics(font).horizontalAdvance(text)) + 4


def _label_too_wide(lab) -> bool:
    return _label_width(lab) > PAIR_LABEL_WIDTH


def _rows_fit_beside_labels(form) -> bool:
    """Every field gets at least its minimum width to the right of the widest label (else labels go above)."""
    from PySide6.QtWidgets import QFormLayout
    rows = []
    for row in range(form.rowCount()):
        li, fi = form.itemAt(row, QFormLayout.ItemRole.LabelRole), form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if li is not None and fi is not None and li.widget() is not None:
            rows.append((li.widget(), fi))
    if not rows:
        return True
    from PySide6.QtWidgets import QGroupBox
    room, w = PANEL_CONTENT_WIDTH, form.parentWidget()
    while w is not None and not isinstance(w, BaseFeatureDialog):
        if isinstance(w, QGroupBox):
            room -= GROUP_BOX_INSET          # a frame inside the panel leaves less width
        w = w.parentWidget()
    widest = max(_label_width(lab) for lab, _f in rows)
    gap = max(form.horizontalSpacing(), 6)
    return all(widest + gap + f.minimumSize().width() <= room for _l, f in rows)


def _pair_too_narrow(box) -> bool:
    """A label or a field of the pair needs more than half the panel (measured now, in the panel's style)."""
    for lab, f in box._items:
        if _label_too_wide(lab):
            return True
        f.ensurePolished()
        if f.minimumSizeHint().width() > PAIR_COLUMN_WIDTH:
            return True
    return False


def _unpair_cut_labels(form) -> None:
    """A pair made before the panel's style applied (other fonts, e.g. on Windows) may turn out to cut a label or a
    choice: its fields get their own rows back."""
    from PySide6.QtWidgets import QFormLayout
    for row in reversed(range(form.rowCount())):
        item = form.itemAt(row, QFormLayout.ItemRole.SpanningRole) or form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        box = item.widget() if item is not None else None
        if not getattr(box, "omacad_pair", False) or not _pair_too_narrow(box):
            continue
        items = box._items
        form.takeRow(row)
        for lab, f in items:
            f.removeEventFilter(box)
            getattr(form, "_paired_labels", {}).pop(f, None)
        box.setParent(None)
        box.deleteLater()
        for k, (lab, f) in enumerate(items):
            form.insertRow(row + k, lab, f)
            lab.setVisible(not f.isHidden())


def auto_pair_rows(dlg) -> None:
    """The panel rule: neighbouring short value fields (numbers, short choices/texts) share a row two by two, label above
    each, so a tool takes less room. Never at the cost of text: a field or label too wide for half the panel, a check
    box or anything else keeps its own row. A dialog opts out with `auto_pair = False`; rows already paired stay."""
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QFormLayout, QLineEdit
    if not getattr(dlg, "auto_pair", True) or getattr(dlg, "_auto_paired", False):
        return
    dlg._auto_paired = True
    if hasattr(dlg, "_layout_presets"):
        dlg._layout_presets()

    def label_fits(lab) -> bool:
        return lab is not None and hasattr(lab, "text") and not _label_too_wide(lab)

    def compact(form, row):
        item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        w = item.widget() if item is not None else None
        if w is None or not isinstance(w, (QAbstractSpinBox, QComboBox, QLineEdit)):
            return None
        w.ensurePolished()
        if w.sizeHint().width() > PAIR_FIELD_WIDTH or not label_fits(form.labelForField(w)):
            return None
        return w, isinstance(w, QAbstractSpinBox)    # numbers get a slider: they pair only with numbers (rows align)

    for form in dlg.findChildren(QFormLayout):
        _unpair_cut_labels(form)
        if form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.DontWrapRows:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)    # a field too wide beside its label goes below it
        pairs, waiting = [], None
        for row in range(form.rowCount()):
            item = compact(form, row)
            if item is None:
                waiting = None
            elif waiting is None or waiting[1] != item[1]:
                waiting = item
            else:
                pairs.append((waiting[0], item[0]))
                waiting = None
        if pairs:
            BaseFeatureDialog.pair_form_rows(form, pairs)
        if form.rowWrapPolicy() != QFormLayout.RowWrapPolicy.WrapAllRows and not _rows_fit_beside_labels(form):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)       # labels above: nothing squeezed

def show_fields(form, fields, shown: bool) -> None:
    """Show or hide fields of a form with their labels. Not setRowVisible: docking moves a field into a slider or
    pair box, which follows the field. The form then no longer knows the label, so each field remembers its own: call
    this once before the dialog is docked."""
    for field in fields:
        label = getattr(field, "_form_label", None) or form.labelForField(field)
        if label is not None:
            field._form_label = label
            label.setVisible(shown)
        field.setVisible(shown)


def show_layout_row(form, row, shown: bool) -> None:
    """Show or hide a form row that is a layout of several fields, with its label and the space it takes."""
    form.setRowVisible(row, shown)
    for i in range(row.count()):
        widget = row.itemAt(i).widget()
        if widget is not None:
            getattr(widget, "field", widget).setVisible(shown)      # a slider box follows its field


class BaseFeatureDialog(QDialog):
    """Base modal dialog with Fusion 360 styling, docked in the right side panel."""

    @staticmethod
    def pair_form_rows(form, pairs) -> None:
        """Put two fields of a QFormLayout side by side, label above each field, to save vertical space (Björn #168).
        `pairs` is a list of (field_a, field_b); the pair takes the place of field_a's row and field_b's row goes."""
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFormLayout

        class _PairBox(QWidget):
            omacad_pair = True
            def __init__(self, items):
                super().__init__()
                self._items = items
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
                self.setMinimumWidth(1)     # share the panel's width: a larger minimum squeezes other rows' labels away
                hbox = QHBoxLayout(self)
                hbox.setContentsMargins(0, 0, 0, 0)
                hbox.setSpacing(8)
                for lab, f in items:
                    col = QVBoxLayout()
                    col.setContentsMargins(0, 0, 0, 0)
                    col.setSpacing(2)
                    if isinstance(lab, QLabel):
                        lab.setText(lab.text().strip())
                        lab.setBuddy(f)
                    col.addWidget(lab)
                    col.addWidget(f)
                    hbox.addLayout(col, 1)
                    f.installEventFilter(self)
                self._sync()

            def _sync(self):
                any_vis = False
                for lab, f in self._items:
                    vis = not f.isHidden()
                    lab.setVisible(vis)
                    parent = f.parentWidget()
                    if parent is not None and parent is not self and getattr(parent, "field", None) is f:
                        parent.setVisible(vis)
                    if vis:
                        any_vis = True
                self.setVisible(any_vis)
                # QFormLayout's height-for-width (used once a word-wrapped label makes the dialog height-for-width)
                # undercounts a spanning row under WrapAllRows (Studio), so the pair got only a field's height and
                # its fields were cut in half (#209). A minimum height it does respect.
                self.setMinimumHeight(self.layout().sizeHint().height() if any_vis else 0)

            def eventFilter(self, obj, event):
                if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
                    self._sync()
                return super().eventFilter(obj, event)

        paired_labels = getattr(form, "_paired_labels", None)
        if paired_labels is None:
            paired_labels = {}
            orig_label_for_field = form.labelForField
            form._paired_labels = paired_labels
            form.labelForField = lambda w, _orig=orig_label_for_field, _map=paired_labels: _map.get(w) or _orig(w)

        for fa, fb in pairs:
            # half a panel is too narrow for a long choice or check box: it keeps its own row, and its text its room
            if max(fa.sizeHint().width(), fb.sizeHint().width()) > PAIR_FIELD_WIDTH:
                continue
            if any(_label_too_wide(form.labelForField(f)) for f in (fa, fb)):    # its text would be cut above half a row
                continue
            labs = []
            for f in (fa, fb):
                lab = form.labelForField(f)
                if lab is None:
                    lab = QLabel("")
                labs.append(lab)
                paired_labels[f] = lab
            row_a = next(i for i in range(form.rowCount()) if form.itemAt(i, QFormLayout.FieldRole) is not None
                         and form.itemAt(i, QFormLayout.FieldRole).widget() is fa)
            for f in (fb, fa):
                form.takeRow(f)
            box = _PairBox(list(zip(labs, (fa, fb))))
            form.insertRow(row_a, box)

    def __init__(self, title: str, parent=None, embedded: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._embedded = embedded
        self.setFixedWidth(358)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        style(self, """
            QDialog {
                background-color: #25282C;
                border: 1px solid #3E444D;
                border-radius: 6px;
            }
            QPushButton {
                background-color: #33373E;
                color: #E0E3E7;
                border: 1px solid #4D535E;
                border-bottom: 2px solid #25282D;
                border-radius: 5px;
                padding: 7px 18px;
                font-weight: 600;
                font-size: 13px;
                min-height: 18px;
            }
            QPushButton:hover {
                background-color: #3E434C;
                border-color: #5C6370;
                color: #FFFFFF;
            }
            QPushButton:pressed {
                background-color: #E26D28;
                border: 1px solid #E26D28;
                border-top: 2px solid #B85317;
                color: #FFFFFF;
                padding-top: 8px;
            }
            QPushButton:checked {
                background-color: #3A2D27;
                border: 1px solid #E26D28;
                color: #FFFFFF;
            }
            QPushButton#PrimaryButton, QPushButton:default {
                background-color: #E26D28;
                border: 1px solid #FF7E36;
                border-bottom: 2px solid #B85317;
                color: #FFFFFF;
                font-weight: bold;
                padding: 7px 22px;
            }
            QPushButton#PrimaryButton:hover, QPushButton:default:hover {
                background-color: #FF7E36;
                border-color: #FFA566;
                color: #FFFFFF;
            }
            QPushButton#PrimaryButton:pressed, QPushButton:default:pressed {
                background-color: #C45B1C;
                border: 1px solid #B85317;
                border-top: 2px solid #8C3A0A;
                color: #FFFFFF;
                padding-top: 8px;
            }
        """, studio=_STUDIO_PANEL)

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(14, 14, 14, 14)
        self.main_layout.setSpacing(12)

    def exec(self):
        return run_docked(self)

    def showEvent(self, event):
        if not getattr(self, "_studio_done", False):
            self._studio_done = True
            studio_layout(self)
        super().showEvent(event)

    def place(self, parent_size=None, left: bool = False):
        """Docks the dialog in the right-hand side panel."""
        if SIDE_HOST is not None:
            SIDE_HOST.dock(self)

    def primary_field(self):
        """The number field that typing in the 3D view goes to: the distance/size field, else the first
        visible, editable number field."""
        named = [getattr(self, n, None) for n in ("spn_dist", "spn_size")]
        for field in [f for f in named if f is not None] + self.findChildren(QDoubleSpinBox) + self.findChildren(QSpinBox):
            if field.isVisibleTo(self) and field.isEnabled() and not field.isReadOnly():
                return field
        return None

    def number_fields(self) -> list:
        """The visible, editable number fields in the order Tab visits them."""
        out = []
        w = self.nextInFocusChain()
        while w is not None and w is not self:
            if (isinstance(w, (QDoubleSpinBox, QSpinBox)) and w.isVisibleTo(self) and w.isEnabled()
                    and not w.isReadOnly() and w not in out):
                out.append(w)
            w = w.nextInFocusChain()
        return out

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab / Shift+Tab move between the number fields only (as in Fusion), wrapping round, with the value
        selected so typing replaces it (Björn #47). Panels without number fields keep Qt's own order."""
        fields = self.number_fields()
        if not fields:
            return super().focusNextPrevChild(forward)
        cur = self.focusWidget()
        idx = next((i for i, f in enumerate(fields) if f is cur or f.isAncestorOf(cur)), None) if cur else None
        nxt = fields[0] if idx is None else fields[(idx + (1 if forward else -1)) % len(fields)]
        nxt.setFocus(Qt.FocusReason.TabFocusReason)
        nxt.lineEdit().selectAll()
        return True

    def focus_primary(self) -> bool:
        """Put the cursor in the primary field with its text selected, so the first digit replaces it."""
        field = self.primary_field()
        if field is None:
            return False
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        field.lineEdit().setFocus(Qt.FocusReason.OtherFocusReason)
        field.lineEdit().selectAll()
        return True

    def add_buttons(self):
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton("OK")
        self.btn_ok.setObjectName("PrimaryButton")
        self.btn_ok.setDefault(True)  # Enter confirms, as in Fusion
        self.btn_ok.clicked.connect(self.accept)
        btn_layout.addWidget(self.btn_ok)

        self.main_layout.addLayout(btn_layout)
