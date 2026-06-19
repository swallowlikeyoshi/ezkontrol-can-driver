import os
import sys


def _ensure_qt_plugin_path():
    """macOS 등에서 QT_QPA_PLATFORM_PLUGIN_PATH가 비어 cocoa 플러그인을
    못 찾는 경우, PySide6 설치 경로에서 platforms 디렉터리를 직접 지정한다.
    반드시 PySide6의 Qt 모듈을 import 하기 전에 호출해야 한다."""
    import PySide6

    plugins = os.path.join(os.path.dirname(PySide6.__file__), "Qt", "plugins")
    platforms = os.path.join(plugins, "platforms")
    if os.path.isdir(platforms) and not os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH"):
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = platforms


_ensure_qt_plugin_path()

from PySide6 import QtWidgets  # noqa: E402

from .dashboard import Dashboard  # noqa: E402


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = Dashboard()
    win.resize(1200, 720)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
