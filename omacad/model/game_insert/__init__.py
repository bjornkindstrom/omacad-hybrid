"""Board game inserts: a plan (the game's box, its contents, trays and their places) and the solids built from it.

`plan.py` sizes and checks, `pack.py` arranges automatically, `solids.py` builds, `group.py` keeps the plan in a document."""
from omacad.model.game_insert.plan import (  # noqa: F401
    SLEEVES, Check, Placed, arrange_needed, checks, content_size, default_plan, el_dorado, new_cell, new_tray, settle, wells)
