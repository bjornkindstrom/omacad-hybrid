"""Variants of a design: S, M and L (or 0.2 and 0.4 mm play) as rows of values for the same parameters (Onshape's
Configurations). Which one the model shows is not stored: it is the row whose values the parameters have now."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from omacad.model import expr as exprlib
from omacad.model import quality
from omacad.model.undo import undoable

EMPTY = 1e-6                 # mm³
USUAL_NAMES = ("S", "M", "L", "XL", "XXL")


@dataclass
class Variant:
    name: str
    values: Dict[str, str] = field(default_factory=dict)      # parameter -> expression; the same parameters in every row

    def to_dict(self) -> dict:
        return {"name": self.name, "values": dict(self.values)}


def load(data) -> List[Variant]:
    return [Variant(str(v["name"]), {str(k): str(e) for k, e in v.get("values", {}).items()}) for v in data or ()]


def file_part(name: str) -> str:
    """The variant's name as it can stand in a file name, also on Windows."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .")


def next_name(taken: Sequence[str]) -> str:
    used = {n.casefold() for n in taken}
    free = next((n for n in USUAL_NAMES if n.casefold() not in used), None)
    number = len(used) + 1
    while free is None:
        free = f"Variant {number}" if f"variant {number}" not in used else None
        number += 1
    return free


class VariantsMixin:
    """Used by :class:`Document`, which holds the rows in `variants`."""

    def _with_values(self, values: Dict[str, str]) -> list:
        """The parameter list with other expressions for some of them."""
        return [type(q)(q.name, values.get(q.name, q.expr), q.comment) for q in self.parameters]

    def variant_problems(self, variants: Sequence[Variant]) -> List[str]:
        problems, seen, known = [], set(), {q.name for q in self.parameters}
        for v in variants:
            name = v.name.strip()
            if not file_part(name):
                problems.append("A variant needs a name.")
            elif file_part(name).casefold() in seen:
                problems.append(f"The name '{name}' is used twice (or gives the same file name).")
            seen.add(file_part(name).casefold())
            missing = sorted(set(v.values) - known)
            if missing:
                problems.append(f"{name}: there is no parameter {', '.join(missing)}.")
            elif set(v.values) != set(variants[0].values):
                problems.append(f"{name}: every variant needs a value for the same parameters.")
            else:
                problems += [f"{name}: {p}" for p in self.validate_parameters(self._with_values(v.values))]
        return problems

    @undoable("Change Variants")
    def set_variants(self, variants: Sequence[Variant], show: Optional[str] = None) -> List[str]:
        """Replaces the rows and, with `show`, gives the model the values of that one. Returns problems (nothing is
        changed then)."""
        new = [Variant(v.name.strip(), {k: e.strip() for k, e in v.values.items()}) for v in variants]
        problems = self.variant_problems(new)
        if problems:
            return problems
        old, self.variants = self.variants, new
        problems = self.use_variant(show) if show is not None else []
        if problems:
            self.variants = old
            return problems
        self.notify_changed()
        return []

    @undoable("Switch Variant")
    def use_variant(self, name: str) -> List[str]:
        """Gives the parameters the values of a variant and rebuilds the model. Returns problems."""
        variant = next((v for v in self.variants if v.name == name), None)
        if variant is None:
            return [f"There is no variant called '{name}'."]
        params = self._with_values(variant.values)
        if [q.expr for q in params] == [q.expr for q in self.parameters]:
            return []
        return self.set_parameters(params)

    def active_variant(self) -> Optional[str]:
        """The first variant whose values the parameters have now; None when they have been changed since."""
        now = {q.name: q.expr for q in self.parameters}

        def same(a, b):
            if exprlib.is_plain_number(a) and exprlib.is_plain_number(b):
                return float(a.replace(",", ".")) == float(b.replace(",", "."))
            return a == b
        return next((v.name for v in self.variants
                     if v.values and all(k in now and same(now[k], e) for k, e in v.values.items())), None)

    def variants_using(self, removed) -> List[str]:
        """Why parameters cannot go: the variants have values for them."""
        columns = self.variants[0].values if self.variants else ()
        return [f"The variants have values for '{name}': take it out of Variants first." for name in columns if name in removed]


class VariantError(ValueError):
    """A variant that cannot be built as it should."""


def build_variant(doc, name: str):
    """A separate document with the values of a variant, at full curve smoothness; `doc` is left as it is. Raises
    VariantError when a step or dimension that works now does not work with these values."""
    from omacad.io.exporter import Exporter
    from omacad.model.document import Document
    variant = next((v for v in doc.variants if v.name == name), None)
    if variant is None:
        raise VariantError(f"There is no variant called '{name}'.")
    data = Exporter.document_to_dict(doc)
    data["active_sketch"] = None
    data["parameters"] = [{"name": q.name, "expr": q.expr, "comment": q.comment} for q in doc._with_values(variant.values)]
    failing = {f.feature_id for f in doc.timeline.features if f.error}
    variables = exprlib.get_variables()             # shared by all number fields: the open document's stay
    try:
        with quality.exact():
            made = Document(doc.name)
            Exporter.apply_dict(made, data)
            problems = made.refresh_parameters()    # says which dimensions the solver could not give their value
    finally:
        exprlib.set_variables(variables)
    problems += [f"{f.name}: {f.error}" for f in made.timeline.features if f.error and f.feature_id not in failing]
    for body_id, live in doc.bodies.items():        # a width of 0 is no error in the step, but nothing to print either
        if live.manifold.volume() > EMPTY and (body_id not in made.bodies or made.bodies[body_id].manifold.volume() <= EMPTY):
            problems.append(f"{live.name} has no volume")
    if problems:
        raise VariantError("; ".join(problems))
    for body_id, body in made.bodies.items():
        live = doc.bodies.get(body_id)
        if live is not None:
            body.visible = live.visible
    return made


def export_variants(doc, names: Sequence[str], folder, stem: str, kind: str):
    """Writes the visible bodies of each variant to "<stem> - <variant>.<kind>". Returns (paths written, problems)."""
    from pathlib import Path
    from omacad.io.exporter import Exporter
    write = {"3mf": Exporter.export_all_to_3mf, "stl": Exporter.export_all_to_stl, "step": Exporter.export_all_to_step}[kind]
    written, problems = [], []
    for name in names:
        path = Path(folder) / variant_file(stem, name, kind)
        try:
            made = build_variant(doc, name)
            with quality.exact():
                if not write(made, str(path)):
                    raise VariantError("no visible body")
            written.append(path)
        except (VariantError, OSError) as error:
            problems.append(f"{name}: {error}")
    return written, problems


def variant_file(stem: str, name: str, kind: str) -> str:
    return f"{file_part(stem) or 'design'} - {file_part(name)}.{kind}"
