import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with tempfile.TemporaryDirectory() as app_data:
        os.environ["LOCALAPPDATA"] = app_data
        os.environ["APPDATA"] = app_data

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QDialog

        import prox_local

        application = QApplication([])
        result = {"error": None}

        def fail(message):
            result["error"] = message
            for widget in application.topLevelWidgets():
                if isinstance(widget, QDialog):
                    widget.reject()
            application.quit()

        def verify_startup():
            window = next(
                (
                    widget
                    for widget in application.topLevelWidgets()
                    if isinstance(widget, prox_local.ProxLocalApp)
                ),
                None,
            )
            if window is None or not window.isVisible():
                fail("The main application window did not become visible.")
                return

            welcome_dialog = next(
                (
                    widget
                    for widget in application.topLevelWidgets()
                    if widget.objectName() == "WelcomeDialog" and widget.isVisible()
                ),
                None,
            )
            if welcome_dialog is not None:
                welcome_dialog.accept()
                QTimer.singleShot(100, verify_startup)
                return

            if window.workflow_tabs.count() == 0:
                fail("The main application window has no workflow tabs.")
                return

            window.close()
            application.quit()

        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(
            lambda: fail("The application did not finish starting within 20 seconds.")
        )
        timeout.start(20_000)
        QTimer.singleShot(100, verify_startup)

        exit_code = prox_local.main()
        timeout.stop()

        if result["error"]:
            print(result["error"], file=sys.stderr)
            return 1
        if exit_code != 0:
            print("The application exited with code {}.".format(exit_code), file=sys.stderr)
            return exit_code or 1

        print("Application startup smoke test passed.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
