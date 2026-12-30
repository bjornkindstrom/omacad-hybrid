"""The game insert guide: what is typed ends up in the box beside it, trays can be moved by hand, and nothing is lost."""
import json

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import lookup
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, box_view, guide, start_page, trays_page
from omacad.ui.insert_planner.pictures import PICTURES, TOOLS, Picture


@pytest.fixture
def planner(tmp_path, monkeypatch):
    def no_internet(_url, _token=""):
        raise lookup.LookupFailed("No contact")
    monkeypatch.setattr(lookup, "fetch", no_internet)
    monkeypatch.setattr(guide, "PICTURES_DIR", tmp_path / "pictures")
    QApplication.instance() or QApplication([])
    w = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    yield w
    w.timer.stop()
    w.deleteLater()


def wrong(planner):
    return [c for c in planner.found if c.level != "note"]


def page_of(planner, kind):
    """The page of this kind; for contents the one with the trays, or with the tray that is open."""
    folded = {guide.PlayersPage: 0, guide.BoardsPage: 1}
    index = next(i for i, p in enumerate(planner.pages) if isinstance(p, guide.BoxPage if kind in folded else kind))
    planner.go(index)
    page = planner.pages[index]
    if kind in folded:
        page.sections[folded[kind]].open(True)
        return page.sections[folded[kind]].page
    return page


def open_tray(planner, name):
    """The page with this tray opened."""
    page = page_of(planner, trays_page.TraysPage)
    page.open(next(t["id"] for t in page.trays() if t["name"] == name))
    return page


def test_measured_things_become_trays(planner):
    page = page_of(planner, guide.BoxPage)
    for spin, v in zip(page.spn, (250, 180, 60)):
        spin.setValue(v)
    assert planner.plan["box"] == [250, 180, 60]
    cards = page_of(planner, guide.CardsPage)
    cards.add("cards")
    f = cards.fields["cards"]
    f["count"].setValue(40)
    f["size"].setCurrentIndex(0)
    cards._size_chosen()
    f["sleeve"].setCurrentText("Premium")
    planner.next()                                                  # done with that tray
    tokens = page_of(planner, guide.TokensPage)
    tokens.add("loose")
    f = tokens.fields["loose"]
    f["unit"].setCurrentText("ml")
    tokens._unit_chosen()
    f["dl"].setValue(75)
    planner.refresh()
    cells = [c for t in planner.plan["trays"] for c in t["cells"]]
    assert (cells[0]["w"], cells[0]["h"], cells[0]["count"], cells[0]["sleeve"]) == (44.0, 68.0, 40, "Premium")
    assert cells[1]["dl"] == pytest.approx(0.75)
    assert planner.placed and not wrong(planner)
    assert planner.chk_only.isChecked() and {b.name for b in planner.view.doc.bodies.values()} == {"Tokens", "Contents"}       # the tokens' tray alone, and what is in it
    page_of(planner, guide.BoxPage)
    assert not planner.chk_only.isChecked() and planner.chk_lids.isChecked()
    assert len(planner.view.doc.bodies) > len(planner.parts)        # the box, the trays and their contents
    assert "Everything fits" in planner.lbl_status.text()


def test_picture_follows_the_field(planner):
    planner.replace_plan(P.el_dorado())
    page = open_tray(planner, "Player")
    spin = page.fields["cards"]["pile50"]
    QApplication.sendEvent(spin, QFocusEvent(QEvent.Type.FocusIn))
    assert (page.picture.name, page.picture.active) == ("cards", "pile50")
    assert page.picture.values["count"] == 8


def test_every_picture_draws(planner):
    for name in PICTURES:
        pic = Picture(name)
        pic.resize(380, 210)
        blank = pic.grab().toImage()
        assert len({blank.pixel(x, y) for x in range(0, 380, 7) for y in range(0, 210, 7)}) > 3, name
    for name in TOOLS:
        assert not Picture(name, tool=True).grab().isNull()
    assert {t[0] for t in start_page.TOOLS} == set(TOOLS)


def test_contents_can_share_a_tray_and_part_again(planner):
    planner.replace_plan(P.el_dorado())
    page = open_tray(planner, "Board")
    page.lst.setCurrentRow(1)                                       # the blockades, in one tray with the caves
    assert page.entry[1]["name"] == "Blockades"
    sizes = lambda: [len(t["cells"]) for t in planner.plan["trays"] if not t["spacer"]]
    page.cmb_tray.setCurrentIndex(0)
    page.move_to_tray()
    planner.refresh()
    assert sizes() == [2, 1, 1, 1] and page.entry[1]["name"] == "Blockades"
    page.cmb_tray.setCurrentIndex(page.cmb_tray.findData("t2"))     # with the market
    page.move_to_tray()
    planner.refresh()
    assert sizes() == [2, 2, 1] and page.entry[1]["name"] == "Blockades"


def test_dragging_moves_a_tray_and_stops_the_automatic(planner):
    planner.replace_plan(P.el_dorado())
    m = planner.map
    m.resize(500, 500)
    a = next(a for a in planner.placed if a.label == "Market")
    before = dict(a.place)
    start = m.rect(a).center().toPoint()
    QTest.mousePress(m, Qt.MouseButton.LeftButton, pos=start)
    m.drag_to("", before, 0.0, 40.0, 0.0)
    QTest.mouseRelease(m, Qt.MouseButton.LeftButton, pos=start + QPoint(0, -20))
    assert planner.plan["places"][a.index]["y"] == pytest.approx(before["y"] + 40)
    assert not planner.auto and not planner.chk_auto.isChecked()
    assert any("overlap" in c.text for c in planner.found)
    planner.undo()
    assert planner.plan["places"][a.index]["y"] == before["y"]
    assert planner.auto and not wrong(planner)
    planner.redo()
    assert planner.plan["places"][a.index]["y"] == pytest.approx(before["y"] + 40)


def test_edges_snap_with_the_gap(planner):
    planner.replace_plan(P.el_dorado())
    m = planner.map
    a = next(a for a in planner.placed if a.label == "Market")
    m.set_current(a.index)
    before = dict(a.place)
    m.drag_to("", before, 2.0, 1.5, 5.0)
    assert (a.place["x"], a.place["y"]) == (before["x"], before["y"])


def test_what_was_typed_is_there_next_time(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    page_of(planner, guide.BoardsPage).spn_top.setValue(20)
    planner.reject()                                                # closed at once, before the pause is over
    again = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    assert again.plan["top"] == 20 and again.plan["name"] == "The Quest for El Dorado"
    (tmp_path / "draft.json").write_text('{"trays": 7')
    assert InsertPlanner(Document(), draft=tmp_path / "draft.json").plan == {**P.default_plan(), "auto": True, "bed": [256.0] * 3, "split": True}


def test_into_the_model_and_changed_there(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    planner.put_in_model("box")
    doc = planner.doc
    gid, count = planner.group_id, len(doc.bodies)
    edit = InsertPlanner(doc, None, gid, draft=tmp_path / "draft.json")
    assert edit.current() == ("model", gid) and json.dumps(edit.plan) == json.dumps(doc.game_insert_plan(gid))
    edit.plan["trays"][0]["lid"] = False
    edit.put_in_model("box")
    assert len(doc.object_groups) == 1 and len(doc.bodies) == count - 4


def test_export_names_work_on_windows(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    planner.plan["name"] = 'Catan: 5/6 players?'
    files = planner.export_to(tmp_path)
    assert files and all(p.name.startswith("Catan 5 6 players plate") for p in tmp_path.glob("*.3mf"))


def test_no_text_is_cut_off(planner):
    planner.replace_plan(P.el_dorado())
    planner.show()
    from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton
    for i, page in enumerate(planner.pages):
        planner.go(i)
        QApplication.processEvents()
        for w in page.findChildren(QPushButton) + page.findChildren(QCheckBox) + page.findChildren(QComboBox):
            if w.isVisible():
                assert w.width() + 1 >= min(w.minimumSizeHint().width(), 400), (page.title, w)
        assert page.width() <= planner.stack.currentWidget().viewport().width() + 1, page.title


def test_a_compartment_is_dragged_to_another_tray(planner):
    planner.resize(1300, 900)
    planner.replace_plan(P.el_dorado())
    planner.go(planner.pages.index(planner.designer))
    b = planner.board
    b.resize(800, 420)
    assert planner.below.currentWidget() is b and len(b.sheets) == 3
    at = {}
    for s in b.sheets:
        for key, r in b.cells(s).items():
            at[s.tray["cells"][P_index(s.tray, key)]["name"]] = r
    start, to = at["Blockades"].center().toPoint(), at["Expedition cards"]
    end = QPoint(int(to.center().x()), int(to.top() + 4))
    QTest.mousePress(b, Qt.MouseButton.LeftButton, pos=start)
    assert planner.designer.box_cell.title().endswith("Blockades")
    drag(b, end)
    assert b._drop[2] == "back" and not b.grab().isNull()
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton, pos=end)
    market = next(t for t in planner.plan["trays"] if t["name"] == "Market")
    assert [c["name"] for c in market["cells"]] == ["Expedition cards", "Blockades"] and market["layout"]["dir"] == "y"
    assert planner.auto and "⛔" not in planner.lbl_status.text() and planner.designer.box_cell.title().endswith("Blockades")
    planner.undo()
    assert [len(t["cells"]) for t in planner.plan["trays"] if not t["spacer"]] == [2, 1, 2]


def wait_for(done, ms=3000):
    for _ in range(ms // 20):
        if done():
            return
        QTest.qWait(20)


def P_index(tray, key):
    from omacad.model.game_insert import design
    return design.index_of(tray, key)


def drag(widget, to):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, QPointF(to), widget.mapToGlobal(QPointF(to)), Qt.MouseButton.NoButton,
                                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def test_walls_and_sides_are_pulled(planner):
    planner.replace_plan(P.el_dorado())
    planner.go(planner.pages.index(planner.designer))
    b = planner.board
    b.resize(800, 420)
    s = b.sheets[0]
    side = QPoint(int(s.rect.right()), int(s.rect.center().y()))
    QTest.mousePress(b, Qt.MouseButton.LeftButton, pos=side)
    drag(b, side + QPoint(60, 0))
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton, pos=side + QPoint(60, 0))
    least = planner.plan["trays"][0]["least"]
    assert least[0] > 110 and least[1] == 0 and all(p["w"] >= least[0] - 0.1 for p in planner.plan["places"] if p["tray"] == "t1")
    s = b.sheets[0]
    w = s.rooms.walls[0]
    wall = b.to_px(s, w.x0, w.y0, w.x1, w.y1).center().toPoint()
    QTest.mousePress(b, Qt.MouseButton.LeftButton, pos=wall)
    drag(b, wall + QPoint(12, 0))
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton, pos=wall + QPoint(12, 0))
    assert planner.plan["trays"][0]["layout"]["share"][0] > 1


def test_fields_of_the_designer(planner):
    planner.replace_plan(P.el_dorado())
    planner.go(planner.pages.index(planner.designer))
    d, b = planner.designer, planner.board
    b.select("t3", "#0")
    planner.board_chosen("t3", "#0")
    d.cmb_reach.setCurrentIndex(d.cmb_reach.findData("left"))
    d.cmb_reach.activated.emit(d.cmb_reach.currentIndex())
    d.txt_label.setText("Board")
    d.txt_label.textEdited.emit("Board")
    planner.refresh()
    t = planner.plan["trays"][2]
    assert t["cells"][0]["reach"] == "left" and t["label"] == "Board" and d.cmb_reach.currentData() == "left"
    d.btn_split.click()
    assert len(planner.plan["trays"][2]["cells"]) == 3 and d.box_cell.title().endswith("Cave tokens 2")
    d.chk_bag.setChecked(True)
    planner.refresh()
    assert not any(a.tray["id"] == "t3" for a in planner.placed)
    planner.go(len(planner.pages) - 1)
    assert "bags" in planner.finish.lbl_weight.text()


def test_the_kind_of_lid_is_chosen(planner):
    planner.replace_plan(P.el_dorado())
    planner.go(len(planner.pages) - 1)
    combo = planner.finish.cmb_lids
    assert combo.currentData() == planner.plan["lids"] == "slide"
    combo.setCurrentIndex(1)
    combo.activated.emit(1)
    planner.refresh()
    assert planner.plan["lids"] == "press" and not wrong(planner)


def test_ways_to_make_it_fit(planner):
    plan = P.el_dorado()
    plan["top"] = 44.0
    planner.replace_plan(plan)
    assert not planner.btn_ways.isHidden()
    menu = planner.ways_menu()
    assert menu.actions()
    menu.actions()[0].trigger()
    assert planner.btn_ways.isHidden() and "⛔" not in planner.lbl_status.text()


def test_the_game_is_looked_up_by_name(planner, monkeypatch):
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QPixmap
    pix, buffer = QPixmap(40, 30), QBuffer()
    pix.fill(Qt.GlobalColor.red)
    pix.save(buffer, "PNG")
    asked = []
    game = lookup.Game("Azul", "2017 board game", "BoardGameGeek", 4, (260.0, 260.0, 70.0), "https://x/y.png")
    monkeypatch.setattr(lookup, "search", lambda name, token="": asked.append(name) or [game])
    monkeypatch.setattr(lookup, "picture", lambda g: (bytes(buffer.data()), "A. Person, CC BY"))
    page = page_of(planner, guide.BoxPage)
    page.txt_name.setText("azul")
    before = dict(planner.plan)
    QTest.keyClick(page.txt_name, Qt.Key.Key_Return)
    assert planner.page is page                                     # Enter looks up, it does not go on
    wait_for(lambda: bool(page.games), 3000)
    assert asked == ["azul"] and planner.plan["box"] == before["box"]       # nothing is filled in by itself
    page.btn_use.click()
    assert planner.plan["name"] == "Azul" and planner.plan["players"] == 4
    assert planner.plan["box"] == [256.0, 256.0, 68.0] and "measure" in planner.plan["note"]
    wait_for(lambda: bool(planner.plan.get("picture")), 3000)
    assert not page.lbl_picture.isHidden() and "CC BY" in page.lbl_credit.text()
    assert (guide.PICTURES_DIR / planner.plan["picture"]).is_file()


def test_lookup_without_internet_says_so(planner):
    page = page_of(planner, guide.BoxPage)
    page.txt_name.setText("Some game")
    page.look_up()
    wait_for(lambda: "No contact" in page.lbl_found.text(), 3000)
    assert "No contact" in page.lbl_found.text() and page.found_row.isHidden()


def test_piles_of_boards_are_measured_one_by_one(planner):
    planner.replace_plan(P.el_dorado())
    page = page_of(planner, guide.BoardsPage)
    page.add()
    assert planner.plan["boards"][0]["h"] == 28 and page.one.isHidden() and page.picture.name == "board_piles"
    page.spn["h"].setValue(20)
    page.add()
    for key, v in (("w", 120), ("d", 260), ("h", 8)):
        page.spn[key].setValue(v)
    page.add()
    for key, v in (("w", 130), ("d", 200), ("h", 6)):
        page.spn[key].setValue(v)
    for pile in planner.plan["boards"]:
        pile["lies"] = "top"
    page.load()
    planner.refresh()
    assert planner.plan["top"] == 28 and "2 layers" in page.lbl_sum.text()       # the small ones beside each other
    assert planner.view.preview_mesh is not None and len(box_view.on_top(planner.plan, planner.placed)) == 3
    page.spn["w"].setValue(400)
    assert "larger than the box" in page.lbl_sum.text()
    page.spn["w"].setValue(100)
    page.to_tray()
    planner.refresh()
    assert len(planner.plan["boards"]) == 2 and any(t["name"] == "Boards 3" for t in planner.plan["trays"])
    page.remove()
    page.remove()
    assert not planner.plan["boards"] and not page.one.isHidden()


def test_players_may_have_nothing_of_their_own(planner):
    planner.replace_plan(P.el_dorado())
    page = page_of(planner, guide.PlayersPage)
    page.chk_none.setChecked(True)
    planner.refresh()
    assert "nothing" in planner.box_page.sections[0].btn.text() and not any(t["per_player"] for t in planner.plan["trays"])
    cells = {c["name"]: c["count"] for t in planner.plan["trays"] for c in t["cells"]}
    assert cells["Starting cards"] == 32 and cells["Explorers"] == 8
    assert open_tray(planner, "Player").chk_each.isHidden()


def test_a_label_is_typed_in_the_designer(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    planner.go(planner.pages.index(planner.designer))
    d = planner.designer
    planner.board.select("t2", "#0")
    planner.board_chosen("t2", "#0")
    d.txt_cell_tag.setText("Expedition")
    d.txt_cell_tag.textEdited.emit("Expedition")
    planner.refresh()
    assert planner.plan["trays"][1]["cells"][0]["tag"] == "Expedition" and d.txt_cell_tag.text() == "Expedition"
    assert any(p.rides for p in planner.parts) and not planner.board.grab().isNull()
    files = planner.export_to(tmp_path)
    assert len(files) == len(solids_plates(planner))


def solids_plates(planner):
    from omacad.model.game_insert import solids
    return solids.on_plates(planner.parts)


def test_small_trays_or_a_full_box(planner):
    planner.replace_plan(P.el_dorado())
    high = lambda: max(p["h"] for p in planner.plan["places"])
    small = high()
    assert planner.cmb_size.currentData() == 0 and "Free:" in planner.lbl_status.text()
    planner.cmb_size.setCurrentIndex(1)
    planner.size_chosen()
    assert high() > small + 9 and "Everything fits" in planner.lbl_status.text()
    planner.undo()
    assert high() == small and planner.cmb_size.currentIndex() == 0


def test_boards_stay_in_sight_when_trays_are_added(planner):
    """On top of the trays or among them: a pile that was typed is always in the preview."""
    def seen():
        solid = sum(b.name.startswith("Boards") for b in planner.view.doc.bodies.values())
        above = len(box_view.on_top(planner.plan, planner.placed))
        assert (planner.view.preview_mesh is not None) == (above > 0)
        return solid + above
    plan = P.default_plan()
    plan.update(box=[268.0, 268.0, 69.0], top=0.0, players=1)
    plan["boards"] = [{"name": "Map", "w": 0, "d": 0, "h": 12}, {"name": "Strips", "w": 220, "d": 70, "h": 16}]
    planner.replace_plan(plan)
    assert seen() == 2                                      # nothing else in the box yet
    for i in range(4):
        P.new_tray(planner.plan, f"Deck {i}", [P.new_cell("cards", name=str(i), count=60)])
        planner.refresh()
        assert seen() == 2
    planner.chk_filled.setChecked(False)
    assert seen() == 2
    P.new_tray(planner.plan, "Too much", [P.new_cell("cards", name="x", count=5000)])
    planner.refresh()
    assert planner.problem and seen() == 2                  # also when it does not fit
    planner.show()
    QTest.qWait(200)
    from OpenGL.platform import GetCurrentContext
    planner.view.makeCurrent()
    if not GetCurrentContext():
        pytest.skip("the pixels need an OpenGL context that PyOpenGL knows (PYOPENGL_PLATFORM=egl under Xvfb)")
    with_boards = planner.view.grabFramebuffer()
    planner.chk_boards.setChecked(False)
    assert planner.view.preview_mesh is None
    QTest.qWait(100)
    without = planner.view.grabFramebuffer()
    w, h = without.width(), without.height()                # they are really drawn, and large
    spots = [(x, y) for x in range(0, w, 8) for y in range(0, h, 8)]
    assert sum(with_boards.pixel(x, y) != without.pixel(x, y) for x, y in spots) > len(spots) * 0.05


def test_the_bottom_is_chosen(planner):
    planner.replace_plan(P.el_dorado())
    planner.go(len(planner.pages) - 1)
    f = planner.finish
    assert f.cmb_bottom.currentData() and not f.spn_chamfer.isEnabled() and f.spn_open.value() == 100
    f.cmb_bottom.setCurrentIndex(1)
    f.cmb_bottom.activated.emit(1)
    f.spn_chamfer.setValue(0.5)
    f.spn_open.setValue(40)
    planner.refresh()
    assert (planner.plan["chamfer"], planner.plan["open"]) == (0.5, 40) and not wrong(planner)
    planner.replace_plan(json.loads(json.dumps(planner.plan)))
    planner.go(len(planner.pages) - 1)
    assert not f.cmb_bottom.currentData() and (f.spn_chamfer.value(), f.spn_open.value()) == (0.5, 40)
    f.cmb_lids.setCurrentIndex(1)                                   # pressed on: such trays have a small foot of their own
    f.cmb_lids.activated.emit(1)
    assert not f.cmb_bottom.isEnabled() and not f.spn_chamfer.isEnabled()


def test_the_players_choose_their_colours(planner):
    page = page_of(planner, guide.PlayersPage)
    page.spn_players.setValue(8)
    assert [w.currentText() for _l, w in page.colors][:5] == ["Red", "Blue", "Green", "Yellow", "Black"]
    assert not any(w.isHidden() for _l, w in page.colors)
    page.spn_players.setValue(4)
    assert [w.isHidden() for _l, w in page.colors] == [False] * 4 + [True] * 4
    box = page.colors[0][1]
    box.setCurrentText("Yellow")
    box.activated.emit(box.currentIndex())
    assert [w.currentText() for _l, w in page.colors][:4] == ["Yellow", "Blue", "Green", "Red"]
    assert page.picture.values["colors"][0] == P.PLAYER_COLORS["Yellow"]
    kept = json.loads(json.dumps(planner.plan))
    planner.replace_plan(kept)
    assert [w.currentText() for _l, w in page.colors][:4] == ["Yellow", "Blue", "Green", "Red"]
    for n in (1, 8, 12):
        page.spn_players.setValue(n)
        assert not page.picture.grab().isNull()


def test_the_tokens_page_tells_the_air_around_the_piles(planner):
    planner.show_advanced(True)
    page = page_of(planner, guide.TokensPage)
    page.add("stack")
    planner.refresh()
    assert page.lbl_air.isHidden()
    page.add("loose")
    planner.refresh()
    assert not page.lbl_air.isHidden() and " ml" in page.lbl_air.text()
    planner.replace_plan(json.loads(json.dumps(planner.plan)))
    page_of(planner, guide.PlayersPage)
    page.lbl_air.clear()
    page_of(planner, guide.TokensPage)
    assert " ml" in page.lbl_air.text()                     # also when one only turns to the page


def test_the_box_waits_until_a_text_is_written(planner, monkeypatch):
    page = page_of(planner, guide.TokensPage)
    page.add("stack")
    planner.refresh()
    drawn = []
    monkeypatch.setattr(planner, "_show", lambda show=planner._show: (drawn.append(1), show()))
    planner.show()
    name = page.fields["stack"]["name"]
    name.setFocus()
    name.selectAll()
    for letter in "Gold":
        QTest.keyClicks(name, letter)
        QTest.qWait(300)                                    # slower than the pause after a number
    assert name.text() == "Gold" and not drawn and planner.timer.isActive()
    assert page.entry[1]["name"] == "Gold"                  # nothing is lost meanwhile
    QTest.keyClick(name, Qt.Key.Key_Return)
    QTest.qWait(50)
    assert len(drawn) == 1 and not planner.timer.isActive() and name.text() == "Gold"
    QTest.keyClicks(name, "en")
    assert planner.timer.interval() == 1500                 # one who only stops writing gets it too
    page.fields["stack"]["count"].setFocus()
    page.fields["stack"]["count"].setValue(33)
    assert planner.timer.interval() == 250


def test_the_edge_of_a_heap_is_chosen_in_the_guide(planner):
    page = page_of(planner, guide.TokensPage)
    page.add("loose")
    fields, cell = page.fields["loose"], page.entry[1]
    assert "bottom" not in cell and not fields["slope"].isEnabled()
    fields["bottom"].setCurrentIndex(fields["bottom"].findData("chamfer"))
    fields["bottom"].activated.emit(fields["bottom"].currentIndex())
    fields["slope"].setValue(14.0)
    fields["around"].setChecked(True)
    assert (cell["bottom"], cell["slope"], cell["around"]) == ("chamfer", 14.0, True)
    page.load()
    assert fields["bottom"].currentText() == "Chamfer" and fields["slope"].value() == 14.0 and fields["around"].isChecked()
    fields["bottom"].setCurrentIndex(0)
    fields["bottom"].activated.emit(0)
    assert not {"bottom", "slope", "around"} & set(cell) and not fields["around"].isEnabled()


def test_how_tokens_lie_is_chosen_in_the_guide(planner):
    page = page_of(planner, guide.TokensPage)
    page.add("stack")
    box, cell = page.fields["stack"]["standing"], page.entry[1]
    assert "standing" not in cell
    for text, value in (("On edge, in a row", True), ("Flat, in piles", False)):
        box.setCurrentText(text)
        box.activated.emit(box.currentIndex())
        assert cell["standing"] is value
        page.load()
        assert box.currentText() == text
    box.setCurrentIndex(0)
    box.activated.emit(0)
    assert "standing" not in cell


def test_choosing_the_bottom_shows_where_the_edge_is(planner):
    page = page_of(planner, guide.TokensPage)
    page.add("loose")
    fields = page.fields["loose"]
    fields["dl"].setValue(3.0)
    planner.refresh()
    assert planner.chk_filled.isChecked()
    for shape in ("round", "chamfer"):
        planner.view.azimuth = -60.0
        fields["bottom"].setCurrentIndex(fields["bottom"].findData(shape))
        fields["bottom"].activated.emit(fields["bottom"].currentIndex())
        assert page.picture.active == "slope" and page.picture.values["bottom"] == shape and page.picture.values["slides"]
        assert not planner.chk_filled.isChecked()
        planner.refresh()
        a = next(a for a in planner.placed if a.tray is page.entry[0])
        turned = next(p for p in planner.parts if p.place == a.index).turned
        off = (planner.view.azimuth - (0.0 if turned else -90.0) + 180.0) % 360.0 - 180.0        # over the wall across from the edge
        assert abs(off) <= 30.0
        page.picture.grab()
    page_of(planner, guide.BoxPage)
    planner.refresh()
    assert planner.chk_filled.isChecked()                           # as it was before


def test_trays_can_take_half_or_a_third_of_the_height(planner):
    plan = P.default_plan()
    P.new_tray(plan, "Tokens", [P.new_cell("stack", name="Tokens", shape="hex", w=56.0)])
    planner.replace_plan(plan)
    high = lambda: next(p["h"] for p in planner.plan["places"] if p["tray"] == "t1")
    for share, text in ((2, "1/2"), (3, "1/3"), (1, "the box")):
        planner.cmb_size.setCurrentIndex(planner.cmb_size.findData(share))
        planner.size_chosen()
        assert high() == pytest.approx(49.5 / share, abs=0.011) and text in planner.cmb_size.currentText()
    planner.undo()
    assert planner.cmb_size.currentData() == 3 and high() == pytest.approx(16.5, abs=0.011)


def test_advanced_settings_are_hidden_until_asked_for_or_changed(planner, tmp_path):
    planner.replace_plan(P.el_dorado())
    page = open_tray(planner, "Player")
    f = page.fields["cards"]
    hidden = lambda *keys: [f[k].isHidden() for k in keys]
    assert planner.btn_advanced.text() == "Show advanced settings"
    assert hidden("count", "size", "sleeve") == [False] * 3 and hidden("w", "h", "pile50", "piles", "standing") == [True] * 5
    f["size"].setCurrentIndex(f["size"].findText("Other size"))
    f["w"].setValue(50.0)                                           # a size that is not in the list is typed
    assert hidden("w", "h") == [False] * 2
    planner.btn_advanced.click()
    assert planner.btn_advanced.text() == "Hide advanced settings" and not any(hidden("pile50", "piles", "standing"))
    f["piles"].setValue(2)
    f["pile50"].setValue(30.0)
    f["pile50"].setValue(0.0)
    planner.btn_advanced.click()
    assert hidden("pile50", "piles", "standing") == [True, False, True]     # what was changed is still there
    page = open_tray(planner, "Market")
    assert hidden("piles") == [True]                                # not so for the other deck
    finish = page_of(planner, guide.FinishPage)
    assert finish.spn["wall"].isHidden() and not finish.printer.isHidden() and not finish.btn_put.isHidden()
    planner.show_advanced(True)
    finish.spn["wall"].setValue(2.0)
    again = InsertPlanner(Document(), draft=tmp_path / "other.json")
    assert again.advanced                                           # remembered
    again.deleteLater()
    planner.show_advanced(False)
    assert not finish.spn["wall"].isHidden() and finish.spn["floor"].isHidden() and planner.plan["wall"] == 2.0


def test_trays_are_designed_with_the_advanced_settings(planner):
    planner.replace_plan(P.el_dorado())
    n = planner.pages.index(planner.designer)
    assert n not in planner.steps() and planner.cmb_step.count() == 4      # nor the page for a single tray
    page_of(planner, trays_page.TraysPage)
    planner.next()
    assert isinstance(planner.page, guide.FinishPage) and not planner.btn_next.isEnabled()
    planner.back()
    planner.show_advanced(True)
    planner.next()
    assert planner.page is planner.designer and planner.cmb_step.currentText().startswith("4 of 5")
    planner.show_advanced(False)
    assert isinstance(planner.page, guide.FinishPage) and n not in planner.steps()
    planner.plan["trays"][0]["label"] = "ME"
    assert n in planner.steps()                                     # a changed design can be found again
    assert planner.chk_auto.isHidden()
    planner.moved_by_hand()
    assert not planner.chk_auto.isHidden()                          # the way back


def test_a_heap_is_measured_in_a_jug_or_a_box(planner):
    page = page_of(planner, guide.TokensPage)
    assert page.forms["loose"].isHidden() and page.forms["stack"].isHidden() and page.btn_remove.isHidden()     # nothing to fill in yet
    page.add("loose")
    f = page.fields["loose"]
    assert not page.forms["loose"].isHidden() and not f["dl"].isHidden() and f["heap0"].isHidden() and f["bottom"].isHidden()
    f["no_jug"].setChecked(True)
    assert f["dl"].isHidden() and f["unit"].isHidden() and not f["heap0"].isHidden()
    for i, v in enumerate((100.0, 50.0, 20.0)):
        f[f"heap{i}"].setValue(v)
    assert page.entry[1]["heap"] == [100.0, 50.0, 20.0]
    page.load()
    assert f["no_jug"].isChecked()
    f["no_jug"].setChecked(False)
    assert page.entry[1]["heap"] == [0.0] * 3 and not f["dl"].isHidden()
