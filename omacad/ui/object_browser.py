"""Object history presentation and editing helpers for the browser."""
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTreeWidgetItem
from PySide6.QtGui import QColor
from omacad.ui.timeline_bar import FeatureNodeWidget
from omacad.ui import theme
from omacad.model.feature_parameters import parameter_unit, parameter_label


ROLE = Qt.ItemDataRole.UserRole
FEATURE_ROLE = ROLE + 1
HINT_ROLE = ROLE + 2          # faint text after the name (a step's main size); not part of the name when renaming


# Studio icons tell apart steps that share one emoji in the other icon sets (a chamfer is not a fillet)
_STUDIO_KINDS = {("fillet", "chamfer"): "chamfer", ("pattern", "linear"): "pattern_linear",
                 ("pattern", "circular"): "pattern_circular", ("pattern", "fill"): "pattern_fill",
                 ("pattern", "mirror"): "mirror"}
_STUDIO_TYPES = {"move": "move", "scale": "scale", "delete_body": "delete", "import_mesh": "import"}


def _feature_studio_icon(feat) -> str:
    """The Studio icon name of a step (by its type and kind), or "" when the Studio icons are not chosen."""
    from omacad.ui.settings import get_settings
    if get_settings().get("icon_theme") != theme.STUDIO_ICONS:
        return ""
    symbol = FeatureNodeWidget.FEATURE_ICONS.get(feat.feature_type, '⚙️')
    return (_STUDIO_KINDS.get((feat.feature_type, getattr(feat, "kind", "")))
            or _STUDIO_TYPES.get(feat.feature_type) or theme.EMOJI_TO_TOOL.get(symbol, ""))

BOX_ROW_PARAMS_CONFIG = [
    ("height", "Height (Z)", "mm"),
    ("length", "Length (X)", "mm"),
    ("width", "Width (Y)", "mm"),
    ("count", "Boxes count", ""),
    ("spacing", "Spacing", "mm"),
    ("wall_thickness", "Wall thickness", "mm"),
    ("bottom_thickness", "Bottom thickness", "mm"),
    ("outer_round", "Outer round", "mm"),
    ("inner_round", "Inner round", "mm"),
]

BOX_ROW_LID_PARAMS_CONFIG = [
    ("lid_lock", "Lid snaps shut (1 = on, 0 = off)", ""),
    ("clearance", "3D print clearance", "mm"),
    ("slot_length", "Slot length (0 = auto)", "mm"),
    ("slot_width", "Slot width (0 = auto)", "mm"),
    ("lip_height", "Groove height from top", "mm"),
    ("lip_step", "Groove depth into wall", "mm"),
]

BOX_ROW_HONEYCOMB_PARAMS_CONFIG = [
    ("honeycomb", "Honeycomb (1 = on, 0 = off)", ""),
    ("honeycomb_size", "Honeycomb cell size", "mm"),
    ("honeycomb_wall", "Honeycomb rib thickness", "mm"),
    ("honeycomb_margin", "Honeycomb margin", "mm"),
]

STAR_BRACKET_PARAMS_CONFIG = [
    ("assembled", "Assembled view (1 = star, 0 = parts)", ""),
    ("tube_length", "Tube length", "mm"),
    ("tube_size", "Tube size", "mm"),
    ("clearance", "3D print clearance", "mm"),
    ("wall_thickness", "Wall thickness", "mm"),
    ("socket_depth", "Socket depth", "mm"),
    ("hole_diameter", "Screw hole diameter", "mm"),
    ("hole_offset", "Screw hole offset", "mm"),
    ("double_holes", "Double screw holes (1 = yes, 0 = no)", ""),
    ("hole_spacing", "Screw hole spacing", "mm"),
    ("reinforcement", "Reinforcement web (1 = yes, 0 = no)", ""),
    ("post", "Connector post (1 = yes, 0 = no)", ""),
    ("post_height", "Connector post height", "mm"),
    ("second_star", "Second star (1 = yes, 0 = no)", ""),
    ("cross_tube_length", "Connecting tube length", "mm"),
    ("outer_angle", "Outer angle (tip)", "°"),
    ("inner_angle", "Inner angle (valley)", "°"),
]


def _add_script_group_settings(grow, doc, gid):
    from pathlib import Path
    from omacad.scripting.loader import read_info

    og = next((g for g in getattr(doc, "object_groups", []) if g["id"] == gid), None)
    if not og:
        return
    script_path = og.get("script_path")
    params = doc.script_group_params(gid)
    if not script_path or not params:
        return
    p_file = Path(script_path)
    if not p_file.is_file():
        return
    info = read_info(p_file)
    if info.error or not info.params:
        return
    if info.easy_params is None:
        display_params = list(info.params)
    elif len(info.easy_params) == 0:
        return
    else:
        param_map = {p.name: p for p in info.params}
        display_params = [param_map[k] for k in info.easy_params if k in param_map]
    if not display_params:
        return

    settings_node = QTreeWidgetItem(grow, ["⚙️ Settings", ""])
    settings_node.setData(0, ROLE, ("group_settings", gid))
    settings_node.setExpanded(True)

    for p in display_params:
        val = params.get(p.name, p.default)
        if p.type == "bool":
            val_str = str(int(bool(val)))
        elif p.type == "float" or isinstance(val, float):
            val_str = f"{float(val):g}"
        else:
            val_str = f"{val}"
        suffix = f" {p.unit}" if p.unit else ""
        row = QTreeWidgetItem(settings_node, [f"{p.title}: {val_str}{suffix}", ""])
        row.setData(0, ROLE, ("group_param", (gid, p.name)))
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
        tip = f"{p.help} — double-click or click the pencil to edit" if p.help else "Double-click or click the pencil to edit"
        row.setToolTip(0, tip)
        _pencil(row)


def _add_star_bracket_group_settings(grow, doc, gid):
    params = doc.star_bracket_group_params(gid)
    if not params:
        return
    settings_node = QTreeWidgetItem(grow, ["⚙️ Settings", ""])
    settings_node.setData(0, ROLE, ("group_settings", gid))
    settings_node.setExpanded(True)

    for key, label, unit in STAR_BRACKET_PARAMS_CONFIG:
        val = params.get(key)
        if val is None:
            continue
        if isinstance(val, bool):
            val = int(val)
        val_str = f"{val:g}" if isinstance(val, float) else f"{val}"
        suffix = f" {unit}" if unit else ""
        row = QTreeWidgetItem(settings_node, [f"{label}: {val_str}{suffix}", ""])
        row.setData(0, ROLE, ("group_param", (gid, key)))
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
        row.setToolTip(0, "Double-click or click the pencil to edit for all brackets in group")
        _pencil(row)


def _add_box_row_group_settings(grow, doc, gid):
    params = doc.box_row_group_params(gid)
    if not params:
        return
    settings_node = QTreeWidgetItem(grow, ["⚙️ Settings", ""])
    settings_node.setData(0, ROLE, ("group_settings", gid))
    settings_node.setExpanded(True)

    items_to_add = list(BOX_ROW_PARAMS_CONFIG) + list(BOX_ROW_HONEYCOMB_PARAMS_CONFIG)
    if params.get("has_lid", False):
        items_to_add.extend(BOX_ROW_LID_PARAMS_CONFIG)

    for key, label, unit in items_to_add:
        val = params.get(key)
        if val is None:
            continue
        if isinstance(val, bool):
            val = int(val)
        val_str = f"{val:g}" if isinstance(val, float) else f"{val}"
        suffix = f" {unit}" if unit else ""
        row = QTreeWidgetItem(settings_node, [f"{label}: {val_str}{suffix}", ""])
        row.setData(0, ROLE, ("group_param", (gid, key)))
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
        row.setToolTip(0, "Double-click or click the pencil to edit for all boxes in group")
        _pencil(row)


def _is_deleted(doc, oid, features) -> bool:
    """A body removed by its own Delete step leaves the browser (undo or the timeline bring it back). Rolled back to
    before that step, the body exists again and so does its row."""
    history = doc.object_history

    def has_body(object_id) -> bool:    # what a Combine or Split used up hangs under the object and may have none left
        return (any(b in doc.bodies for b in history.objects[object_id].body_ids)
                or any(has_body(child) for used in history.children(object_id).values() for child in used))

    return (not has_body(oid)
            and any(features[f].feature_type == "delete_body" and not features[f].suppressed
                    for f in history.objects[oid].feature_ids if f in features))


def add_histories(browser, root):
    doc = browser.doc
    history = doc.object_history
    history.sync(doc)
    group = QTreeWidgetItem(root, ['Objects', ''])
    group.setData(0, ROLE, ('group', 'objects'))
    group.setExpanded(True)
    excluded = history.excluded()
    features = {f.feature_id: f for f in doc.timeline.features}
    grouped_oids = set()
    for og in getattr(doc, "object_groups", []):
        members = [oid for oid in og.get("objects", []) if oid in history.objects and history.objects[oid].parent_id is None]
        shown = [oid for oid in members if not _is_deleted(doc, oid, features)]
        grouped_oids.update(members)
        if members and not shown:
            continue                                 # every box or bracket of the group was deleted
        gid = og["id"]
        gname = og["name"]
        gvis = og.get("visible", True)
        grow = QTreeWidgetItem(group, [f"📁 {gname}", ""])
        grow.setData(0, ROLE, ("object_group", gid))
        grow.setFlags(grow.flags() | Qt.ItemFlag.ItemIsEditable)
        grow.setExpanded(True)
        browser._style_eye(grow, gvis)
        if hasattr(doc, "is_box_row_group") and doc.is_box_row_group(gid):
            _add_box_row_group_settings(grow, doc, gid)
        elif hasattr(doc, "is_star_bracket_group") and doc.is_star_bracket_group(gid):
            _add_star_bracket_group_settings(grow, doc, gid)
        elif hasattr(doc, "is_script_group") and doc.is_script_group(gid):
            _add_script_group_settings(grow, doc, gid)
        for oid in shown:
            _add_object(browser, grow, oid, features, excluded)

    for oid, obj in history.objects.items():
        # a split half with no steps of its own that is gone (removed from a copy, or the split did nothing) has nothing to show
        gone = not obj.feature_ids and not any(b in doc.bodies for b in obj.body_ids)
        if obj.parent_id is None and oid not in grouped_oids and not gone and not _is_deleted(doc, oid, features):
            _add_object(browser, group, oid, features, excluded)
    # An unfinished sketch has not yet become a feature.
    sk = doc.active_sketch
    if sk and not any(f.feature_type == 'sketch' and f.sketch.sketch_id == sk.sketch_id for f in features.values()):
        node = QTreeWidgetItem(group, ['✏️ ' + sk.name, ''])
        node.setData(0, ROLE, ('sketch', sk.sketch_id))
        _add_sketch_rows(node, sk)


def _pencil(row):
    """A pencil in the eye column of an editable value row: one click edits it (a double-click on a row that is
    already selected was easy to miss)."""
    row.setIcon(1, theme.named_icon('sketch', '✏️', 18))
    row.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)
    row.setToolTip(1, 'Click to edit the value')


def _add_sketch_rows(node, sketch):
    """A sketch's dimensions (editable), polygon sides (editable), and texts (double-click edits the text)."""
    for dim in sketch.dimensions:
        unit = '°' if dim.dim_type == 'ANGLE' else 'mm'
        row = QTreeWidgetItem(node, [f'{dim.name or dim.dim_type}: {dim.expr or f"{dim.value:g}"} {unit}', ''])
        row.setData(0, ROLE, ('dimension', (sketch.sketch_id, dim.dim_id)))
        if dim.is_reference:
            row.setText(0, f'{dim.name or dim.dim_type}: ({dim.value:g} {unit})')
            row.setToolTip(0, 'Reference dimension: measured from geometry, not editable. Use the sketch relations panel to make it driving.')
        else:
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
            row.setToolTip(0, f'{dim.value:g} — double-click or click the pencil to edit')
            _pencil(row)
    if hasattr(sketch, "polygon_groups"):
        for gid, pdata in sketch.polygon_groups().items():
            sides = pdata["sides"]
            row = QTreeWidgetItem(node, [f'Polygon sides: {sides}', ''])
            row.setData(0, ROLE, ('polygon_sides', (sketch.sketch_id, gid)))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
            row.setToolTip(0, f'{sides} sides — double-click or click the pencil to edit')
            _pencil(row)
    from omacad.model.sketch import SketchText
    for entity in sketch.entities:
        if isinstance(entity, SketchText):
            row = QTreeWidgetItem(node, ['🔤 ' + entity.text.replace('\n', ' ')[:24], ''])
            row.setData(0, ROLE, ('sketch_text', f'{sketch.sketch_id}:{entity.entity_id}'))


def _italic(item):
    font = item.font(0)
    font.setItalic(True)
    item.setFont(0, font)


def _step_hint(feat) -> str:
    """The step's main size, as its tooltip in the timeline says it: "60 × 30 × 40 mm"."""
    lines = FeatureNodeWidget._describe(feat).split('\n')
    return lines[1].replace(' x ', ' × ') if len(lines) > 1 else ''


AUTO_BODY_NAME = re.compile(r'[A-Z][a-z]+( [A-Za-z]+)? \d+')     # "Extrude 1", "Revolve 2": named by its step, not by the user


def _body_label(body, object_name, count, number):
    """A body named after the step that made it ("Extrude 1") reads "Body of <object>", so it follows the object's name
    (Body 2 -> "Body of Body 2", Bänk -> "Body of Bänk"); a name the user gave the body stays."""
    if body.name == object_name and count == 1:
        return 'Body'                                # the object above says the name already
    if body.name == object_name or not AUTO_BODY_NAME.fullmatch(body.name):
        return body.name
    return f'Body of {object_name}' + (f' {number}' if count > 1 else '')


def _add_object(browser, group, oid, features, excluded):
    """One object's history; objects a Combine used up hang under that Combine as branches."""
    doc = browser.doc
    history = doc.object_history
    obj = history.objects[oid]
    children = history.children(oid)
    label = obj.name
    parent = QTreeWidgetItem(group, [label, ''])
    parent.setData(0, ROLE, ('object', oid))
    parent.setFlags(parent.flags() | Qt.ItemFlag.ItemIsEditable)
    parent.setExpanded(True)
    linked = bool(obj.feature_ids) and features[obj.feature_ids[0]].feature_type == 'branch'
    font = parent.font(0)
    font.setBold(oid == history.active_id)
    font.setItalic(linked)                           # a linked copy reads in italic: object, its step and its body
    parent.setFont(0, font)
    parent.setToolTip(0, 'Active object' if oid == history.active_id else 'Click to activate this object')
    thumbnails = getattr(browser, 'thumbnails', None)
    if thumbnails and thumbnails.icon(oid):
        parent.setIcon(0, thumbnails.icon(oid))      # the last picture; a newer one replaces it in idle time
    browser._style_eye(parent, doc.object_visible(oid))
    if obj.origin_feature_id in features:
        link = QTreeWidgetItem(parent, ["🔗 " + features[obj.origin_feature_id].name, ""])
        link.setData(0, ROLE, ("feature_link", obj.origin_feature_id))
    for fid in obj.feature_ids:
        feat = features[fid]
        studio_icon = _feature_studio_icon(feat)
        if studio_icon:
            node = QTreeWidgetItem(parent, [feat.name, ''])
            node.setIcon(0, theme.named_icon(studio_icon, '⚙️', 22))
        else:
            icon = FeatureNodeWidget.feature_emoji(feat)
            node = QTreeWidgetItem(parent, [icon + ' ' + feat.name, ''])
        node.setData(0, ROLE, ('feature', fid))
        node.setData(0, FEATURE_ROLE, fid)
        node.setData(0, HINT_ROLE, _step_hint(feat))
        if feat.feature_type == 'branch':
            _italic(node)
        if feat.feature_type == 'sketch':
            node.setData(0, ROLE, ('sketch', feat.sketch.sketch_id))
            browser._style_eye(node, feat.sketch.visible)
            _add_sketch_rows(node, feat.sketch)
        else:
            node.setFlags(node.flags() | Qt.ItemFlag.ItemIsEditable)
            for key in doc.EDITABLE.get(feat.feature_type, ()):
                value = getattr(feat, key, None)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or key in ('profile_idx', 'segments'):
                    continue
                formula = feat.exprs.get(key)
                shown = f'{formula} = {value:g}' if formula else f'{value:g}'
                row = QTreeWidgetItem(node, [f'{parameter_label(key)}: {shown} {parameter_unit(key)}'.rstrip(), ''])
                row.setData(0, ROLE, ('parameter', (fid, key)))
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
                row.setToolTip(0, 'Double-click or click the pencil to edit this parameter or expression')
                _pencil(row)
            if feat.feature_type == 'hole':
                for p_idx, pt in enumerate(feat.points):
                    for r_idx, ref in enumerate(pt.get("refs", [])):
                        val = ref.get("dist", 0.0)
                        formula = ref.get("expr")
                        shown = f'{formula} = {val:g}' if formula else f'{val:g}'
                        lbl = f'Hole {p_idx + 1} distance {r_idx + 1}' if len(feat.points) > 1 else f'Distance to edge {r_idx + 1}'
                        row = QTreeWidgetItem(node, [f'{lbl}: {shown} mm', ''])
                        row.setData(0, ROLE, ('hole_dim', (fid, p_idx, r_idx)))
                        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
                        row.setToolTip(0, 'Double-click or click the pencil to edit this distance')
                        _pencil(row)
        if feat.error:
            node.setForeground(0, QColor('#e06c75'))
            node.setToolTip(0, feat.error)
        if feat.suppressed or fid in excluded:
            node.setForeground(0, QColor('#858585'))
            node.setToolTip(0, 'Suppressed' if feat.suppressed else 'After history marker / blocked by dependency')
        branches = children.get(fid, [])
        for child in branches:
            _add_object(browser, node, child, features, excluded)
        for dep in history.dependencies.get(fid, []):
            if history.owners.get(dep) not in (oid, *branches) and dep in features:
                link = QTreeWidgetItem(node, ['🔗 ' + features[dep].name, ''])
                link.setData(0, ROLE, ('feature_link', dep))
        if history.markers.get(oid, object()) == fid:
            QTreeWidgetItem(parent, ['● History marker — later steps paused', ''])
    # Current geometry stays separately selectable for export and body tools.
    for bid in obj.body_ids:
        body = doc.bodies.get(bid)
        if body is None:
            continue
        icon = '💎 ' if getattr(body, 'brep', None) is not None else '🧊 '     # 💎 = exact B-rep body (experimental)
        item = QTreeWidgetItem(parent, [icon + _body_label(body, label, len(obj.body_ids), obj.body_ids.index(bid) + 1), ''])
        item.setData(0, ROLE, ('body', bid))
        tips = []
        if icon.startswith('💎'):
            tips.append('B-rep body: exact OpenCascade shape (Settings > B-rep bodies)')
        parent_bid = (getattr(doc, 'print_parts', {}) or {}).get(bid)
        if parent_bid and parent_bid in doc.bodies:
            tips.append(f"3MF part of: {doc.bodies[parent_bid].name}")
        else:
            child_names = [doc.bodies[c].name for c, p in (getattr(doc, 'print_parts', {}) or {}).items() if p == bid and c in doc.bodies]
            if child_names:
                tips.append("3MF parts attached: " + ", ".join(child_names))
        if tips:
            item.setToolTip(0, "\n".join(tips))
        if linked:
            _italic(item)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        browser._style_eye(item, body.visible)
        item.setSelected(body.selected)
    if oid not in history.markers:
        end = QTreeWidgetItem(parent, ['● End of history', ''])
        end.setData(0, ROLE, ('history_end', oid))


def find_feature(browser, feature_id):
    for item, _ in browser._walk():
        if item.data(0, FEATURE_ROLE) == feature_id:
            parent = item.parent()
            while parent:
                parent.setExpanded(True)
                parent = parent.parent()
            browser.tree.setCurrentItem(item)
            browser.tree.scrollToItem(item)
            return True
    return False


def edit_parameter(browser, kind, item_id):
    """Open the value editor of a parameter/dimension row. Done on the next event-loop turn and looked up again by
    its id: the click that asked for it may still be finishing (or have rebuilt the tree), which closed an editor
    opened straight away."""
    from PySide6.QtCore import QTimer

    def open_editor():
        try:
            tree = browser.tree
            if tree is None or tree.state() == tree.State.EditingState:
                return
        except RuntimeError:
            return
        for item, _ in browser._walk():
            if item.data(0, ROLE) == (kind, item_id):
                tree.setCurrentItem(item)
                tree.scrollToItem(item)
                tree.editItem(item, 0)
                return
    QTimer.singleShot(0, open_editor)


def favorite_row(doc, ref):
    """(label, editor text) of a starred value, or None when what it points at is gone. The label is
    "<step or sketch> · <value name>: <value>" so the editor can start after the ': '."""
    kind, a, b = ref
    if kind == 'parameter':
        pos = doc.object_history.index(doc, a)
        if pos is None:
            return None
        feat = doc.timeline.features[pos]
        value = getattr(feat, b, None)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        formula = feat.exprs.get(b)
        shown = f'{formula} = {value:g}' if formula else f'{value:g}'
        return f'{feat.name} · {parameter_label(b)}: {shown} {parameter_unit(b)}'.rstrip(), formula or str(value)
    sketch = doc.sketches.get(a)
    if sketch is None:
        return None
    if kind == 'dimension':
        dim = next((d for d in sketch.dimensions if d.dim_id == b), None)
        if dim is None or dim.is_reference:
            return None
        unit = '°' if dim.dim_type == 'ANGLE' else 'mm'
        return f'{sketch.name} · {dim.name or dim.dim_type}: {dim.expr or f"{dim.value:g}"} {unit}', dim.expr or str(dim.value)
    from omacad.model.sketch import SketchText
    ent = next((e for e in sketch.entities if e.entity_id == b), None)
    if not isinstance(ent, SketchText):
        return None
    return f'{sketch.name} · Text: {ent.text}', ent.text


def add_favorites(browser, root):
    """⭐ Favorites: the starred values in their named groups, editable right here (Björn #110)."""
    doc = browser.doc
    if not doc.favorites:
        return
    top = QTreeWidgetItem(root, ['⭐ Favorites', ''])
    top.setData(0, ROLE, ('favorites', ''))
    top.setExpanded(True)
    for group in doc.favorites:
        node = QTreeWidgetItem(top, [group['name'], ''])
        node.setData(0, ROLE, ('fav_group', group['name']))
        node.setFlags(node.flags() | Qt.ItemFlag.ItemIsEditable)
        node.setExpanded(True)
        for ref in group['items']:
            row_text = favorite_row(doc, ref)
            if row_text is None:
                row = QTreeWidgetItem(node, ['(gone) ' + ' '.join(map(str, ref[1:])), ''])
                row.setData(0, ROLE, ('fav_gone', tuple(ref)))
                row.setForeground(0, QColor('#858585'))
                continue
            row = QTreeWidgetItem(node, [row_text[0], ''])
            row.setData(0, ROLE, ('fav', tuple(ref)))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
            row.setToolTip(0, 'Double-click or click the pencil to change it')
            _pencil(row)
