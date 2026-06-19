import sys

from PySide6 import QtWidgets

from .dashboard import Dashboard


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = Dashboard()
    win.resize(1200, 720)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
