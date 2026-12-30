"""Reading user scripts: their NAME / DESCRIPTION / PARAMS without running them, loading the module, and turning the
values typed in the parameter panel into the dict `run(ctx, params)` gets."""
import ast
import re
import importlib.util
import itertools
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

PARAM_TYPES = ("float", "int", "bool", "choice", "str")
_counter = itertools.count(1)


class ScriptError(Exception):
    """A problem the script author can fix (bad PARAMS, a missing profile ...). The message says what to change."""


@dataclass
class Param:
    name: str
    type: str = "float"
    default: Any = 0.0
    label: str = ""
    min: Optional[float] = None
    max: Optional[float] = None
    step: Optional[float] = None
    decimals: Optional[int] = None
    unit: str = ""
    choices: List[Any] = field(default_factory=list)
    help: str = ""

    @property
    def title(self) -> str:
        return self.label or self.name.replace("_", " ").capitalize()

    def coerce(self, value: Any) -> Any:
        """`value` as this parameter's type, kept inside min/max; the default when it can't be read."""
        try:
            if self.type == "bool":
                if isinstance(value, str):
                    return value.strip().lower() in ("1", "true", "yes", "on")
                return bool(value)
            if self.type == "str":
                return "" if value is None else str(value)
            if self.type == "choice":
                return value if value in self.choices else self.default
            v = int(round(float(value))) if self.type == "int" else float(value)
        except (TypeError, ValueError):
            return self.default
        if self.min is not None and v < self.min:
            v = type(v)(self.min)
        if self.max is not None and v > self.max:
            v = type(v)(self.max)
        return v


@dataclass
class ScriptInfo:
    path: Path
    name: str
    description: str = ""
    params: List[Param] = field(default_factory=list)
    error: str = ""          # why the script can't be run as it is ("" = fine)
    family: str = ""         # a built-in tool it is a version of ("jar", "star_brackets", "box_row"): its submenu
    output_name: str = ""    # default for the Name field (what the made things are called); "" = NAME
    image_path: Optional[Path] = None

    easy_params: Optional[List[str]] = None
    presets: List[Dict[str, Any]] = field(default_factory=list)
    groups: List[Dict[str, Any]] = field(default_factory=list)     # GROUPS: the panel's setting buttons

    pictures: Dict[str, Any] = field(default_factory=dict)         # PICTURES: drawings of the parts and the choices
    quick: List[Dict[str, Any]] = field(default_factory=list)      # QUICK: the settings in the bar beside the model
    guide: List[Dict[str, Any]] = field(default_factory=list)      # GUIDE: the steps of its own window (scripting/guide.py)

    @property
    def default_name(self) -> str:
        return self.output_name or self.name


def parse_params(raw: Any) -> List[Param]:
    """PARAMS (a list of dicts) as Param objects. Raises ScriptError saying exactly what is wrong."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ScriptError("PARAMS must be a list of dicts, e.g. [{\"name\": \"length\", \"type\": \"float\", \"default\": 20}].")
    out, seen = [], set()
    allowed = set(Param.__dataclass_fields__)
    for i, d in enumerate(raw):
        if not isinstance(d, dict):
            raise ScriptError(f"PARAMS[{i}] must be a dict.")
        unknown = set(d) - allowed
        if unknown:
            raise ScriptError(f"PARAMS[{i}] has unknown keys {sorted(unknown)}; allowed: {sorted(allowed)}.")
        name = d.get("name")
        if not isinstance(name, str) or not name.isidentifier():
            raise ScriptError(f"PARAMS[{i}] needs a \"name\" that is a Python identifier (got {name!r}).")
        if name in seen:
            raise ScriptError(f"PARAMS has the name {name!r} twice.")
        seen.add(name)
        ptype = d.get("type", "float")
        if ptype not in PARAM_TYPES:
            raise ScriptError(f"PARAMS {name!r}: type must be one of {list(PARAM_TYPES)} (got {ptype!r}).")
        if "default" not in d:
            raise ScriptError(f"PARAMS {name!r} needs a \"default\" value.")
        p = Param(**d)
        if ptype == "choice":
            if not p.choices:
                raise ScriptError(f"PARAMS {name!r}: a choice needs a non-empty \"choices\" list.")
            if p.default not in p.choices:
                raise ScriptError(f"PARAMS {name!r}: default {p.default!r} is not one of the choices.")
        elif ptype in ("float", "int"):
            for key in ("default", "min", "max", "step"):
                v = getattr(p, key)
                if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                    raise ScriptError(f"PARAMS {name!r}: {key} must be a number (got {v!r}).")
            if p.min is not None and p.max is not None and p.min > p.max:
                raise ScriptError(f"PARAMS {name!r}: min is larger than max.")
        out.append(p)
    return out


def parse_presets(raw: Any, params: List[Param]) -> List[Dict[str, Any]]:
    """PRESETS (a list of dicts with label and values) validated against `params`."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ScriptError("PRESETS must be a list of dicts, e.g. [{\"label\": \"Small\", \"values\": {\"width\": 50}}].")
    by_name = {p.name: p for p in params}
    out = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ScriptError(f"PRESETS[{i}] must be a dict.")
        unknown = set(item) - {"label", "values", "help"}
        if unknown:
            raise ScriptError(f"PRESETS[{i}] has unknown keys {sorted(unknown)}; allowed: ['help', 'label', 'values'].")
        label = item.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ScriptError(f"PRESETS[{i}] needs a non-empty \"label\" string.")
        values = item.get("values")
        if not isinstance(values, dict) or not values:
            raise ScriptError(f"PRESETS[{i}] needs a non-empty \"values\" dict.")
        coerced = {}
        for k, v in values.items():
            if k not in by_name:
                raise ScriptError(f"PRESETS[{i}] ({label!r}) refers to unknown parameter {k!r}.")
            coerced[k] = by_name[k].coerce(v)
        help_text = item.get("help", "")
        if not isinstance(help_text, str):
            raise ScriptError(f"PRESETS[{i}] \"help\" must be a string.")
        out.append({"label": label.strip(), "values": coerced, "help": help_text.strip()})
    return out


def parse_groups(raw: Any, params: List[Param]) -> List[Dict[str, Any]]:
    """GROUPS (a list of dicts with label and params) validated against `params`."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ScriptError("GROUPS must be a list of dicts, e.g. [{\"label\": \"Roof\", \"params\": [\"roof_height\"]}].")
    names, used, out = {p.name for p in params}, set(), []
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or set(item) != {"label", "params"}:
            raise ScriptError(f"GROUPS[{i}] must be a dict with the keys 'label' and 'params'.")
        label, members = item["label"], item["params"]
        if not isinstance(label, str) or not label.strip():
            raise ScriptError(f"GROUPS[{i}] needs a non-empty \"label\" string.")
        if not isinstance(members, (list, tuple)) or not members:
            raise ScriptError(f"GROUPS[{i}] ({label!r}) needs a non-empty \"params\" list of parameter names.")
        for n in members:
            if n not in names:
                raise ScriptError(f"GROUPS[{i}] ({label!r}) refers to unknown parameter {n!r}.")
            if n in used:
                raise ScriptError(f"GROUPS[{i}] ({label!r}): parameter {n!r} is already in a group.")
            used.add(n)
        out.append({"label": label.strip(), "params": list(members)})
    return out


GUIDE_KEYS = {"title", "text", "params", "more", "when", "only", "picture", "view_from"}


def parse_guide(raw: Any, params: List[Param]) -> List[Dict[str, Any]]:
    """GUIDE (a list of steps) validated against `params`, every key filled in. Called after PICTURES' patterns exist."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ScriptError("GUIDE must be a list of steps, e.g. [{\"title\": \"The box\", \"params\": [\"width\"]}].")
    by_name, used, out = {p.name: p for p in params}, set(), []

    def known(name, where):
        if name not in by_name:
            raise ScriptError(f"{where} refers to unknown parameter {name!r}.")
        return name

    def condition(cond, where):
        """{parameter: [values]}: true when every one of them has one of its values."""
        if not isinstance(cond, dict):
            raise ScriptError(f"{where} must be a dict, e.g. {{\"lid\": [True]}}.")
        for name, values in cond.items():
            if not isinstance(values, (list, tuple)) or not values:
                raise ScriptError(f"{where}: {name!r} needs a list of values.")
            p = by_name[known(name, where)]
            wrong = [v for v in values if p.type == "choice" and v not in p.choices or p.type == "bool" and not isinstance(v, bool)]
            if wrong:
                raise ScriptError(f"{where}: {name!r} can never be {wrong[0]!r}.")
        return {name: list(values) for name, values in cond.items()}

    def numbers(value, many, where):
        if not isinstance(value, (list, tuple)) or len(value) != many or not all(isinstance(v, (int, float)) for v in value):
            raise ScriptError(f"{where} must be {many} numbers.")
        return tuple(float(v) for v in value)
    for i, step in enumerate(raw):
        where = f"GUIDE[{i}]"
        if not isinstance(step, dict) or set(step) - GUIDE_KEYS:
            raise ScriptError(f"{where} must be a dict with 'title' and any of {sorted(GUIDE_KEYS - {'title'})}.")
        title, text = step.get("title"), step.get("text", "")
        if not isinstance(title, str) or not title.strip() or not isinstance(text, str):
            raise ScriptError(f"{where} needs a \"title\", and its \"text\" must be a string.")
        where = f"GUIDE[{i}] ({title!r})"
        lists = []
        for key in ("params", "more"):
            names = step.get(key, [])
            if not isinstance(names, (list, tuple)):
                raise ScriptError(f"{where}: \"{key}\" must be a list of parameter names.")
            for n in names:
                if known(n, where) in used:
                    raise ScriptError(f"{where}: parameter {n!r} is already in a step.")
                used.add(n)
            lists.append(list(names))
        if not lists[0] and not lists[1]:
            raise ScriptError(f"{where} asks for nothing: give it \"params\".")
        only = step.get("only", {})
        if not isinstance(only, dict) or set(only) - set(lists[0] + lists[1]):
            raise ScriptError(f"{where}: \"only\" is a dict with parameters of this step, e.g. {{\"text\": {{\"sign\": [True]}}}}.")
        picture = step.get("picture")
        if picture is not None:
            if not isinstance(picture, dict) or set(picture) - {"shapes", "sizes"}:
                raise ScriptError(f"{where}: \"picture\" is a dict with \"shapes\" and \"sizes\".")
            shapes, sizes = [], []
            for shape in picture.get("shapes", []):
                path, fill = (shape, "") if isinstance(shape, str) else (tuple(shape) + ("",))[:2]
                if not isinstance(path, str) or not PATH_DATA.fullmatch(path) or fill and not COLOUR.fullmatch(str(fill)):
                    raise ScriptError(f"{where}: a shape is SVG path data, or (path data, \"#rrggbb\").")
                shapes.append((path, fill))
            for size in picture.get("sizes", []):
                if not isinstance(size, dict) or not {"param", "from", "to"} <= set(size) or set(size) - {"param", "from", "to", "label"}:
                    raise ScriptError(f"{where}: a size is {{\"param\": name, \"from\": (x, y), \"to\": (x, y)}} and maybe \"label\".")
                name = known(size["param"], where)
                sizes.append({"param": name, "from": numbers(size["from"], 2, where), "to": numbers(size["to"], 2, where),
                              "label": str(size.get("label") or by_name[name].title.split(" (")[0])})
            picture = {"shapes": shapes, "sizes": sizes}
        side = step.get("view_from")
        out.append({"title": title.strip(), "text": text.strip(), "params": lists[0], "more": lists[1], "picture": picture,
                    "when": condition(step.get("when", {}), f"{where} \"when\""),
                    "only": {n: condition(c, f"{where} \"only\"") for n, c in only.items()},
                    "view_from": None if side is None else numbers(side, 3, f"{where} \"view_from\"")})
    return out


QUICK_KEYS = ("param", "label", "step", "of")
QUICK_DEFAULT = 5        # settings in the bar of a script that has no QUICK


PATH_DATA = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9eE\s.,+-]+")
COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")


def parse_pictures(raw: Any, params: List[Param]) -> Dict[str, Any]:
    """PICTURES: {part or yes/no parameter: picture, choice parameter: {choice: picture}}. A tuple of parameters shares
    one dict. A picture is SVG path data in a 24 x 24 box or a colour, "#rrggbb"."""
    by_name, out = {p.name: p for p in params}, {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        raise ScriptError("PICTURES must be a dict, e.g. {\"Roof\": \"M2 13L12 4l10 9\"}.")

    def checked(picture, where):
        if not isinstance(picture, str) or not (COLOUR.fullmatch(picture) or PATH_DATA.fullmatch(picture)):
            raise ScriptError(f"PICTURES[{where!r}] must be SVG path data like \"M2 13L12 4l10 9\" or a colour like \"#c81414\".")
        return picture
    for key, value in raw.items():
        names = key if isinstance(key, tuple) else (key,)
        if not isinstance(value, dict):
            out.update({str(name): checked(value, name) for name in names})
            continue
        for name in names:
            if name not in by_name or by_name[name].type != "choice":
                raise ScriptError(f"PICTURES[{name!r}]: only a choice parameter has a picture for each choice.")
        known = {c for name in names for c in by_name[name].choices}
        for choice, picture in value.items():
            if choice not in known:
                raise ScriptError(f"PICTURES[{key!r}]: there is no choice {choice!r}.")
            checked(picture, choice)
        for name in names:
            out[name] = {c: value[c] for c in by_name[name].choices if c in value}
    return out


def parse_quick(raw: Any, params: List[Param], easy: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """QUICK (names, or dicts with param, label, step and of) validated against `params`, every key filled in. Without
    QUICK: the first Easy settings."""
    by_name = {p.name: p for p in params}
    if raw is None:
        names = [n for n in (easy if easy is not None else by_name) if n in by_name]
        raw = names[:QUICK_DEFAULT]
    if not isinstance(raw, (list, tuple)):
        raise ScriptError("QUICK must be a list, e.g. [\"width\", {\"param\": \"roof_height\", \"label\": \"Roof\"}].")
    out = []
    for i, item in enumerate(raw):
        item = {"param": item} if isinstance(item, str) else item
        if not isinstance(item, dict) or "param" not in item or set(item) - set(QUICK_KEYS):
            raise ScriptError(f"QUICK[{i}] must be a parameter name or a dict with 'param' and any of 'label', 'step', 'of'.")
        name, of = item["param"], item.get("of")
        if name not in by_name:
            raise ScriptError(f"QUICK[{i}] refers to unknown parameter {name!r}.")
        if any(name == other["param"] for other in out):
            raise ScriptError(f"QUICK[{i}]: parameter {name!r} is there already.")
        if (item.get("step") or of is not None) and by_name[name].type != "int":
            raise ScriptError(f"QUICK[{i}]: 'step' and 'of' need an int parameter ({name!r} is not).")
        if of is not None and (of not in by_name or by_name[of].type != "int"):
            raise ScriptError(f"QUICK[{i}]: 'of' must name an int parameter that tells how many there are.")
        label = str(item.get("label") or "").strip() or by_name[name].title.split(" (")[0]
        out.append({"param": name, "label": label, "step": bool(item.get("step") or of is not None), "of": of})
    return out


def _literal(tree: ast.Module, name: str) -> Any:
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        for t in targets:
            if isinstance(t, ast.Name) and t.id == name:
                try:
                    return ast.literal_eval(value)
                except ValueError:
                    raise ScriptError(f"{name} must be plain data (numbers, strings, lists, dicts), not computed.")
    return None


def read_info(path) -> ScriptInfo:
    """NAME, DESCRIPTION and PARAMS read from the source without running it (safe for listing a folder)."""
    path = Path(path)
    info = ScriptInfo(path=path, name=path.stem.replace("_", " ").capitalize())
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as e:
        info.error = f"Syntax error on line {e.lineno}: {e.msg}"
        return info
    except (OSError, UnicodeDecodeError) as e:
        info.error = f"Can't read the file: {e}"
        return info
    try:
        name = _literal(tree, "NAME")
        if isinstance(name, str) and name.strip():
            info.name = name.strip()
        desc = _literal(tree, "DESCRIPTION")
        if isinstance(desc, str):
            info.description = desc.strip()
        family = _literal(tree, "FAMILY")
        if isinstance(family, str):
            info.family = family.strip()
        out_name = _literal(tree, "OUTPUT_NAME")
        if isinstance(out_name, str):
            info.output_name = out_name.strip()
        info.params = parse_params(_literal(tree, "PARAMS"))
        easy = _literal(tree, "EASY_PARAMS")
        if easy is not None and (not isinstance(easy, list) or not all(isinstance(x, str) for x in easy)):
            raise ScriptError("EASY_PARAMS must be a list of parameter names.")
        info.easy_params = easy
        info.presets = parse_presets(_literal(tree, "PRESETS"), info.params)
        info.groups = parse_groups(_literal(tree, "GROUPS"), info.params)
        info.quick = parse_quick(_literal(tree, "QUICK"), info.params, easy)
        info.pictures = parse_pictures(_literal(tree, "PICTURES"), info.params)
        info.guide = parse_guide(_literal(tree, "GUIDE"), info.params)
        img = _literal(tree, "IMAGE")
        if isinstance(img, str) and img.strip():
            candidate = (path.parent / img.strip()).resolve()
            if candidate.exists():
                info.image_path = candidate
    except ScriptError as e:
        info.error = str(e)
        return info
    if info.image_path is None:
        for ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            candidate = path.with_suffix(ext)
            if candidate.exists():
                info.image_path = candidate
                break
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        info.error = "The script needs a top-level function `def run(ctx, params):`."
    return info


def load_module(path):
    """Runs the script file as a fresh module (top-level code only) and returns it."""
    path = Path(path)
    spec = importlib.util.spec_from_file_location(f"omacad_user_script_{next(_counter)}", str(path))
    if spec is None or spec.loader is None:
        raise ScriptError(f"Can't load {path.name}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "run", None)):
        raise ScriptError("The script needs a top-level function `def run(ctx, params):`.")
    return module


def resolve_values(params: List[Param], values: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Defaults, overridden by `values` (what the panel or the last run had), each checked against its Param."""
    values = values or {}
    return {p.name: p.coerce(values[p.name]) if p.name in values else p.coerce(p.default) for p in params}
