"""Show 1:1: a token in its real size in the corner of the screen, once the screen is measured with a bank card."""
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omacad.model.document import Document
from omacad.model.game_insert import plan as P
from omacad.ui.insert_planner import InsertPlanner, true_size
from omacad.ui.insert_planner.outline_dialog import OutlineDialog


def token(shape="rect", w=40.0, h=25.0, **values):
    return {**P.new_cell("stack", shape=shape, w=w, h=h), **values}


@pytest.fixture
def screen():
    return (QApplication.instance() or QApplication([])).primaryScreen()


def window(cell, **values):
    dlg = true_size.TrueSizeDialog(cell, **values)
    dlg.resize(1200, 800)
    dlg.refresh()                       # as when it is resized on the screen
    return dlg


def key(dlg, *keys):
    for k in keys:
        QTest.keyClick(dlg.view, k)


def drag(view, start, by):
    at = lambda kind, pos: QMouseEvent(kind, pos, pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mousePressEvent(at(QEvent.Type.MouseButtonPress, start))
    view.mouseMoveEvent(at(QEvent.Type.MouseMove, start + by))
    view.mouseReleaseEvent(at(QEvent.Type.MouseButtonRelease, start + by))


def test_the_card_is_moved_out_from_under_the_frame(screen):
    """The frame can hide the outermost of the picture; the token then comes to the same place."""
    dlg = window(token())
    view, was = dlg.view, dlg.view.card_rect()
    drag(view, was.center(), QPointF(30, -20))
    assert view.card_rect().size() == was.size()                        # only moved
    assert (view.card_rect().left(), view.card_rect().bottom()) == pytest.approx((30, 780))
    drag(view, view.handle().center(), QPointF(12, 5))
    assert view.card_rect().left() == pytest.approx(30) and view.card_rect().width() == pytest.approx(was.width() + 12)
    dlg.btn_fits.click()
    box = view.faces()[0].boundingRect()
    assert (box.left(), box.bottom()) == pytest.approx((30, 780), abs=2)
    again = window(token())
    assert again.view.faces()[0].boundingRect().topLeft() == box.topLeft()
    again.btn_corner.click()
    assert again.view.faces()[0].boundingRect().right() == pytest.approx(1200 - box.left())
    drag(again.view, QPointF(1100, 700), QPointF(5000, 5000))           # not out of the view
    assert again.view.faces()[0].boundingRect().bottomRight() == QPointF(1200, 800)
    for d in (dlg, again):
        d.deleteLater()


def test_the_screen_is_measured_once_with_a_card(screen):
    dlg = window(token())
    assert dlg.view.card and not dlg.btn_fits.isHidden() and dlg.btn_use.isHidden()        # asked for the first time
    was = dlg.view.card_rect()
    assert (was.left(), was.bottom()) == (0, 800) and was.width() / was.height() == pytest.approx(85.60 / 53.98)
    drag(dlg.view, dlg.view.handle().center(), QPointF(85.60 * 6 - was.width(), 0))
    assert dlg.view.card == pytest.approx(6.0) and dlg.view.card_rect().left() == 0
    key(dlg, Qt.Key.Key_Right)
    assert dlg.view.card_rect().width() == pytest.approx(85.70 * 6)
    key(dlg, Qt.Key.Key_Left)
    dlg.btn_fits.click()
    assert true_size.per_mm(screen) == pytest.approx(6.0, rel=1e-4) and dlg.view.card is None
    again = window(token())
    assert again.view.card is None and "not measured" not in again.lbl.text()
    for d in (dlg, again):
        d.deleteLater()


def test_the_token_lies_in_the_corner_in_its_real_size(screen):
    true_size.keep(screen, 6.0)
    dlg = window(token())
    face, hole = dlg.view.faces()
    box = face.boundingRect()
    assert (box.left(), box.bottom(), box.width(), box.height()) == pytest.approx((0, 800, 240, 150))
    assert hole[0].boundingRect().width() == pytest.approx(41 * 6)
    image = dlg.view.grab().toImage()
    green = lambda x, y: image.pixelColor(int(x * image.devicePixelRatio()), int(y * image.devicePixelRatio())).green() < 200
    assert green(1, 798) and green(238, 652) and not green(250, 700) and not green(100, 640)
    dlg.btn_corner.click()
    assert dlg.view.faces()[0].boundingRect().right() == pytest.approx(1200)
    dlg.btn_corner.click()
    assert dlg.view.faces()[0].boundingRect().left() == pytest.approx(0)
    assert not dlg.panel.geometry().intersects(box.toRect()) and dlg.rect().contains(dlg.panel.geometry())
    dlg.deleteLater()


def test_it_fills_the_screen_or_says_that_it_does_not(screen):
    dlg = true_size.TrueSizeDialog(token())
    dlg.show()
    QApplication.processEvents()
    assert dlg.size() == screen.geometry().size() == dlg.view.size() and "does not fill" not in dlg.lbl.text()
    dlg.setWindowState(Qt.WindowState.WindowNoState)
    dlg.resize(700, 500)
    QApplication.processEvents()
    assert "does not fill" in dlg.lbl.text()
    dlg.deleteLater()


def test_the_arrow_keys_change_the_size(screen):
    true_size.keep(screen, 6.0)
    cell = token()
    dlg = window(cell)
    key(dlg, Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Down)
    assert (dlg.cell["w"], dlg.cell["h"]) == (40.2, 24.9) and cell["w"] == 40.0         # not before it is accepted
    assert dlg.view.faces()[0].boundingRect().width() == pytest.approx(40.2 * 6)
    one = window(token("round"))
    key(one, Qt.Key.Key_Up)
    assert one.cell["w"] == 40.1 and one.spn_h.isHidden()
    fixed = window(token("round"), fixed=True)
    key(fixed, Qt.Key.Key_Up)
    assert fixed.cell["w"] == 40.0 and fixed.btn_cancel.isHidden()
    for d in (dlg, one, fixed):
        d.deleteLater()


def test_no_text_is_cut(screen):
    dlg = window(token())
    for _ in range(2):
        dlg.show()
        QApplication.processEvents()
        for w in dlg.panel.children():
            if w.isWidgetType() and w.isVisible():
                need = w.heightForWidth(w.width()) if w.hasHeightForWidth() else w.minimumSizeHint().height()
                assert w.width() >= w.minimumSizeHint().width() and w.height() >= need, w
        dlg.stop_measuring()
    dlg.deleteLater()


def test_the_size_goes_back_to_the_guide_and_the_outline(screen, tmp_path, monkeypatch):
    planner = InsertPlanner(Document(), draft=tmp_path / "draft.json")
    planner.start_page.btn_single.click()
    page, seen = planner.page, []
    page.add("stack")

    def show(_parent, cell, fixed=False):
        seen.append(fixed)
        return {"w": 31.4, "h": cell["h"]}
    monkeypatch.setattr(true_size, "show", show)
    page.btn_true.click()
    assert page.cell["w"] == 31.4 and page.fields["stack"]["w"].value() == 31.4
    dlg = OutlineDialog([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]], 25.0)
    dlg.btn_true.click()
    assert dlg.width_mm() == 31.4 and seen == [False, False]
    planner.timer.stop()
    for w in (planner, dlg):
        w.deleteLater()
