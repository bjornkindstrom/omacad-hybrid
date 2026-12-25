"""Modify > Variants: a table with one row per variant and one column per parameter that differs between them."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from omacad import busy
from omacad.model import expr as exprlib
from omacad.model.variants import Variant, export_variants, next_name, variant_file
from omacad.ui.settings import get_settings

KINDS = (("3MF", "3mf"), ("STL", "stl"), ("STEP", "step"))
BAD = QColor(220, 90, 70)


class VariantsDialog(QDialog):
    def __init__(self, doc, parent=None, stem: str = "design"):
        super().__init__(parent)
        self.doc, self.stem = doc, stem
        self.setWindowTitle("Variants")
        self.resize(700, 420)
        lay = QVBoxLayout(self)
        hint = QLabel("One row per size, with the values of your parameters (Change Parameters, Ctrl+P). Switch between them "
                      "in the panel to the right. Export writes one file for each ticked row.")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.table = QTableWidget(0, 1)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        lay.addWidget(self.table, 1)
        self.lbl_problem = QLabel("")
        self.lbl_problem.setWordWrap(True)
        self.lbl_problem.setStyleSheet(f"color: {BAD.name()};")
        lay.addWidget(self.lbl_problem)

        self.btn_add = self._button("＋ Add variant", self.add_row)
        self.btn_remove = self._button("🗑 Remove", self.remove_selected)
        self.btn_columns = self._button("Parameters", None)
        self.btn_columns.setToolTip("Which parameters differ between the variants")
        self.menu_columns = QMenu(self.btn_columns)
        self.btn_columns.setMenu(self.menu_columns)
        self.cmb_show = QComboBox()
        self.cmb_show.setToolTip("The variant the model gets when you press OK")
        self.cmb_kind = QComboBox()
        for label, kind in KINDS:
            self.cmb_kind.addItem(label, kind)
        self.cmb_kind.setCurrentIndex(max(0, self.cmb_kind.findData(get_settings().get("variant_export", "3mf"))))
        self.btn_export = self._button("Export ticked…", self.export)
        self.btn_cancel = self._button("Cancel", self.reject)
        self.btn_ok = self._button("OK", self.apply_and_close)
        self.btn_ok.setDefault(True)
        for widgets in ((self.btn_add, self.btn_remove, self.btn_columns, None, QLabel("Show:"), self.cmb_show),
                        (self.cmb_kind, self.btn_export, None, self.btn_cancel, self.btn_ok)):
            row = QHBoxLayout()
            for w in widgets:
                row.addStretch() if w is None else row.addWidget(w)
            lay.addLayout(row)

        self.columns = [q.name for q in doc.parameters if not doc.variants and exprlib.is_plain_number(q.expr)
                        or doc.variants and q.name in doc.variants[0].values]
        self._kept = {}                      # values of columns that were unticked, should they come back
        self._fill([(v.name, True, dict(v.values)) for v in doc.variants])
        self._fill_columns_menu()
        self.cmb_show.setCurrentIndex(max(0, self.cmb_show.findData(doc.active_variant())))
        self.table.itemChanged.connect(self.check)

    def _button(self, text, slot) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        if slot is not None:
            button.clicked.connect(lambda _=False: slot())
        return button

    # ---- The table ------------------------------------------------------------------------------------------
    def rows(self) -> list:
        """[(name, ticked, {parameter: text})] as the table has them now."""
        out = []
        for r in range(self.table.rowCount()):
            first = self.table.item(r, 0)
            out.append((first.text(), first.checkState() == Qt.CheckState.Checked,
                        {name: self.table.item(r, c + 1).text() for c, name in enumerate(self.columns)}))
        return out

    def collect(self) -> list:
        return [Variant(name.strip(), {k: v.strip() for k, v in values.items()}) for name, _, values in self.rows()]

    def _fill(self, rows) -> None:
        now = {q.name: q.expr for q in self.doc.parameters}
        self.table.blockSignals(True)
        self.table.setColumnCount(1 + len(self.columns))
        self.table.setHorizontalHeaderLabels(["Variant", *self.columns])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch if len(self.columns) < 6 else
                                                           QHeaderView.ResizeMode.Interactive)
        self.table.setRowCount(len(rows))
        for r, (name, ticked, values) in enumerate(rows):
            first = QTableWidgetItem(name)
            first.setFlags(first.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            first.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, first)
            for c, column in enumerate(self.columns):
                self.table.setItem(r, c + 1, QTableWidgetItem(values.get(column, now.get(column, ""))))
        self.table.blockSignals(False)
        self.check()

    def add_row(self) -> None:
        """A new row, a copy of the last one (the first: the model as it is)."""
        rows = self.rows()
        rows.append((next_name([r[0] for r in rows]), True, dict(rows[-1][2]) if rows else {}))
        self._fill(rows)
        self.table.setCurrentCell(len(rows) - 1, min(1, len(self.columns)))

    def remove_selected(self) -> None:
        gone = {i.row() for i in self.table.selectedIndexes()}
        self._fill([row for r, row in enumerate(self.rows()) if r not in gone])

    def _fill_columns_menu(self) -> None:
        self.menu_columns.clear()
        for q in self.doc.parameters:
            act = self.menu_columns.addAction(q.name)
            act.setCheckable(True)
            act.setChecked(q.name in self.columns)
            act.toggled.connect(lambda on, name=q.name: self.set_column(name, on))

    def set_column(self, name: str, on: bool) -> None:
        rows = self.rows()
        if not on:
            self._kept[name] = {row[0]: row[2][name] for row in rows if name in row[2]}
        order = [q.name for q in self.doc.parameters]
        self.columns = [n for n in order if (n in self.columns or n == name) and (on or n != name)]
        if on:
            for row in rows:
                if row[0] in self._kept.get(name, {}):
                    row[2][name] = self._kept[name][row[0]]
        self._fill(rows)

    def check(self, *_) -> None:
        """Say what is wrong, mark the cells, and keep the list of variants to show in step."""
        variants = self.collect()
        problems = self.doc.variant_problems(variants)
        if not self.doc.parameters:
            problems = ["There are no parameters yet. Make some in Change Parameters (Ctrl+P) and use them in the sizes."]
        elif variants and not self.columns:
            problems = ["Choose at least one parameter that differs."]
        self.table.blockSignals(True)
        for r, v in enumerate(variants):
            _, errors = self.doc.evaluate_parameters(self.doc._with_values(v.values))
            for c, name in enumerate(self.columns):
                self.table.item(r, c + 1).setForeground(QBrush(BAD) if name in errors else QBrush())
        self.table.blockSignals(False)
        self.lbl_problem.setText("\n".join(problems[:3]))
        self.lbl_problem.setVisible(bool(problems))
        ticked = any(row[1] for row in self.rows())
        self.btn_add.setEnabled(bool(self.doc.parameters))
        self.btn_ok.setEnabled(not problems)
        self.btn_export.setEnabled(not problems and ticked)
        chosen = self.cmb_show.currentData()
        self.cmb_show.clear()
        self.cmb_show.addItem("As it is now", None)
        for v in variants:
            self.cmb_show.addItem(v.name, v.name)
        self.cmb_show.setCurrentIndex(max(0, self.cmb_show.findData(chosen)))

    # ---- Leaving --------------------------------------------------------------------------------------------
    def apply(self) -> bool:
        variants, show = self.collect(), self.cmb_show.currentData()
        if variants == self.doc.variants and show in (None, self.doc.active_variant()):
            return True
        problems = self.doc.set_variants(variants, show)
        if problems:
            QMessageBox.warning(self, "Variants", "\n".join(problems))
        return not problems

    def apply_and_close(self) -> None:
        if self.apply():
            self.accept()

    def export(self) -> None:
        """One file for each ticked variant in a folder of the user's choice; the table is kept as with OK."""
        names, kind = [row[0].strip() for row in self.rows() if row[1]], self.cmb_kind.currentData()
        folder = QFileDialog.getExistingDirectory(self, "Export variants to folder")
        if not folder:
            return
        there = [f for f in (variant_file(self.stem, n, kind) for n in names) if (Path(folder) / f).exists()]
        if there and QMessageBox.question(self, "Export variants", "Replace these files?\n" + "\n".join(there)) \
                != QMessageBox.StandardButton.Yes:
            return
        if not self.apply():
            return
        get_settings().set("variant_export", kind)
        written, problems = busy.run("Exporting variants…",
                                     lambda: export_variants(self.doc, names, folder, self.stem, kind))
        text = f"{len(written)} of {len(names)} files written to:\n{folder}"
        if problems:
            QMessageBox.warning(self, "Export variants", text + "\n\nNot exported:\n" + "\n".join(problems))
        else:
            QMessageBox.information(self, "Export variants", text)
            self.accept()
