"""程序入口。"""
import sys
from PyQt6.QtWidgets import QApplication
from main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Xuan MIDI Editor")
    app.setApplicationDisplayName("Xuan MIDI Editor（弦）")
    app.setOrganizationName("Xuan MIDI Editor")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
