"""Testes de interface com pytest-qt (offscreen): inicialização, fila, erros e histórico."""
from __future__ import annotations

import pytest

from mediagrabber.core.errors import LoginRequiredError
from mediagrabber.core.models import TaskStatus
from mediagrabber.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    """Caixas modais não podem aparecer em testes offscreen; retornam valores seguros."""
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))


@pytest.fixture
def window(qtbot, service):
    win = MainWindow(service, service.db.path.parent / "logs")
    qtbot.addWidget(win)
    service.start()
    return win


def test_window_starts_with_all_tabs(window):
    assert window.windowTitle().startswith("MediaGrabber")
    assert window.tabs.count() == 4
    assert [window.tabs.tabText(i) for i in range(4)] == [
        "Downloads", "Instagram — perfis", "Histórico", "Configurações"]
    assert window.downloads.model.rowCount() == 0


def test_queue_events_reach_the_ui(window, qtbot):
    events = []
    window.events.task_event.connect(lambda e, t: events.append((e, t.status)))
    task = window.service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    qtbot.waitUntil(lambda: window.service.queue.get(task.id).status == TaskStatus.COMPLETED)
    qtbot.waitUntil(lambda: window.downloads.model.rowCount() == 1)
    shown = window.downloads.model.task_at(0)
    assert shown.id == task.id and shown.status == TaskStatus.COMPLETED
    assert "Concluídos: 1" in window.counter.text()
    assert [e for e, _ in events][0] == "added" and "updated" in [e for e, _ in events]


def test_error_reaches_statusbar_and_table(window, qtbot):
    window.service.engine.errors["https://www.youtube.com/watch?v=ZZZZZZZZZZZ"] = [LoginRequiredError()]
    task = window.service.enqueue("https://youtu.be/ZZZZZZZZZZZ")
    qtbot.waitUntil(lambda: window.service.queue.get(task.id).status == TaskStatus.ERROR)
    qtbot.waitUntil(lambda: "Erro" in window.statusBar().currentMessage())
    row = window.downloads.model.task_at(0)
    assert row.status == TaskStatus.ERROR and "sessão" in (row.error_message or "")


def test_batch_box_and_clear_finished(window, qtbot):
    window.downloads.batch_edit.setPlainText(
        "https://www.instagram.com/reel/AAA111/\nhttps://x.com/u/status/1234567890\nhttps://ruivo.com/x")
    window.downloads._add_batch()
    qtbot.waitUntil(lambda: window.downloads.batch_btn.isEnabled(), timeout=int(15) * 1000)
    qtbot.waitUntil(lambda: window.downloads.model.rowCount() == 2, timeout=int(15) * 1000)
    assert "2 adicionada(s)" in window.downloads.batch_status.text()
    qtbot.waitUntil(lambda: all(t.status == TaskStatus.COMPLETED for t in window.service.queue.tasks()))
    window.downloads._clear_finished()
    assert window.downloads.model.rowCount() == 0
    assert len(window.service.history()) == 2  # histórico permanece


def test_task_buttons_drive_the_queue(window, qtbot):
    window.service.engine.step_delay = 0.15
    window.service.engine.steps = 50
    t = window.service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    qtbot.waitUntil(lambda: window.service.queue.get(t.id).status == TaskStatus.DOWNLOADING)
    from PySide6.QtCore import QItemSelectionModel
    qtbot.waitUntil(lambda: window.downloads.model.rowCount() == 1)
    idx = window.downloads.model.index(0, 0)
    window.downloads.table.selectionModel().select(
        idx, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    window.downloads._update_buttons()
    assert window.downloads.cancel_btn.isEnabled()
    window.downloads._for_selected(window.service.pause)
    qtbot.waitUntil(lambda: window.service.queue.get(t.id).status == TaskStatus.PAUSED)
    window.service.engine.step_delay = 0.0
    window.downloads._for_selected(window.service.resume)
    qtbot.waitUntil(lambda: window.service.queue.get(t.id).status == TaskStatus.COMPLETED, timeout=20000)


def test_close_with_active_download_shows_confirmation(qtbot, service, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    service.engine.step_delay = 1
    win = MainWindow(service, service.db.path.parent / "logs")
    qtbot.addWidget(win)
    service.start()
    service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    qtbot.waitUntil(lambda: any(t.status.is_active for t in service.queue.tasks()))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    assert not win.close()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    assert win.close()
    assert service.queue.tasks()[0].status == TaskStatus.WAITING   # retomável


def test_history_tab_shows_entries(window, qtbot):
    window.service.start()
    t = window.service.enqueue("https://youtu.be/aqz-KE-bpKQ")
    qtbot.waitUntil(lambda: window.service.queue.get(t.id).status == TaskStatus.COMPLETED)
    window.tabs.setCurrentWidget(window.history)
    assert window.history.model.rowCount() == 1
    entry = window.history.model.entry_at(0)
    assert entry.platform == "youtube" and entry.status == "completed"


def test_settings_save_updates_service(window, qtbot):
    tab = window.settings
    tab.concurrent.setValue(4)
    tab.attempts.setValue(1)
    tab.dir_edit.setText(str(window.service.download_dir))
    from unittest.mock import patch
    with patch("mediagrabber.ui.settings_tab.QMessageBox.information"):
        tab.save()
    assert window.service.settings.max_concurrent == 4
    assert window.service.queue.max_concurrent == 4


def test_instagram_tab_reports_failure(window, qtbot, fake_engine):
    from mediagrabber.core.errors import HttpStatusError
    fake_engine.json_responses = [HttpStatusError(401, '{"require_login":true}', "u")]
    window.instagram.profile_edit.setText("https://www.instagram.com/nasa/")
    window.instagram._process()
    qtbot.waitUntil(lambda: window.instagram.process_btn.isEnabled(), timeout=int(15) * 1000)
    text = window.instagram.report_view.toPlainText()
    assert "sessão" in text or "cookies" in text
    assert window.instagram.runs_list.count() == 1
