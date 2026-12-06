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
