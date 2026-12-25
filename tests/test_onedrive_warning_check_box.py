"""The OneDrive warning's check box lives as long as its box (#718).

The startup warning for a data folder in OneDrive
(MainWindow._maybe_warn_onedrive_data_dir) is a QMessageBox with a "Don't warn
me again" check box. Qt's box keeps only a plain pointer to the check box that
setCheckBox gives it, and PyQt6's setCheckBox leaves the check box with
Python. Made with no parent, the check box was deleted as the method returned,
while the box stayed on as the window's hidden child. The next style change
(a theme swap sends one to every widget) made the box lay itself out again
from that pointer (QMessageBox::changeEvent, setIcon, setupLayout). It took
whatever lived at that address by then as its own child (the next box the
window opened, in a measured run), or ended the process with an access
violation (tests/test_log_tab.py's theme swap, in a one-process run of the
suite).

The real method runs on a plain widget standing in for the window, with the
data folder in OneDrive and the box shut at once.
"""
from __future__ import annotations

import gc

import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from src.gui.main_window import MainWindow
from src.utils.i18n import tr
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit, pytest.mark.regression]


@pytest.fixture
def warning(qapp, tmp_profile, english_ui, monkeypatch):
    """Shows the real warning once. Returns its box and a list that gets an
    entry when its check box is deleted. Nothing here holds the check box, so
    it lives only as long as the box (or nothing) keeps it."""
    AppSettings.set_user_data_dir(tmp_profile / "OneDrive" / "Smart Citizen")
    window = QWidget()
    window._job_running = lambda: False
    boxes, deleted = [], []
    hand_over = QMessageBox.setCheckBox

    def set_check_box(box, check_box):
        check_box.destroyed.connect(lambda *_args: deleted.append(True))
        boxes.append(box)
        hand_over(box, check_box)

    monkeypatch.setattr(QMessageBox, "setCheckBox", set_check_box)
    monkeypatch.setattr(QMessageBox, "exec", lambda box: 0)    # shut at once
    MainWindow._maybe_warn_onedrive_data_dir(window)
    gc.collect()
    qapp.processEvents()
    assert len(boxes) == 1
    yield boxes[0], deleted
    window.deleteLater()


def test_the_check_box_lives_as_long_as_its_box(warning):
    box, deleted = warning
    assert deleted == [], "the check box was deleted while its box lives on"
    assert box.checkBox().parent() is box
    assert box.checkBox().text() == tr("onedrive.dont_warn_again")


def test_a_style_change_lays_the_box_out_with_its_own_check_box(warning):
    """What a theme swap sends every widget. The box lays itself out again
    from its pointer to the check box, so that has to be its check box."""
    box, deleted = warning
    assert deleted == []    # first, so a freed check box is never laid out
    before = [child for child in box.children() if isinstance(child, QWidget)]

    QApplication.sendEvent(box, QEvent(QEvent.Type.StyleChange))

    assert [child for child in box.children() if isinstance(child, QWidget)] == before
    assert box.layout().indexOf(box.checkBox()) >= 0
