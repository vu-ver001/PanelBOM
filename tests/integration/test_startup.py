"""Exercise installed startup entry points without leaving a desktop window open."""

import os
import subprocess
import sys
import textwrap

import pytest


@pytest.mark.parametrize("entry_point", ["module", "gui_script"])
def test_startup_shows_window_and_exits(entry_point, tmp_path):
    """Startup loads packaged styling and exits when its last window is closed."""
    script = textwrap.dedent(
        """
        import runpy
        import sys
        from importlib.metadata import distribution

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMainWindow

        original_exec = QApplication.exec
        observations = {}

        def checked_exec(application):
            def inspect_and_close():
                try:
                    windows = [w for w in application.topLevelWidgets()
                               if isinstance(w, QMainWindow) and w.isVisible()]
                    observations['count'] = len(windows)
                    observations['name'] = application.applicationName()
                    observations['version'] = application.applicationVersion()
                    observations['style'] = application.styleSheet()
                    if windows:
                        window = windows[0]
                        observations['title'] = window.windowTitle()
                        label = window.centralWidget()
                        observations['central'] = type(label).__name__
                        observations['page_name'] = label.objectName()
                        observations['table_name'] = label.table.objectName()
                        observations['summary'] = label.summary_label.text()
                        observations['closed'] = window.close()
                    else:
                        application.exit(1)
                except BaseException as error:
                    observations['error'] = repr(error)
                    application.exit(1)

            QTimer.singleShot(0, inspect_and_close)
            # Safety timeout: closing the last window should end the loop first.
            QTimer.singleShot(5000, lambda: application.exit(2))
            return original_exec()

        QApplication.exec = checked_exec
        try:
            if sys.argv[1] == 'module':
                runpy.run_module('panelbom', run_name='__main__')
            else:
                entry = next(e for e in distribution('panelbom').entry_points
                             if e.group == 'gui_scripts' and e.name == 'panelbom')
                raise SystemExit(entry.load()())
        except SystemExit as result:
            assert result.code == 0, (result.code, observations)
        else:
            raise AssertionError('Entry point did not return an exit status')

        assert 'error' not in observations, observations
        assert observations['count'] == 1, observations
        assert observations['name'] == observations['title'] == 'PanelBOM'
        assert observations['version'] == distribution('panelbom').version
        assert observations['central'] == 'ReviewPage', observations
        assert observations['page_name'] == 'reviewPage', observations
        assert observations['table_name'] == 'reviewTable', observations
        assert 'Tổng: 0' in observations['summary'], observations
        assert 'QTableView#reviewTable' in observations['style'], observations
        assert observations['closed'] is True, observations
        """
    )
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, "-c", script, entry_point],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_import_does_not_launch_application(tmp_path):
    """Importing the application must not create a Qt app or start an event loop."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import panelbom.app; "
            "from PySide6.QtWidgets import QApplication; "
            "assert QApplication.instance() is None",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
