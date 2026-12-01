"""Verify the Process Data workbook handoff with real offscreen Qt threads."""

from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


def _exercise_attention_launcher(root: Path) -> None:
    from openpyxl import Workbook
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    import sssep_batch.gui as gui
    from sssep_batch.analysis import attention_figures

    input_folder = root / "recordings"
    output_root = root / "results"
    run_folder = output_root / "test batch"
    workbook = run_folder / "sssep_analysis.xlsx"
    first_destination = root / "new workbook figures"
    reopened_destination = root / "existing workbook figures"
    destinations = iter((first_destination, reopened_destination))
    input_folder.mkdir()
    output_root.mkdir()

    batch_started, batch_release = threading.Event(), threading.Event()
    figure_started, figure_release = threading.Event(), threading.Event()
    rendered = []
    file_dialogs = []
    directory_dialogs = []
    messages = []

    def batch(source, destination, *, progress_callback, plot_channel, analysis_protocol):
        assert threading.current_thread() is not threading.main_thread()
        assert Path(source) == input_folder and Path(destination) == output_root
        assert analysis_protocol.active_event_codes == (11, 12, 21, 22)
        assert analysis_protocol.ocular_ica
        assert analysis_protocol.attention.primary_hz == 25.47
        assert analysis_protocol.attention.secondary_hz == 26.36
        assert analysis_protocol.attention.focus_channel == "C3"
        assert analysis_protocol.attention.collected_after == date(2026, 10, 10)
        pair, = analysis_protocol.attention.roi_pairs
        assert pair.name == "Left hand area vs Right hand area"
        assert pair.left_channels == ("C1", "C3", "CP3")
        assert pair.right_channels == ("C2", "C4", "CP4")
        assert (pair.left_label, pair.right_label) == ("Left hand area", "Right hand area")
        batch_started.set()
        assert batch_release.wait(10), "The launcher did not release the mocked batch"
        run_folder.mkdir()
        Workbook().save(workbook)
        progress_callback({"message": "Writing workbook", "completed": 1, "total": 1})
        return {
            "output_folder": str(run_folder), "workbook": str(workbook),
            "total_files": 1, "failed": 0, "excluded_by_date": 2,
        }

    def render(source, destination):
        assert threading.current_thread() is not threading.main_thread()
        assert source == workbook and source.is_file()
        rendered.append((source, destination))
        figure_started.set()
        assert figure_release.wait(10), "The launcher did not release the mocked renderer"
        destination.mkdir()
        figure_path = destination / "scalp_map.png"
        figure_path.touch()
        return attention_figures.AttentionFiguresResult((figure_path,), ())

    class Dialog:
        @staticmethod
        def getOpenFileName(parent, caption, directory, file_filter):
            file_dialogs.append((directory, file_filter))
            return str(workbook), file_filter

        @staticmethod
        def getExistingDirectory(parent, caption, directory):
            directory_dialogs.append(directory)
            return str(next(destinations))

    class MessageBox:
        @staticmethod
        def warning(parent, title, message):
            messages.append((title, message))

        critical = warning

    gui.SETTINGS_PATH = root / "settings.json"
    gui.SETTINGS_PATH.write_text(json.dumps({"plot_rois": {
        "Left hand area": ["c1", "C3", "CP3"],
        "Right hand area": ["C2", "C4", "CP4"],
        "Shared channels": ["CP3", "C4"],
        "External montage": ["Zz"],
    }}), encoding="utf-8")
    gui.run_batch = batch
    attention_figures.generate_attention_figures = render
    qt = gui._require_pyside6()
    qt.update(QFileDialog=Dialog, QMessageBox=MessageBox)
    gui._require_pyside6 = lambda: qt

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    def wait_for(predicate, description):
        deadline = time.monotonic() + 8
        while not predicate():
            app.processEvents()
            assert time.monotonic() < deadline, f"Timed out waiting for {description}"
            time.sleep(.01)

    def export(window, destination):
        figure_started.clear()
        figure_release.clear()
        window.generate_figures_button.click()
        heartbeat = threading.Event()
        QTimer.singleShot(0, heartbeat.set)
        wait_for(lambda: figure_started.is_set() and heartbeat.is_set(), "the figure worker")
        assert window.figure_worker is not None and window.figure_worker.isRunning()
        assert not window.generate_figures_button.isEnabled()
        assert not window.process_button.isEnabled()
        assert not window.settings_action.isEnabled()
        assert not window.close()
        assert window.isVisible()
        assert rendered[-1] == (workbook, destination)
        figure_release.set()
        wait_for(lambda: window.figure_worker is None, "figure completion")
        assert window.generate_figures_button.isEnabled()
        assert window.process_button.isEnabled()
        assert window.settings_action.isEnabled()
        assert (destination / "scalp_map.png").is_file()
        assert str(destination) in window.status_label.text()

    try:
        assert gui.launch_gui() == 0
        window = app._sssep_launcher_window
        window.view_actions[1].trigger()
        assert window.pages.currentWidget() is window.analysis_page
        assert window.primary_frequency_edit.text() == "25.47"
        assert window.secondary_frequency_edit.text() == "26.36"
        assert window.focus_channel_combo.currentText() == "C3"
        default_pair, = window._analysis_protocol().attention.roi_pairs
        assert default_pair.name == "Sensorimotor hemispheres"
        assert default_pair.left_channels == ("C1", "C3", "C5", "CP1", "CP3", "CP5")
        assert default_pair.right_channels == ("C2", "C4", "C6", "CP2", "CP4", "CP6")
        assert window.left_roi_combo.findText("External montage") == -1
        window.attention_roi_checkbox.click()
        assert window._analysis_protocol().attention.roi_pairs == ()
        assert not window.left_roi_combo.isEnabled()
        window.attention_roi_checkbox.click()
        assert window.cutoff_edit.text() == ""
        window.input_edit.setText(str(input_folder))
        window.output_edit.setText(str(output_root))
        window.cutoff_edit.setText("10/10/2026")
        window.process_button.click()
        assert window.worker is None
        assert "YYYY-MM-DD" in messages.pop()[1]

        window.cutoff_edit.setText("2026-10-10")
        save_preferences = gui.save_launcher_settings

        def failed_save(*args, **kwargs):
            raise OSError("Could not write preferences")

        gui.save_launcher_settings = failed_save
        window.left_roi_combo.setCurrentText("Left hand area")
        assert window.left_roi_combo.currentText() == "Left central (preset)"
        assert messages.pop()[0] == "Could Not Save ROI Selection"
        gui.save_launcher_settings = save_preferences

        window.left_roi_combo.setCurrentText("Left hand area")
        window.right_roi_combo.setCurrentText("Shared channels")
        assert window.right_roi_combo.currentText() == "Shared channels", messages
        window.process_button.click()
        assert window.worker is None
        assert "share electrodes: CP3" in messages.pop()[1]
        window.right_roi_combo.setCurrentText("Right hand area")
        window.process_button.click()
        wait_for(batch_started.is_set, "the batch worker")
        assert not window.generate_figures_button.isEnabled()
        assert not window.cutoff_edit.isEnabled()
        assert not window.left_roi_combo.isEnabled()
        batch_release.set()
        wait_for(lambda: window.worker is None, "batch completion")
        assert window.workbook_path == workbook
        assert window.cutoff_edit.isEnabled()
        assert window.left_roi_combo.isEnabled()
        assert workbook.name in window.status_label.text()
        assert "cutoff excluded 2" in window.status_label.text()

        export(window, first_destination)
        assert not file_dialogs
        assert directory_dialogs == [str(run_folder)]
        assert window.close()

        assert gui.launch_gui() == 0
        window = app._sssep_launcher_window
        window.view_actions[1].trigger()
        assert window.workbook_path is None
        assert window.output_edit.text() == str(output_root)
        assert window.left_roi_combo.currentText() == "Left hand area"
        assert window.right_roi_combo.currentText() == "Right hand area"
        export(window, reopened_destination)
        assert len(file_dialogs) == 1 and "*.xlsx" in file_dialogs[0][1]
        assert file_dialogs[0][0] == str(output_root)
        assert directory_dialogs == [str(run_folder)] * 2
        assert rendered == [(workbook, first_destination), (workbook, reopened_destination)]
        assert not messages
        assert window.close()
    finally:
        batch_release.set()
        figure_release.set()
        for active_window in app.topLevelWidgets():
            if active_window.windowTitle() == "NERD Lab SSSEP Task":
                active_window._shutdown_application()
        app.quit()


def test_process_data_cutoff_and_workbook_figure_handoff(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(repo))
    result = subprocess.run(
        [sys.executable, __file__, str(tmp_path)],
        cwd=repo, env=env, capture_output=True, text=True, timeout=35,
    )
    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    _exercise_attention_launcher(Path(sys.argv[1]))
