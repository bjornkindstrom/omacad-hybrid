"""The bar beside a face, edge, profile or body that was just clicked: the few tools that take exactly that selection
(`commands.SELECTION_BAR`). The first one, with its name, is what Press Pull (Q) or the most common tool would do."""
from omacad.ui import commands, theme
from omacad.ui.context_bar import ICON_PX, ContextBar


class SolidContextBar(ContextBar):
    def __init__(self, view):
        super().__init__(view)
        self._opened_for = None        # the selection the bar was opened for; any other selection closes it
        self._world = None             # the clicked point on the model: the bar follows it when the camera moves

    def _selection(self):
        view, doc = self.view, self.view.doc
        context = view.selection_context()
        if not context:
            return None
        return (context, len(view.selected_edges), len(view.selected_faces), tuple(doc.selected_body_ids),
                doc.selected_profile, tuple(doc.selected_extra))

    def open_at(self, x: float, y: float, world=None) -> None:
        """A click in the view chose something: show its tools there."""
        self.anchor, self._world = (x, y), world
        self._opened_for = self._selection()
        self.refresh()

    def reopen(self) -> None:
        """The selection grew at the same place: show its tools there again."""
        if self.anchor is not None:
            self._opened_for = self._selection()
            self.refresh()

    def close_bar(self) -> None:
        self._opened_for = None
        self.hide()

    def refresh(self) -> None:
        """Stay while the selection the bar was opened for still stands and no tool is open, else go away."""
        from omacad.ui.settings import get_settings
        view = self.view
        if self._opened_for is None or view.is_orbiting or view.is_panning:
            self.hide()
            return
        if (view.doc.active_sketch is not None or view.active_tool_title() or view.is_busy() or view.measure is not None
                or self._selection() != self._opened_for or not get_settings().get("solid_context_bar", True)):
            self.close_bar()
            return
        kinds = tuple(commands.SELECTION_BAR.get(self._opened_for[0], ()))
        if not kinds:
            self.close_bar()
            return
        if kinds != self.kinds:
            self._rebuild(kinds)
        if self._world is not None:
            at = view.world_to_screen(self._world)
            if at is None or not (0 <= at[0] <= view.width() and 0 <= at[1] <= view.height()):
                self.hide()                    # scrolled out of sight; comes back with it
                return
            self.anchor = (float(at[0]), float(at[1]))
        self._show_beside_anchor()

    def _rebuild(self, kinds) -> None:
        self._clear()
        for i, cid in enumerate(kinds):
            c = commands.get(cid)
            key = f" ({c.shortcut})" if c.shortcut else ""
            self._add(c.label, theme.command_icon(cid, c.icon, ICON_PX), f"<b>{c.label}</b>{key}<br>{c.tip}",
                      lambda cid=cid: self._run(cid), text=c.label if i == 0 else "")
        self.kinds = kinds

    def _run(self, cid: str) -> None:
        self.close_bar()
        self.view.menu_command.emit(cid)
