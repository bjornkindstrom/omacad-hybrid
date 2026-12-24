"""Undo steps: the decorator that makes a Document method one step in the undo history."""
import functools

from omacad import busy
from omacad.model import quality
from omacad.model.features.base import analyse_bodies


def undoable(label: str):
    """Marks a Document method as one undo step. Only the outermost call counts (a step that calls other steps is one
    step), and only if it changed something; the whole document state before it is kept."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if self._undo_depth > 0 or self._restoring:
                return fn(self, *args, **kwargs)

            def step():
                self._undo_depth += 1
                before = self.snapshot()
                feature_ids_before = {f.feature_id for f in self.timeline.features}
                bodies_before = {bid: b.manifold for bid, b in self.bodies.items()}
                was_interactive = quality.is_interactive_mode()
                quality.set_interactive_mode(False)     # a real change is built at full quality (coarse is for previews)
                try:
                    result = fn(self, *args, **kwargs)
                    self._finish_object_operation(feature_ids_before, bodies_before)
                    analyse_bodies(self)    # bodies made without a full rebuild: analysed here, off the GUI thread
                    return result
                except Exception:
                    self.restore(before)
                    raise
                finally:
                    quality.set_interactive_mode(was_interactive)
                    self._undo_depth -= 1
                    try:
                        self._push_doc_undo(label, before)
                    except Exception as e:   # never let book-keeping break the operation itself
                        print(f"Undo book-keeping failed for {label}: {e}")
            return busy.run(label, step)
        return wrapper
    return deco
