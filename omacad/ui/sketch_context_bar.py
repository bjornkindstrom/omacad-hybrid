"""The bar beside the selected sketch elements: only the relations that fit them, plus dimension and construction. It
stays where the selection was made and steps aside while something is dragged or a tool is active."""
from omacad.ui import theme
from omacad.ui.context_bar import ICON_PX, ContextBar

SHORTCUTS = {"HORIZONTAL": "H", "VERTICAL": "V", "EQUAL": "=", "FIX": "K"}
MAX_SELECTED = 60          # a big box selection wants Move or Delete, not a relation between everything


class SketchContextBar(ContextBar):
    def _rebuild(self, kinds) -> None:
        from omacad.ui import commands
        from omacad.ui.ribbon import Ribbon
        self._clear()
        for ctype, label, icon, tip in Ribbon.CONSTRAINTS:
            if ctype in kinds:
                key = SHORTCUTS.get(ctype)
                self._add(label, theme.tool_icon(icon, ICON_PX), f"<b>{label}</b>{f' ({key})' if key else ''}<br>{tip}",
                          lambda c=ctype: self.view.apply_constraint(c))
        d = commands.get("dimension")
        self._add(d.label, theme.command_icon("dimension", d.icon, ICON_PX),
                  "<b>Dimension</b> (D)<br>Measure from what is selected: click where the value goes, or a second element",
                  self._dimension)
        c = commands.get("construction")
        self._add(c.label, theme.command_icon("construction", c.icon, ICON_PX),
                  "<b>Construction</b> (X)<br>Turn the selected curves into dashed helper lines, or back",
                  self.view.construction_command)
        self.kinds = tuple(kinds)

    def _dimension(self) -> None:
        view = self.view
        picked = [e for e in view.doc.active_sketch.entities if e.entity_id in view.selected_entities]
        view._start_guided_dimension([("ent", picked[0])] if len(picked) == 1 else [],
                                     "Dimension: click where the value goes, or a second element.")

    def refresh(self) -> None:
        """Show what fits the selection, or hide."""
        view = self.view
        sk = view.doc.active_sketch
        idle = (sk is not None and view.sketch_tool == "NONE" and view._constraint_guide is None and not view.is_busy()
                and view.measure is None and 0 < len(view.selected_entities) <= MAX_SELECTED)
        from omacad.ui.settings import get_settings
        kinds = view.fitting_constraints() if idle and get_settings().get("sketch_context_bar", True) else []
        if not kinds:
            self.hide()
            return
        if tuple(kinds) != self.kinds:
            self._rebuild(kinds)
        self._show_beside_anchor()
