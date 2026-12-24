from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from omacad.io.exporter import Exporter
from omacad.model.document import Document


def test_export_all_to_3mf_writes_separate_named_objects_and_roundtrips(tmp_path: Path):
    doc = Document()
    b1 = doc.add_box(10.0, 10.0, 4.0, name="Namnbricka")
    b2 = doc.add_box(4.0, 4.0, 0.4, name="Text")
    hidden = doc.add_box(5.0, 5.0, 5.0, name="HiddenBody")
    hidden.visible = False

    out = tmp_path / "markers.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out)) is True
    assert zipfile.is_zipfile(out)

    with zipfile.ZipFile(out, "r") as zf:
        tree = ET.fromstring(zf.read("3D/3dmodel.model"))
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    objs = tree.findall(".//m:object", ns)
    items = tree.findall(".//m:build/m:item", ns)
    assert [o.attrib["name"] for o in objs] == ["Namnbricka", "Text"]
    assert len(items) == 2

    doc2 = Document()
    imported = Exporter.import_3mf(str(out), doc2)
    assert [b.name for b in imported] == ["Namnbricka", "Text"]
    assert abs(imported[0].manifold.volume() - b1.manifold.volume()) < 1e-3
    assert abs(imported[1].manifold.volume() - b2.manifold.volume()) < 1e-3


def test_body_with_print_parts_exports_as_one_object_with_named_parts_and_filament_slots(tmp_path: Path):
    """A yellow inlay (part_of the black film) must load in Bambu Studio as one object with two parts:
    a component object in 3dmodel.model plus part names and filament slots in Metadata/model_settings.config."""
    import manifold3d as m3d
    from omacad.scripting.api import ScriptContext

    doc = Document()
    ctx = ScriptContext(doc, name="Lykta")
    film = ctx.solid(m3d.Manifold.cube((20, 10, 1)) - m3d.Manifold.cube((4, 4, 1)).translate((8, 3, 0)),
                     "Lykta film", color=(0.08, 0.08, 0.08))
    ctx.solid(m3d.Manifold.cube((4, 4, 1)).translate((8, 3, 0)), "Lykta gul", part_of=film, color=(1, 0.8, 0.03))
    ctx.solid(m3d.Manifold.cube((5, 5, 5)).translate((40, 0, 0)), "Lykta botten")
    gul_id = next(b.body_id for b in doc.bodies.values() if b.name == "Lykta gul")
    assert doc.print_parts == {gul_id: film.id}
    assert doc.body_colors[gul_id][:3] == [1.0, 0.8, 0.03]

    out = tmp_path / "lykta.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out), slots=True) is True
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(out) as zf:
        model = ET.fromstring(zf.read("3D/3dmodel.model"))
        cfg = ET.fromstring(zf.read("Metadata/model_settings.config"))
    objs = {o.attrib["id"]: o for o in model.findall(".//m:object", ns)}
    items = [i.attrib["objectid"] for i in model.findall(".//m:build/m:item", ns)]
    assert len(items) == 2                                    # film+gul as one object, botten on its own
    assembly = objs[items[0]]
    comps = [c.attrib["objectid"] for c in assembly.findall(".//m:component", ns)]
    assert assembly.attrib["name"] == "Lykta film"
    assert [objs[c].attrib["name"] for c in comps] == ["Lykta film", "Lykta gul"]
    (obj,) = cfg.findall("object")
    assert obj.attrib["id"] == items[0]
    parts = [(p.attrib["id"], {m.attrib["key"]: m.attrib["value"] for m in p.findall("metadata")})
             for p in obj.findall("part")]
    assert parts == [(comps[0], {"name": "Lykta film", "extruder": "1"}),
                     (comps[1], {"name": "Lykta gul", "extruder": "2"})]

    # the link survives saving; re-importing gives the two meshes back as bodies
    data = Exporter.document_to_dict(doc)
    assert data["print_parts"] == {gul_id: film.id}
    doc2 = Document()
    Exporter.apply_dict(doc2, data)
    assert doc2.print_parts == {gul_id: film.id}
    names = [b.name for b in Exporter.import_3mf(str(out), Document())]
    assert names == ["Lykta film", "Lykta gul", "Lykta botten"]


def test_part_whose_main_body_is_hidden_exports_as_its_own_object(tmp_path: Path):
    doc = Document()
    a = doc.add_box(10.0, 10.0, 1.0, name="Film")
    b = doc.add_box(2.0, 2.0, 1.0, name="Gul")
    doc.print_parts[b.body_id] = a.body_id
    a.visible = False
    out = tmp_path / "part.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out)) is True
    with zipfile.ZipFile(out) as zf:
        assert "Metadata/model_settings.config" not in zf.namelist()
        model = ET.fromstring(zf.read("3D/3dmodel.model"))
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    assert [o.attrib["name"] for o in model.findall(".//m:object", ns)] == ["Gul"]


def test_filament_slots_follow_colour_across_objects(tmp_path: Path):
    """Two film pieces: the first has a yellow and a white part, the second only white. White must get the same
    slot on both (slot order would put it on the yellow filament on the second piece)."""
    import manifold3d as m3d
    from omacad.scripting.api import ScriptContext

    doc = Document()
    ctx = ScriptContext(doc, name="L")
    black, yellow, white = (0.08, 0.08, 0.08), (1, 0.8, 0.03), (0.96, 0.96, 0.94)
    f1 = ctx.solid(m3d.Manifold.cube((10, 10, 1)), "film 1", color=black)
    ctx.solid(m3d.Manifold.cube((2, 2, 1)).translate((10, 0, 0)), "gul 1", part_of=f1, color=yellow)
    ctx.solid(m3d.Manifold.cube((2, 2, 1)).translate((10, 4, 0)), "vit 1", part_of=f1, color=white)
    f2 = ctx.solid(m3d.Manifold.cube((10, 10, 1)).translate((30, 0, 0)), "film 2", color=black)
    ctx.solid(m3d.Manifold.cube((2, 2, 1)).translate((40, 0, 0)), "vit 2", part_of=f2, color=white)

    out = tmp_path / "slots.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out), slots=True) is True
    with zipfile.ZipFile(out) as zf:
        cfg = ET.fromstring(zf.read("Metadata/model_settings.config"))
    slots = {}
    for p in cfg.iter("part"):
        meta = {m.attrib["key"]: m.attrib["value"] for m in p.findall("metadata")}
        slots[meta["name"]] = meta["extruder"]
    assert slots == {"film 1": "1", "gul 1": "2", "vit 1": "3", "film 2": "1", "vit 2": "3"}


def colours_in(path):
    """{mesh name: colour} from the standard base materials of a 3MF file."""
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(path) as zf:
        model = ET.fromstring(zf.read("3D/3dmodel.model"))
    ids = [e.attrib["id"] for e in model.find("m:resources", ns)]
    assert len(ids) == len(set(ids))
    groups = {g.attrib["id"]: [b.attrib["displaycolor"] for b in g] for g in model.findall(".//m:basematerials", ns)}
    return {o.attrib["name"]: groups[o.attrib["pid"]][int(o.attrib["pindex"])]
            for o in model.findall(".//m:object", ns) if "pid" in o.attrib}, list(groups.values())


def test_body_colours_follow_into_the_file(tmp_path: Path):
    import manifold3d as m3d
    from omacad.scripting.api import ScriptContext

    doc = Document()
    ctx = ScriptContext(doc, name="L")
    cube = m3d.Manifold.cube((5, 5, 1))
    ctx.solid(cube.translate((40, 0, 0)), "plain")
    ctx.solid(cube.translate((20, 0, 0)), "gold alone", color=(0.83, 0.66, 0.22))
    card = ctx.solid(cube, "card", color=(1, 1, 1))
    ctx.solid(cube.translate((5, 0, 0)), "text", part_of=card, color=(0.83, 0.66, 0.22))
    out = tmp_path / "colours.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out)) is True
    default = "#" + "".join(f"{round(255 * c):02X}" for c in doc.DEFAULT_BODY_COLOR[:3])
    colours, groups = colours_in(out)
    assert colours == {"card": "#FFFFFF", "text": "#D4A838", "gold alone": "#D4A838", "plain": default}
    assert groups == [["#FFFFFF", "#D4A838", default]]                # in the order of the filament slots
    assert len(Exporter.import_3mf(str(out), Document())) == 4        # our own import still reads it
    # Bambu Studio 2.9 ignores the colours of a file that also has the slot list; the slot list is there on request
    with zipfile.ZipFile(out) as zf:
        assert "Metadata/model_settings.config" not in zf.namelist()
    assert Exporter.export_all_to_3mf(doc, str(out), slots=True) is True
    assert colours_in(out) == ({}, [])
    with zipfile.ZipFile(out) as zf:
        assert "Metadata/model_settings.config" in zf.namelist()


def test_a_model_without_colours_gets_no_materials(tmp_path: Path):
    doc = Document()
    doc.add_box(10.0, 10.0, 1.0, name="Film")
    out = tmp_path / "plain.3mf"
    assert Exporter.export_all_to_3mf(doc, str(out)) is True
    assert colours_in(out) == ({}, [])


def test_export_bodies_to_3mf_keeps_dekor_panels_fused_to_backing_and_matches_single_part_filament(tmp_path: Path):
    """Exporting only the black 'dekor' brick panels (and standalone black arch) must pull in their mortar backing
    bodies as multi-part 3MF objects so detached bricks stay attached on their backing, and assign the standalone
    black arch the same filament slot as the black brick parts."""
    import manifold3d as m3d
    from omacad.scripting.api import ScriptContext

    doc = Document()
    ctx = ScriptContext(doc, name="Freyr spis")
    stone, mortar, black = (0.93, 0.91, 0.86), (0.72, 0.71, 0.68), (0.14, 0.14, 0.16)
    ctx.solid(m3d.Manifold.cube((100, 80, 16)), "Freyr spis sockel", color=stone)
    hood = ctx.solid(m3d.Manifold.cube((60, 10, 40)), "Freyr spis eldstadsvalv", color=black)
    back = ctx.solid(m3d.Manifold.cube((60, 60, 3.9)).translate((0, 20, 0)), "Freyr spis eldstad vänster sidokind", color=mortar)
    # Two disconnected brick islands sitting on top of the mortar backing at z=3.9..4.5
    bricks = (
        m3d.Manifold.cube((14, 6, 0.6)).translate((4, 24, 3.9))
        + m3d.Manifold.cube((14, 6, 0.6)).translate((24, 24, 3.9))
    )
    dekor = ctx.solid(bricks, "Freyr spis eldstad vänster sidokind dekor", part_of=back, color=black)

    # User selects only the black bodies (the arch and the dekor bricks, NOT the mortar backing or stone plinth):
    out = tmp_path / "paneler.3mf"
    assert Exporter.export_bodies_to_3mf(doc, [hood.id, dekor.id], str(out), slots=True) is True

    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(out) as zf:
        model = ET.fromstring(zf.read("3D/3dmodel.model"))
        cfg = ET.fromstring(zf.read("Metadata/model_settings.config"))

    objs = {o.attrib["id"]: o for o in model.findall(".//m:object", ns)}
    items = [i.attrib["objectid"] for i in model.findall(".//m:build/m:item", ns)]
    # Only 2 build items (eldstadsvalv + sidokind assembly); sockel excluded, mortar backing pulled in automatically!
    assert [objs[i].attrib["name"] for i in items] == [
        "Freyr spis eldstadsvalv",
        "Freyr spis eldstad vänster sidokind",
    ]
    comps = [c.attrib["objectid"] for c in objs[items[1]].findall(".//m:component", ns)]
    assert [objs[c].attrib["name"] for c in comps] == [
        "Freyr spis eldstad vänster sidokind",
        "Freyr spis eldstad vänster sidokind dekor",
    ]

    obj_slots = {}
    part_slots = {}
    for o in cfg.findall("object"):
        om = {m.attrib["key"]: m.attrib["value"] for m in o.findall("metadata")}
        obj_slots[om["name"]] = om["extruder"]
        for p in o.findall("part"):
            pm = {m.attrib["key"]: m.attrib["value"] for m in p.findall("metadata")}
            part_slots[pm["name"]] = pm["extruder"]
    # Mortar is slot 1, black is slot 2 across both the multi-part panel and the standalone black arch!
    assert part_slots == {
        "Freyr spis eldstad vänster sidokind": "1",
        "Freyr spis eldstad vänster sidokind dekor": "2",
    }
    assert obj_slots["Freyr spis eldstadsvalv"] == "2"


def test_set_print_part_attaches_detaches_and_undoes():
    doc = Document()
    backing = doc.add_box(20.0, 20.0, 3.0, name="Bakstycke")
    panel = doc.add_box(18.0, 18.0, 0.6, name="Svart panel")

    assert doc.set_print_part(panel.body_id, backing.body_id) is True
    assert doc.print_parts == {panel.body_id: backing.body_id}
    # Rejects cycles
    assert doc.set_print_part(backing.body_id, panel.body_id) is False

    doc.undo()
    assert doc.print_parts == {}
    doc.redo()
    assert doc.print_parts == {panel.body_id: backing.body_id}

    assert doc.set_print_part(panel.body_id, None) is True
    assert doc.print_parts == {}


def test_browser_context_menu_exports_selected_bodies_as_3mf(monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QMenu
    from omacad.ui import browser as browser_module
    from omacad.ui.browser import BrowserTree
    from omacad.ui.object_browser import ROLE

    QApplication.instance() or QApplication([])
    doc = Document()
    b1 = doc.add_box(10.0, 10.0, 3.0, name="Bakstycke")
    b2 = doc.add_box(8.0, 8.0, 0.6, name="Panel dekor")
    doc.set_print_part(b2.body_id, b1.body_id)
    doc.add_box(5.0, 5.0, 5.0, name="Sockel")

    browser = BrowserTree(doc)
    emitted = []
    browser.export_bodies_3mf.connect(lambda bids: emitted.append(list(bids)))

    captured_menus = []

    class Recorded(QMenu):
        def exec(self, *args):
            captured_menus.append(self)

    monkeypatch.setattr(browser_module, "QMenu", Recorded)
    body_item = next(it for it, _ in browser._walk() if it.data(0, ROLE) == ("body", b2.body_id))
    assert "3MF part of: Bakstycke" in body_item.toolTip(0)
    monkeypatch.setattr(browser.tree, "itemAt", lambda pos: body_item)
    browser.show_context_menu(QPoint(0, 0))
    assert captured_menus
    menu = captured_menus[-1]
    act_3mf = next(a for a in menu.actions() if "Export" in a.text() and "3MF" in a.text())
    act_3mf.trigger()
    assert emitted == [[b2.body_id]]
    assert Exporter.print_part_family_ids(doc, emitted[0]) == [b1.body_id, b2.body_id]

