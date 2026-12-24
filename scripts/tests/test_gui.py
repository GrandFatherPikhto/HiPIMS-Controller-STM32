"""GUI smoke test against the in-process simulator (requires PyQt6)."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = None
try:
    from PyQt6 import QtWidgets  # noqa: F401
    qt = True
except ImportError:
    qt = False


@unittest.skipUnless(qt, "PyQt6 not installed")
class TestGuiSim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_connect_apply_mode(self):
        from gui.main_window import MainWindow
        window = MainWindow()
        window.port_combo.setEditText("SIM")
        window._connect()
        self.assertIsNotNone(window.link)
        window.refresh_values()
        self.assertIn(2, window.values)
        window.set_mode(1)
        self.assertEqual(window.device.mode, 1)
        window.set_mode(0)
        self.assertEqual(window.device.mode, 0)


if __name__ == "__main__":
    unittest.main()
