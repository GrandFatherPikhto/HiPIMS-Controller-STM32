"""GUI tests against SIM, scripted links and fake serial (requires PyQt6)."""

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = None
try:
    from PyQt6 import QtWidgets  # noqa: F401
    from PyQt6.QtCore import QEvent, QPointF, QSettings, QSize, Qt
    from PyQt6.QtGui import QImage, QMouseEvent, QPainter
    from PyQt6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QSizePolicy
    qt = True
except ImportError:
    qt = False

try:
    from hipims import protocol as p
    from hipims.link import LinkError
    from hipims.sim import LoopbackLink, SimHipims
    from hipims.timing import build_timeline, visible_window
    from gui.fields import ALL_ADDRS, ANODE_FIELDS, CHANNEL_HEADERS
    from gui.widgets import CycleSpinBox, DeadtimeSpinBox
except ImportError:
    p = None
    LinkError = None


def process_until(app, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    app.processEvents()
    return bool(predicate())


class ScriptedLink:
    """In-process link with scripted delays, failures and call recording."""

    def __init__(self, regs=None, mode=0):
        self.port = "FAKE"
        self.registers = {addr: 0 for addr in range(p.NUM_REGS)}
        if regs:
            self.registers.update(regs)
        self.mode_value = mode
        self.ready = True
        self.settings_ok = True
        self.fault_a = False
        self.fault_b = False
        self.tx_failures = 0
        self.nack_count = 0
        self.reboots = 0
        self.losses = 0
        self.desynced = False
        self.calls: list = []
        self.set_delay = 0.0
        self.block_addr = None
        self.started = threading.Event()
        self.fail_on = None
        self.fail_status = False
        self.status_delay = 0.0
        self.closed = False

    def _state(self):
        return {
            "mode": self.mode_value,
            "mode_name": p.MODE_NAMES.get(self.mode_value, "?"),
            "ready": self.ready,
            "settings_ok": self.settings_ok,
            "fault_a": self.fault_a,
            "fault_b": self.fault_b,
            "tx_failures": self.tx_failures,
            "nack_count": self.nack_count,
            "reboots": self.reboots,
            "losses": self.losses,
        }

    def close(self):
        self.closed = True

    def get(self):
        self.calls.append("get")
        return self._state(), dict(self.registers)

    def status(self):
        self.calls.append("status")
        if self.status_delay:
            time.sleep(self.status_delay)
        if self.fail_status:
            self.desynced = True
            raise LinkError("no reply for type 0x06")
        return self._state()

    def mode(self, value):
        self.calls.append(("mode", value))
        if value == 0:
            self.mode_value = 0
        elif self.ready and self.settings_ok:
            self.mode_value = value
        else:
            self.mode_value = 0
        return self._state()

    def set_register(self, addr, value):
        self.calls.append(("set", addr, value))
        if self.fail_on == addr:
            raise LinkError(f"SET {addr} rejected: RANGE")
        if self.block_addr == addr:
            self.started.set()
            time.sleep(0.15)
        if self.set_delay:
            time.sleep(self.set_delay)
        self.registers[addr] = value

    def reset_fault(self):
        self.calls.append("reset")
        return self._state()


@unittest.skipUnless(qt and p is not None, "PyQt6 not installed")
class TestGuiSim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings_path = Path(self.tmp.name) / "settings.ini"
        self.settings = QSettings(str(self.settings_path), QSettings.Format.IniFormat)
        self.window = None

    def tearDown(self):
        if self.window is not None:
            self.window.close()
            self.app.processEvents()
        self.tmp.cleanup()

    def make_window(self, factory=None, *, settings=None, autoload=False, port="SIM"):
        from gui.main_window import MainWindow
        window = MainWindow(settings=settings or self.settings,
                            link_factory=factory, autoload=autoload)
        if port is not None:
            window.port_combo.setEditText(port)
        self.window = window
        return window

    def connect(self, window, port="SIM"):
        window.port_combo.setEditText(port)
        window.toggle_connect()
        self.assertTrue(process_until(self.app, lambda: window.connection_state == "connected"),
                        f"connect failed: {window.connection_state}")
        self.app.processEvents()

    def write_toml(self, name="cfg.toml", *, port="COM9", regs=None, body=None):
        path = Path(self.tmp.name) / name
        if body is not None:
            path.write_text(body, encoding="utf-8")
            return path
        lines = []
        if port is not None:
            lines += ["[port]", f'device = "{port}"', ""]
        if regs is not None:
            lines.append("[registers]")
            lines += [f"{addr} = {value}" for addr, value in regs.items()]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    # --- connection and icons ------------------------------------------------
    def test_app_icon_available(self):
        window = self.make_window(autoload=False)
        icons = Path(__file__).parents[1] / "gui/icons"
        self.assertTrue((icons / "app.svg").exists())
        self.assertTrue((icons / "app.png").exists())
        self.assertTrue((icons / "app.ico").exists())
        self.assertFalse(window.windowIcon().isNull())
        self.assertFalse(window.windowIcon().pixmap(32, 32).isNull())

    def test_connect_sim_mode_and_disconnect_icons(self):
        sim = SimHipims()
        link = LoopbackLink(sim)
        window = self.make_window(lambda _port: link)
        self.assertEqual(window.connection_state, "disconnected")
        self.assertEqual(window.connect_btn.text(), "Подключить")
        self.assertIn("Не подключено", window.conn_label.text())
        self.assertFalse(window.apply_btn.isEnabled())
        self.assertFalse(window.run_btn.isEnabled())
        icon_off = window.connect_btn.icon().pixmap(24, 24).toImage()
        self.assertTrue((Path(__file__).parents[1] / "gui/icons/connect.svg").exists())
        self.assertTrue((Path(__file__).parents[1] / "gui/icons/disconnect.svg").exists())

        self.connect(window, "SIM")
        self.assertEqual(window.active_port, "SIM")
        self.assertEqual(window.connect_btn.text(), "Отключить")
        self.assertIn("Подключено", window.conn_label.text())
        self.assertTrue(window.apply_btn.isEnabled())
        self.assertTrue(window.run_btn.isEnabled())
        icon_on = window.connect_btn.icon().pixmap(24, 24).toImage()
        self.assertNotEqual(icon_off, icon_on)
        self.assertEqual(window.errors_dialog.mode.text(), "Off")

        self.assertEqual(window.run_btn.text(), "Пуск")
        window._run_clicked()
        self.assertTrue(process_until(
            self.app, lambda: sim.mode == 1 and window.active_mode == 1))
        self.assertEqual(window.run_btn.text(), "Стоп")
        window._run_clicked()
        self.assertTrue(process_until(
            self.app, lambda: sim.mode == 0 and window.active_mode == 0))
        self.assertEqual(window.run_btn.text(), "Пуск")
        window._choose_mode(2)
        self.assertTrue(process_until(
            self.app, lambda: sim.mode == 2 and window.active_mode == 2))
        self.assertEqual(window.run_btn.text(), "Стоп")
        window._run_clicked()
        self.assertTrue(process_until(
            self.app, lambda: sim.mode == 0 and window.active_mode == 0))
        self.assertEqual(window.run_btn.text(), "Тест")

        window.toggle_connect()
        self.assertTrue(process_until(self.app,
                                      lambda: window.connection_state == "disconnected"))
        self.assertEqual(window.connect_btn.text(), "Подключить")
        self.assertFalse(window.apply_btn.isEnabled())
        self.assertFalse(window.run_btn.isEnabled())

    # --- TOML ---------------------------------------------------------------
    def test_toml_apply_exact_two_and_repeat_none(self):
        sim = SimHipims()
        link = LoopbackLink(sim)
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        path = self.write_toml(regs={33: 250, 47: 500}, port="COM9")
        self.assertTrue(window.load_toml_file(path))
        self.assertEqual(window.port_combo.currentText(), "SIM")  # active port not replaced
        self.assertIn(33, window.dirty)
        self.assertIn(47, window.dirty)
        self.assertEqual(window.draft[33], 250)
        self.assertEqual(window.draft[47], 500)
        sim.set_log.clear()
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: len(sim.set_log) >= 2 and window.apply_context is None))
        self.assertEqual(sim.set_log, [(33, 250), (47, 500)])
        self.assertEqual(sim.registers[33], 250)
        self.assertEqual(sim.registers[47], 500)
        self.assertNotIn(33, window.dirty)
        self.assertNotIn(47, window.dirty)
        self.assertEqual(window.confirmed_regs[33], 250)
        self.assertEqual(window.confirmed_regs[47], 500)

        window.apply_settings()
        process_until(self.app, lambda: False, timeout=0.3)
        self.assertEqual(len(sim.set_log), 2)
        self.assertIn("Нет изменений", window.log.toPlainText())

    def test_toml_load_before_connect_and_save_draft(self):
        path = self.write_toml(regs={33: 250, 47: 500}, port="COM9")
        window = self.make_window(autoload=False)
        self.assertTrue(window.load_toml_file(path))
        self.assertEqual(window.port_combo.currentText(), "COM9")
        self.assertEqual(window.draft[33], 250)
        self.assertEqual(window.draft[47], 500)
        out = Path(self.tmp.name) / "saved.toml"
        self.assertTrue(window.save_toml_file(out))
        self.assertIn("500", out.read_text(encoding="utf-8"))
        self.assertIn('device = "COM9"', out.read_text(encoding="utf-8"))

        sim = SimHipims()
        link = LoopbackLink(sim)
        window.worker._link_factory = lambda _port: link
        self.connect(window, "SIM")
        self.assertEqual(window.draft[33], 250)
        self.assertEqual(window.draft[47], 500)
        self.assertIn(47, window.dirty)
        window.apply_settings()
        self.assertTrue(process_until(
            self.app, lambda: len(sim.set_log) >= 2 and window.apply_context is None))
        self.assertEqual(sim.registers[33], 250)
        self.assertEqual(sim.registers[47], 500)

    def test_toml_save_direct_and_first_dialog(self):
        window = self.make_window(autoload=False)
        path = Path(self.tmp.name) / "current.toml"
        with patch("gui.main_window.QFileDialog.getSaveFileName",
                   return_value=(str(path), "TOML (*.toml)")) as dialog:
            window.save_toml()
        self.assertEqual(dialog.call_count, 1)
        self.assertTrue(path.is_file())
        self.assertEqual(window.settings.value("last_toml", ""), str(path))
        self.assertIn(str(path), window.save_btn.toolTip())

        window.widgets[p.REG_ANODE_DELAY].setValue(5.0)  # 250 cycles
        with patch("gui.main_window.QFileDialog.getSaveFileName",
                   side_effect=AssertionError("dialog must not open")):
            window.save_toml()
        self.assertIn("33 = 250", path.read_text(encoding="utf-8"))

        path.unlink()
        with patch("gui.main_window.QFileDialog.getSaveFileName",
                   return_value=(str(path), "TOML (*.toml)")) as dialog:
            window.save_toml()
        self.assertEqual(dialog.call_count, 1)
        self.assertTrue(path.is_file())

    def test_toml_save_as_choose_other_and_autoload(self):
        window = self.make_window(autoload=False)
        first = Path(self.tmp.name) / "first.toml"
        second = Path(self.tmp.name) / "second.toml"
        window.settings.setValue("last_toml", str(first))
        window._update_toml_tooltips()
        with patch("gui.main_window.QFileDialog.getSaveFileName",
                   return_value=(str(second), "TOML (*.toml)")) as dialog:
            window.save_toml_as()
        self.assertEqual(dialog.call_count, 1)
        self.assertTrue(second.is_file())
        self.assertFalse(first.exists())
        self.assertEqual(window.settings.value("last_toml", ""), str(second))
        self.assertIn(str(second), window.save_btn.toolTip())

        other = self.write_toml("other.toml", regs={33: 300}, port="COM5")
        with patch("gui.main_window.QFileDialog.getOpenFileName",
                   return_value=(str(other), "TOML (*.toml)")) as dialog:
            window.load_toml()
        self.assertEqual(dialog.call_count, 1)
        self.assertEqual(window.draft[33], 300)
        self.assertEqual(window.settings.value("last_toml", ""), str(other))
        window.close()
        self.app.processEvents()
        self.window = None

        window2 = self.make_window(autoload=True, port=None)
        self.assertEqual(window2.draft[33], 300)
        self.assertIn("Автозагружено", window2.log.toPlainText())

    def test_invalid_toml_is_atomic(self):
        window = self.make_window(autoload=False)
        valid = self.write_toml("valid.toml", regs={33: 250}, port="COM7")
        self.assertTrue(window.load_toml_file(valid))
        snapshot = (dict(window.draft), set(window.dirty), window.port_combo.currentText(),
                    {addr: window._widget_raw(addr) for addr in ALL_ADDRS})
        bad_cases = [
            ("syntax.toml", "not toml [[["),
            ("range.toml", "[registers]\n33 = 250\n47 = 99999999\n"),
            ("type.toml", '[registers]\n33 = "250"\n'),
            ("addr.toml", "[registers]\n1 = 250\n"),
            ("key.toml", '[port]\ndevice = "COM1"\n[registers]\n33 = 250\n[extra]\nx=1\n'),
        ]
        for name, body in bad_cases:
            bad = self.write_toml(name, body=body)
            self.assertFalse(window.load_toml_file(bad), name)
            self.assertEqual(window.draft, snapshot[0], name)
            self.assertEqual(window.dirty, snapshot[1], name)
            self.assertEqual(window.port_combo.currentText(), snapshot[2], name)
            self.assertEqual({addr: window._widget_raw(addr) for addr in ALL_ADDRS},
                             snapshot[3], name)
        self.assertEqual(window.settings.value("last_toml", ""), str(valid))

    def test_autoload_last_toml(self):
        path = self.write_toml("last.toml", regs={33: 250}, port="COM77")
        self.settings.setValue("last_toml", str(path))
        calls = []
        window = self.make_window(lambda port: calls.append(port), autoload=True, port=None)
        self.assertEqual(window.draft[33], 250)
        self.assertEqual(window.port_combo.currentText(), "COM77")
        self.assertEqual(calls, [])
        self.assertIn("Автозагружено", window.log.toPlainText())

    # --- ranges, units, invalid values and GET conflicts --------------------
    def test_units_channels_and_step_alignment(self):
        window = self.make_window(autoload=False)
        labels = [lbl.text() for lbl in window.findChildren(QLabel)]
        self.assertIn("Period (общий), мкс", labels)
        self.assertIn("Leg A enable", labels)
        self.assertIn("Leg A width, мкс", labels)
        self.assertIn("Leg A", labels)
        self.assertIn("Leg B", labels)
        leg_a_enable = window.widgets[p.REG_LEGA_ENABLE]
        self.assertIsInstance(leg_a_enable, QComboBox)
        self.assertEqual([leg_a_enable.itemText(i)
                          for i in range(leg_a_enable.count())], ["Off", "On"])
        self.assertIn("Leg A / Leg B — комплементарная пара, общие параметры",
                      labels)
        self.assertIn("Anode deadtime, нс", labels)
        self.assertEqual(window.ch_table.horizontalHeaderItem(0).text(), "Enable")
        self.assertEqual(window.ch_table.horizontalHeaderItem(1).text(), "Delay, мкс")
        self.assertEqual(window.ch_table.verticalHeaderItem(0).text(), "CH0")
        self.assertEqual(window.ch_table.verticalHeaderItem(11).text(), "CH11")
        width = window.widgets[p.REG_LEGA_WIDTH]
        self.assertIsInstance(width, CycleSpinBox)
        self.assertAlmostEqual(width.minimum(), 0.0)
        self.assertAlmostEqual(width.maximum(), p.WIDTH_MAX / 50.0)
        delay = window.widgets[p.REG_LEGB_DELAY]
        self.assertAlmostEqual(delay.minimum(), -500.0)
        self.assertAlmostEqual(delay.maximum(), p.DELAY_MAX / 50.0)
        period = window.widgets[p.REG_PERIOD]
        self.assertAlmostEqual(period.minimum(), 1000.0)
        dead = window.widgets[p.REG_ANODE_DEADTIME]
        self.assertIsInstance(dead, DeadtimeSpinBox)
        self.assertEqual(dead.maximum(), 2000)
        self.assertIn("нс", dead.suffix())
        width.setValue(1.23)
        self.assertAlmostEqual(width.value(), 1.24)
        self.assertEqual(window._widget_raw(p.REG_LEGA_WIDTH), 62)
        dead.setValue(30)
        self.assertEqual(dead.value(), 40)
        self.assertEqual(window._widget_raw(p.REG_ANODE_DEADTIME), 2)
        self.assertTrue(all(lbl.endswith(("мкс", "нс")) for lbl in [
            "Period (HP0), мкс", "Anode deadtime, нс"]))

    def test_invalid_device_values_marked_and_not_sent(self):
        link = ScriptedLink({p.REG_LEGA_WIDTH: 8388607, p.REG_ANODE_DELAY: 8380000})
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 8388607)
        self.assertEqual(window.draft[p.REG_ANODE_DELAY], 8380000)
        self.assertIn(p.REG_ANODE_DELAY, window.invalid)
        self.assertEqual(window._widget_raw(p.REG_LEGA_WIDTH), 8388607)
        self.assertEqual(window._pending_changes(), [])
        window.apply_settings()
        process_until(self.app, lambda: False, timeout=0.25)
        self.assertNotIn("set", [c[0] for c in link.calls if isinstance(c, tuple)])
        self.assertIn("Нет изменений", window.log.toPlainText())

        # Explicit edit replaces the damaged value; valid untouched width stays out.
        window.widgets[p.REG_ANODE_DELAY].setValue(10.0)  # 500 cycles
        self.assertNotIn(p.REG_ANODE_DELAY, window.invalid)
        self.assertEqual(window.draft[p.REG_ANODE_DELAY], 500)
        self.assertEqual(window._pending_changes(), [(p.REG_ANODE_DELAY, 500)])
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: any(isinstance(c, tuple) and c[:2] == ("set", p.REG_ANODE_DELAY)
                        for c in link.calls) and window.apply_context is None))
        sets = [c for c in link.calls if isinstance(c, tuple) and c[0] == "set"]
        self.assertEqual(sets, [("set", p.REG_ANODE_DELAY, 500)])
        self.assertEqual(link.registers[p.REG_ANODE_DELAY], 500)
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 8388607)

    def test_get_refresh_preserves_draft_and_conflict_choice(self):
        link = ScriptedLink()
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        window.widgets[p.REG_LEGA_WIDTH].setValue(10.0)  # 500 cycles
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 500)
        self.assertEqual(window.edit_base[p.REG_LEGA_WIDTH], 0)
        link.registers[p.REG_LEGA_WIDTH] = 700
        window.refresh_values()
        self.assertTrue(process_until(
            self.app, lambda: window.confirmed_regs.get(p.REG_LEGA_WIDTH) == 700))
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 500)
        self.assertEqual(window._widget_raw(p.REG_LEGA_WIDTH), 500)
        self.assertIn(p.REG_LEGA_WIDTH, window.dirty)

        seen = []
        window._confirm_conflicts = lambda conflicts: (seen.append(list(conflicts)) or False)
        window.apply_settings()
        self.assertTrue(process_until(self.app, lambda: bool(seen) and window.apply_context is None))
        self.assertEqual(seen[0][0][0], p.REG_LEGA_WIDTH)
        self.assertEqual(seen[0][0][1:], (0, 700, 500))
        self.assertEqual([c for c in link.calls if isinstance(c, tuple)], [])
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 500)

        window._confirm_conflicts = lambda conflicts: True
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: ("set", p.REG_LEGA_WIDTH, 500) in link.calls and window.apply_context is None))
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 500)
        self.assertNotIn(p.REG_LEGA_WIDTH, window.dirty)

    # --- worker thread, failure, Stop priority and partial recovery ---------
    def test_first_get_failure_blocks_apply_and_run(self):
        def factory(_port):
            link = ScriptedLink()
            link.get = lambda: (_ for _ in ()).throw(LinkError("no reply for type 0x02"))
            return link

        window = self.make_window(factory)
        window.port_combo.setEditText("AUTO")
        window.toggle_connect()
        self.assertTrue(process_until(self.app, lambda: window.connection_state == "error"))
        self.assertFalse(window.apply_btn.isEnabled())
        self.assertFalse(window.run_btn.isEnabled())
        self.assertEqual(window.connect_btn.text(), "Подключить")
        self.assertEqual(window.errors_dialog.mode.text(), "?")
        self.assertIn("Ошибка подключения", window.conn_label.text())

    def test_link_loss_shows_unknown_and_disables_controls(self):
        link = ScriptedLink()
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        self.assertEqual(window.errors_dialog.mode.text(), "Off")
        link.fail_status = True
        window.poll_status()
        self.assertTrue(process_until(self.app, lambda: window.connection_state == "lost"))
        self.assertFalse(window.apply_btn.isEnabled())
        self.assertFalse(window.run_btn.isEnabled())
        self.assertEqual(window.errors_dialog.mode.text(), "?")
        self.assertEqual(window.active_port, None)
        self.assertIn("Связь потеряна", window.conn_label.text())
        self.assertEqual(window.connect_btn.text(), "Подключить")
        self.assertIn("неизвестно", window.status_label.text())

    def test_status_requests_are_coalesced(self):
        link = ScriptedLink()
        link.status_delay = 0.1
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window.worker.request_status()
        window.worker.request_status()
        self.assertTrue(process_until(
            self.app, lambda: link.calls.count("status") >= 1))
        process_until(self.app, lambda: False, timeout=0.2)
        self.assertEqual(link.calls.count("status"), 1)

    def test_stop_priority_cancels_queued_sets(self):
        link = ScriptedLink(mode=1)  # active On so the run button is Stop
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        self.assertEqual(window.run_btn.text(), "Стоп")
        path = self.write_toml(regs={3: 200, 5: 300, 6: 400})
        self.assertTrue(window.load_toml_file(path))
        link.block_addr = 3
        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(self.app, link.started.is_set, timeout=1.5))
        self.assertEqual(window.run_btn.text(), "Стоп")
        self.assertTrue(window.run_btn.isEnabled())
        window._run_clicked()  # Stop while the first SET is in flight
        self.assertTrue(process_until(
            self.app,
            lambda: any(isinstance(c, tuple) and c == ("mode", 0) for c in link.calls)
            and window.apply_context is None))
        kinds = [c for c in link.calls if isinstance(c, tuple)]
        sets = [c for c in kinds if c[0] == "set"]
        self.assertEqual(sets, [("set", 3, 200)])
        self.assertIn(("mode", 0), kinds)
        self.assertLess(kinds.index(("set", 3, 200)), kinds.index(("mode", 0)))
        self.assertEqual(link.mode_value, 0)
        self.assertIn("остановлено", window.log.toPlainText())
        self.assertNotIn(3, window.dirty)
        self.assertIn(5, window.dirty)
        self.assertIn(6, window.dirty)

    def test_stop_invalidates_queued_start_and_reset(self):
        class DelayedModeLink(ScriptedLink):
            def __init__(self):
                super().__init__({p.REG_LEGA_WIDTH: 200,
                                  p.REG_LEGA_ENABLE: 1})
                self.mode_entered = threading.Event()
                self.mode_release = threading.Event()
                self.first_start = True

            def mode(self, value):
                if value != 0 and self.first_start:
                    self.first_start = False
                    self.mode_entered.set()
                    self.mode_release.wait(2.0)
                return super().mode(value)

        link = DelayedModeLink()
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window._run_clicked()
        self.assertTrue(process_until(self.app, link.mode_entered.is_set))
        self.assertEqual(window.run_btn.text(), "Стоп")
        self.assertTrue(window.run_btn.isEnabled())
        self.assertTrue(window.worker.request_reset())
        window._choose_mode(1)  # must not enqueue a duplicate start
        window._run_clicked()   # Stop while waiting for the start ack
        self.assertTrue(window.run_btn.isEnabled())
        link.mode_release.set()
        window.worker.request_status()
        self.assertTrue(process_until(
            self.app,
            lambda: link.mode_value == 0 and window.active_mode == 0
            and window.run_btn.text() == "Пуск"
            and "status" in link.calls))
        modes = [c for c in link.calls
                 if isinstance(c, tuple) and c[0] == "mode"]
        self.assertEqual(modes, [("mode", 1), ("mode", 0)])
        self.assertNotIn("reset", link.calls)
        self.assertEqual(window.run_btn.text(), "Пуск")
        self.assertTrue(window.run_btn.isEnabled())

        # A new explicit start after confirmed Off is allowed.
        link.calls.clear()
        window._run_clicked()
        self.assertTrue(process_until(
            self.app,
            lambda: link.mode_value == 1 and window.active_mode == 1))
        self.assertIn(("mode", 1), link.calls)

    def test_start_blocked_during_apply_and_draft_revert(self):
        link = ScriptedLink({p.REG_LEGA_WIDTH: 200,
                             p.REG_LEGA_ENABLE: 1})
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window.widgets[p.REG_LEGA_WIDTH].setValue(14.0)  # raw 700
        self.assertFalse(window.run_btn.isEnabled())
        self.assertIn("не применён", window.draft_label.text())
        window._choose_mode(1)
        window._run_clicked()
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "mode"
                             for c in link.calls))
        self.assertIn("Запуск запрещён", window.log.toPlainText())
        self.assertTrue(window.revert_btn.isEnabled())
        window.revert_draft()
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 200)
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 200)
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "set"
                             for c in link.calls))
        self.assertTrue(window.run_btn.isEnabled())

        # Apply in progress blocks On and Test, never queues a deferred start.
        window.widgets[p.REG_LEGA_WIDTH].setValue(14.0)  # 700
        window.widgets[p.REG_LEGB_WIDTH].setValue(8.0)   # 400
        link.block_addr = p.REG_LEGA_WIDTH
        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(self.app, link.started.is_set))
        self.assertFalse(window.run_btn.isEnabled())
        window._choose_mode(1)
        window._choose_mode(2)
        window._run_clicked()
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "mode"
                             for c in link.calls))
        self.assertIn("идёт применение настроек", window.log.toPlainText())
        self.assertTrue(process_until(
            self.app, lambda: window.apply_context is None))
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 700)
        self.assertEqual(link.registers[p.REG_LEGB_WIDTH], 400)
        self.assertTrue(window.run_btn.isEnabled())

    def test_leg_a_draft_mismatch_blocks_start_and_reverts(self):
        link = ScriptedLink({p.REG_LEGA_WIDTH: 10000,
                             p.REG_LEGA_ENABLE: 1})
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window.widgets[p.REG_LEGA_ENABLE].setCurrentIndex(0)
        self.assertEqual(window.draft[p.REG_LEGA_ENABLE], 0)
        self.assertEqual(link.registers[p.REG_LEGA_ENABLE], 1)
        self.assertNotIn("hp0a",
                         [r.key for r in window.timing_strip.shown_rows()])
        self.assertFalse(window.run_btn.isEnabled())
        window._run_clicked()
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "mode"
                             for c in link.calls))
        self.assertIn("черновик не применён", window.log.toPlainText())
        window.revert_draft()
        self.assertEqual(window.draft[p.REG_LEGA_ENABLE], 1)
        self.assertIn("hp0a",
                      [r.key for r in window.timing_strip.shown_rows()])
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "set"
                             for c in link.calls))
        self.assertTrue(window.run_btn.isEnabled())

    def test_start_blocked_when_device_not_ready(self):
        link = ScriptedLink({p.REG_LEGA_WIDTH: 200,
                             p.REG_LEGA_ENABLE: 1})
        link.ready = False
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        self.assertFalse(window.run_btn.isEnabled())
        window._choose_mode(1)
        self.assertFalse(any(c == ("mode", 1) for c in link.calls))
        self.assertIn("контроллер не готов", window.log.toPlainText())
        link.ready = True
        window.worker.request_status()
        self.assertTrue(process_until(
            self.app,
            lambda: window.run_btn.isEnabled() and "status" in link.calls))

    def test_apply_preserves_newer_draft_during_pre_apply_get(self):
        class SlowGetLink(ScriptedLink):
            def __init__(self, regs):
                super().__init__(regs)
                self.block_get = False
                self.get_entered = threading.Event()
                self.get_release = threading.Event()

            def get(self):
                if self.block_get:
                    self.block_get = False
                    self.get_entered.set()
                    self.get_release.wait(2.0)
                return super().get()

        link = SlowGetLink({p.REG_LEGA_WIDTH: 200,
                            p.REG_LEGA_ENABLE: 1})
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window.widgets[p.REG_LEGA_WIDTH].setValue(14.0)  # 700
        link.block_get = True
        window.apply_settings()
        self.assertTrue(process_until(self.app, link.get_entered.is_set))
        link.registers[p.REG_LEGA_WIDTH] = 700  # equals the old target
        window.widgets[p.REG_LEGA_WIDTH].setValue(17.0)  # newer 850
        link.get_release.set()
        self.assertTrue(process_until(
            self.app, lambda: window.apply_context is None))
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 700)
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 850)
        self.assertIn(p.REG_LEGA_WIDTH, window.dirty)
        self.assertFalse(any(isinstance(c, tuple) and c[0] == "set"
                             for c in link.calls))
        self.assertIn("черновик изменён во время проверки",
                      window.log.toPlainText())
        self.assertFalse(window.run_btn.isEnabled())

        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: link.registers[p.REG_LEGA_WIDTH] == 850
            and window.apply_context is None))
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 850)
        self.assertNotIn(p.REG_LEGA_WIDTH, window.dirty)
        self.assertTrue(window.run_btn.isEnabled())

    def test_apply_preserves_newer_draft_during_set(self):
        link = ScriptedLink({p.REG_LEGA_WIDTH: 200,
                             p.REG_LEGA_ENABLE: 1})
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        link.calls.clear()
        window.widgets[p.REG_LEGA_WIDTH].setValue(14.0)  # 700
        link.block_addr = p.REG_LEGA_WIDTH
        window.apply_settings()
        self.assertTrue(process_until(self.app, link.started.is_set))
        window.widgets[p.REG_LEGA_WIDTH].setValue(17.0)  # newer 850
        self.assertTrue(process_until(
            self.app, lambda: window.apply_context is None))
        self.assertEqual(link.registers[p.REG_LEGA_WIDTH], 700)
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 850)
        self.assertIn(p.REG_LEGA_WIDTH, window.dirty)
        self.assertFalse(window.run_btn.isEnabled())

        link.block_addr = None
        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: link.registers[p.REG_LEGA_WIDTH] == 850
            and window.apply_context is None))
        self.assertEqual(window.draft[p.REG_LEGA_WIDTH], 850)
        self.assertNotIn(p.REG_LEGA_WIDTH, window.dirty)
        self.assertTrue(window.run_btn.isEnabled())

    def test_partial_apply_failure_and_recovery(self):
        link = ScriptedLink()
        window = self.make_window(lambda _port: link)
        self.connect(window, "SIM")
        path = self.write_toml(regs={3: 200, 5: 300, 6: 400})
        self.assertTrue(window.load_toml_file(path))
        link.fail_on = 5
        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: window.apply_context is None and
            any(isinstance(c, tuple) and c[:2] == ("set", 5) for c in link.calls)))
        sets = [c for c in link.calls if isinstance(c, tuple) and c[0] == "set"]
        self.assertEqual(sets, [("set", 3, 200), ("set", 5, 300)])
        self.assertEqual(link.registers[3], 200)
        self.assertEqual(link.registers[5], 0)
        self.assertEqual(link.registers[6], 0)
        self.assertIn("Применение:", window.log.toPlainText())
        self.assertNotIn(3, window.dirty)
        self.assertIn(5, window.dirty)
        self.assertIn(6, window.dirty)
        self.assertEqual(window.draft[5], 300)
        self.assertEqual(window.draft[6], 400)

        link.fail_on = None
        link.calls.clear()
        window.apply_settings()
        self.assertTrue(process_until(
            self.app,
            lambda: window.apply_context is None and
            any(isinstance(c, tuple) and c[:2] == ("set", 6) for c in link.calls)))
        self.assertEqual(link.registers[5], 300)
        self.assertEqual(link.registers[6], 400)
        self.assertEqual([c for c in link.calls if isinstance(c, tuple) and c[0] == "set"],
                         [("set", 5, 300), ("set", 6, 400)])

    # --- timing strip --------------------------------------------------------
    def test_timing_strip_live_and_paint(self):
        window = self.make_window(autoload=False)
        self.assertEqual(len(window.timing_strip.timeline.rows), 16)
        self.assertEqual([r.label for r in window.timing_strip.timeline.rows[:4]],
                         ["HP0 A", "HP0 B", "Подложка A", "Подложка B"])
        window.widgets[p.REG_PERIOD].setValue(1000.0)
        window.widgets[p.REG_LEGA_ENABLE].setCurrentIndex(1)
        window.widgets[p.REG_LEGA_WIDTH].setValue(20.0)  # 1000 cycles
        self.assertTrue(window.draft[p.REG_LEGA_WIDTH] == 1000)
        rows = {r.key: r for r in window.timing_strip.timeline.rows}
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 26002)])
        path = self.write_toml(regs={
            p.REG_PERIOD: 450000,
            p.REG_LEGA_ENABLE: 1,
            p.REG_LEGA_WIDTH: 10000,
            p.REG_LEGB_ENABLE: 1,
            p.REG_LEGB_DELAY: 5000,
            p.REG_LEGB_WIDTH: 2000,
            p.ch_enable(2): 1,
            p.ch_delay(2): -12500,
            p.ch_width(2): 500,
        })
        self.assertTrue(window.load_toml_file(path))
        rows = {r.key: r for r in window.timing_strip.timeline.rows}
        self.assertTrue(rows["hp0a"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 35002)])
        # Leg B's request is entirely inside Leg A's window, so the real
        # interlock suppresses B.
        self.assertEqual(rows["hp0b"].segments, ())
        self.assertTrue(rows["ch2"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["ch2"].segments],
                         [(12500, 13000)])
        window.timing_strip.resize(800, window.timing_strip.height())
        image = QImage(800, window.timing_strip.height(),
                       QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        window.timing_strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())
        self.assertNotEqual(image.constBits(), None)

    def test_timing_only_enabled_rows_and_styles(self):
        from gui.signal_style_dialog import SignalStyleDialog
        window = self.make_window(autoload=False)
        path = self.write_toml(regs={
            p.REG_PERIOD: 450000,
            p.REG_LEGA_ENABLE: 1,
            p.REG_LEGA_WIDTH: 10000,
            p.REG_LEGB_ENABLE: 1,
            p.REG_LEGB_DELAY: 5000,
            p.REG_LEGB_WIDTH: 2000,
            p.ch_enable(2): 1,
            p.ch_delay(2): -12500,
            p.ch_width(2): 500,
        })
        self.assertTrue(window.load_toml_file(path))
        self.app.processEvents()
        strip = window.timing_strip
        panel = window.timing_panel
        # Disabled channels stay in the geometry but are not drawn.
        self.assertEqual(len(strip.timeline.rows), 16)
        self.assertEqual([r.label for r in strip.shown_rows()],
                         ["HP0 A", "HP0 B", "CH2"])
        self.assertEqual(strip.style_for(strip.timeline.rows[0]),
                         ("#c040ff", 1.6))
        self.assertTrue(panel.style_btn.isEnabled())
        strip.resize(800, strip.minimumHeight())
        x0, x1, _top, bottom = strip._plot_bounds()
        self.assertEqual((x0, x1), (84.0, 788.0))
        self.assertAlmostEqual(bottom, strip.height() - 8.0, places=3)
        image = QImage(800, strip.height(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())

        # The dialog lists every signal and edits colour/width.
        all_rows = strip.timeline.rows
        dialog = SignalStyleDialog(all_rows, strip.signal_styles(all_rows))
        self.assertEqual(dialog.table.rowCount(), 16)
        self.assertEqual(dialog.table.item(2, 0).text(), "Подложка A")
        dialog.set_color("ch2", "#112233")
        dialog.set_width("ch2", 3.0)
        styles = dialog.styles()
        self.assertEqual(styles["ch2"], ("#112233", 3.0))
        panel.apply_signal_styles(styles)
        ch2 = {r.key: r for r in strip.timeline.rows}["ch2"]
        self.assertEqual(strip.style_for(ch2), ("#112233", 3.0))
        stored = json.loads(self.settings.value("ui/signal_styles"))
        self.assertEqual(stored["ch2"], ["#112233", 3.0])

        # Reset returns Kingst colours and removes the custom override.
        dialog.reset_defaults()
        self.assertEqual(dialog.styles()["ch2"], ("#d35400", 1.6))
        panel.apply_signal_styles(dialog.styles())
        self.assertEqual(strip.style_for(ch2), ("#d35400", 1.6))
        self.assertFalse(strip.custom_signal_styles())

        # The button passes every row and the shared settings to the dialog.
        captured = {}

        class FakeDialog:
            def __init__(self, rows, styles, parent=None, *, settings=None):
                captured["rows"] = [r.key for r in rows]
                captured["settings"] = settings
                self._styles = styles

            def exec(self):
                return QDialog.DialogCode.Accepted

            def styles(self):
                return self._styles

        with patch("gui.timing_strip.SignalStyleDialog", FakeDialog):
            panel.edit_signal_styles()
        self.assertEqual(len(captured["rows"]), 16)
        self.assertIs(captured["settings"], self.settings)

        # The dialog geometry is kept in QSettings.
        geo = SignalStyleDialog(all_rows, strip.signal_styles(all_rows),
                                settings=self.settings)
        geo.resize(520, 360)
        geo.done(QDialog.DialogCode.Rejected)
        restored = SignalStyleDialog(all_rows, strip.signal_styles(all_rows),
                                     settings=self.settings)
        self.assertEqual(restored.size(), QSize(520, 360))

        # Custom style survives a restart through QSettings.
        panel.apply_signal_styles({"ch2": ("#112233", 3.0)})
        self.window.close()
        self.app.processEvents()
        self.window = None
        window2 = self.make_window(autoload=False)
        self.assertTrue(window2.load_toml_file(path))
        self.app.processEvents()
        strip2 = window2.timing_strip
        ch2_row = {r.key: r for r in strip2.timeline.rows}["ch2"]
        self.assertEqual(strip2.style_for(ch2_row), ("#112233", 3.0))
        self.assertTrue(window2.timing_panel.style_btn.isEnabled())

    def test_timing_no_enabled_rows_message(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(1000.0)
        self.app.processEvents()
        strip = window.timing_strip
        self.assertEqual(strip.shown_rows(), ())
        # Style can be preset for every channel; fitting needs activity.
        self.assertTrue(window.timing_panel.style_btn.isEnabled())
        self.assertFalse(window.timing_panel.bounds_btn.isEnabled())
        strip.resize(800, strip.minimumHeight())
        image = QImage(800, strip.height(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())

    def test_timing_cursor_follows_mouse_and_readout(self):
        window = self.make_window(autoload=False)
        strip = window.timing_strip
        panel = window.timing_panel
        window.widgets[p.REG_PERIOD].setValue(1000.0)  # 1 ms -> 50 000 cycles
        window.widgets[p.REG_LEGA_ENABLE].setCurrentIndex(1)
        window.widgets[p.REG_LEGA_WIDTH].setValue(20.0)
        self.app.processEvents()
        strip.resize(800, strip.minimumHeight())
        self.assertEqual(strip._plot_bounds()[:2], (84.0, 788.0))

        def move(x, y):
            event = QMouseEvent(
                QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier)
            strip.mouseMoveEvent(event)

        def move_fraction(fx, fy):
            x0, x1, top, bottom = strip._plot_bounds()
            move(x0 + fx * (x1 - x0), top + fy * (bottom - top))

        # Full period: zero is the Leg A start, left values are negative.
        move_fraction(0.5, 0.5)
        self.assertAlmostEqual(strip.cursor_cycles(), 25000, delta=20)
        self.assertAlmostEqual(strip.cursor_us(), 0.0, delta=0.3)
        move_fraction(0.0, 0.0)
        self.assertEqual(strip.cursor_cycles(), 0)
        self.assertEqual(strip.cursor_us(), -500.0)
        move_fraction(1.0, 1.0)
        self.assertEqual(strip.cursor_cycles(), 50000)
        self.assertEqual(strip.cursor_us(), 500.0)

        # Hovering inside the plot adds the cursor line and time badge.
        x0, x1, _top, _bottom = strip._plot_bounds()
        strip.cursor_x = (x0 + x1) / 2.0
        with_cursor = QImage(800, strip.height(),
                             QImage.Format.Format_ARGB32)
        with_cursor.fill(0)
        painter = QPainter(with_cursor)
        strip.render(painter)
        painter.end()
        strip.cursor_x = None
        without_cursor = QImage(800, strip.height(),
                                QImage.Format.Format_ARGB32)
        without_cursor.fill(0)
        painter = QPainter(without_cursor)
        strip.render(painter)
        painter.end()
        self.assertNotEqual(with_cursor, without_cursor)

        # Zoomed and scrolled window: readout is signed relative to Leg A.
        panel.zoom_slider.setValue(10)
        self.app.processEvents()
        self.assertEqual(strip.view_window(), (22500, 5000))
        move_fraction(0.5, 0.5)
        self.assertAlmostEqual(strip.cursor_cycles(), 25000, delta=10)
        self.assertAlmostEqual(strip.cursor_us(), 0.0, delta=0.2)
        move_fraction(0.0, 0.0)
        self.assertEqual(strip.cursor_cycles(), 22500)
        self.assertAlmostEqual(strip.cursor_us(), -50.0, delta=0.2)
        move_fraction(1.0, 1.0)
        self.assertEqual(strip.cursor_cycles(), 27500)
        self.assertAlmostEqual(strip.cursor_us(), 50.0, delta=0.2)

        # The label column and leaving the widget clear the cursor.
        x0, _x1, top, bottom = strip._plot_bounds()
        move(x0 - 5.0, (top + bottom) / 2.0)
        self.assertIsNone(strip.cursor_cycles())
        move_fraction(0.5, 0.5)
        self.assertIsNotNone(strip.cursor_cycles())
        strip.leaveEvent(QEvent(QEvent.Type.Leave))
        self.assertIsNone(strip.cursor_cycles())
        self.assertIsNone(strip.cursor_us())

        # Reset restores the full period; the right edge maps to +500 us.
        panel.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(strip.view_window(), (0, 50000))
        move_fraction(1.0, 1.0)
        self.assertEqual(strip.cursor_cycles(), 50000)
        self.assertEqual(strip.cursor_us(), 500.0)

        # An invalid period never paints a cursor.
        strip.set_registers({p.REG_PERIOD: -1})
        move_fraction(0.5, 0.5)
        self.assertIsNone(strip.cursor_cycles())
        image = QImage(800, strip.height(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())

    def test_timing_strip_vertical_stretch(self):
        window = self.make_window(autoload=False)
        strip = window.timing_strip
        panel = window.timing_panel
        self.assertEqual(strip.sizePolicy().verticalPolicy(),
                         QSizePolicy.Policy.Expanding)
        self.assertEqual(panel.sizePolicy().verticalPolicy(),
                         QSizePolicy.Policy.Expanding)
        self.assertEqual(strip.minimumHeight(), strip.sizeHint().height())
        strip.resize(800, strip.minimumHeight())
        _top, base_row = strip._row_metrics(16)
        tall = strip.minimumHeight() + 320
        strip.resize(800, tall)
        self.assertEqual(strip.height(), tall)
        _top, tall_row = strip._row_metrics(16)
        self.assertGreater(tall_row, base_row)
        image = QImage(800, tall, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())

        window.resize(900, 950)
        window.tabs.setCurrentIndex(3)
        window.show()
        self.app.processEvents()
        self.assertGreater(strip.height(), strip.minimumHeight())
        window.close()
        self.app.processEvents()
        self.window = None

    def test_timing_zoom_scroll_and_reset(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(1000.0)  # 1 ms = 50 000 cycles
        window.widgets[p.REG_LEGA_WIDTH].setValue(20.0)
        panel = window.timing_panel
        self.assertEqual(panel.zoom_slider.minimum(), 1)
        self.assertEqual(panel.zoom_slider.maximum(), 64)
        self.assertEqual(panel.zoom(), 1)
        self.assertEqual(panel.zoom_label.text(), "×1")
        self.assertFalse(panel.scroll.isEnabled())
        self.assertEqual(panel.strip.view_window(), (0, 50000))
        self.assertEqual(panel.left_slider.value(), -25000)
        self.assertEqual(panel.right_slider.value(), 25000)
        self.assertAlmostEqual(panel.left_spin.value(), -500.0)
        self.assertAlmostEqual(panel.right_spin.value(), 500.0)

        panel.zoom_slider.setValue(10)
        self.app.processEvents()
        self.assertEqual(panel.zoom(), 10)
        self.assertEqual(panel.zoom_label.text(), "×10")
        self.assertTrue(panel.scroll.isEnabled())
        self.assertAlmostEqual(panel.strip.zoom, 10.0)
        # Zoom keeps the previous view centre: 50000 / 2 -> window 22500..27500.
        self.assertEqual(panel.strip.view_window(), (22500, 5000))
        self.assertAlmostEqual(panel.left_spin.value(), -50.0)
        self.assertAlmostEqual(panel.right_spin.value(), 50.0)

        panel.scroll.setValue(250)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (11250, 5000))
        self.assertAlmostEqual(panel.strip.scroll_fraction, 0.25)
        # The window is entirely left of Leg A, both boundaries are negative.
        self.assertAlmostEqual(panel.left_spin.value(), -275.0)
        self.assertAlmostEqual(panel.right_spin.value(), -175.0)

        panel.strip.resize(800, panel.strip.height())
        image = QImage(800, panel.strip.height(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        panel.strip.render(painter)
        painter.end()
        self.assertFalse(image.isNull())

        panel.set_view(999, 9.0)
        self.assertEqual(panel.zoom(), 64)
        self.assertAlmostEqual(panel.scroll_fraction(), 1.0)
        self.assertEqual(panel.strip.view_window(),
                         visible_window(50000, 64, 1.0))

        panel.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.zoom(), 1)
        self.assertEqual(panel.scroll.value(), 0)
        self.assertFalse(panel.scroll.isEnabled())
        self.assertEqual(panel.strip.view_window(), (0, 50000))
        self.assertAlmostEqual(panel.left_spin.value(), -500.0)
        self.assertAlmostEqual(panel.right_spin.value(), 500.0)

    def test_timing_center_on_start(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(10000.0)  # 10 ms full period
        window.widgets[p.REG_LEGA_WIDTH].setValue(20.0)
        self.app.processEvents()
        panel = window.timing_panel
        self.assertEqual(panel.center_btn.text(), "Центр по запуску")
        self.assertEqual(panel.strip.timeline.period_cycles, 500000)
        self.assertEqual(panel.strip.view_window(), (0, 500000))
        self.assertAlmostEqual(panel.left_us(), -500.0)
        self.assertAlmostEqual(panel.right_us(), 9500.0)

        # At 1x the button selects -500..+500 us around the Leg A start.
        panel.center_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (0, 50000))
        self.assertAlmostEqual(panel.zoom(), 10.0)
        self.assertEqual(panel.zoom_label.text(), "×10")
        self.assertAlmostEqual(panel.left_us(), -500.0)
        self.assertAlmostEqual(panel.right_us(), 500.0)
        self.assertAlmostEqual(panel.left_spin.value(), -500.0)
        self.assertAlmostEqual(panel.right_spin.value(), 500.0)
        self.assertEqual(panel.scroll.value(), 0)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_zoom")), 10.0)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_scroll")), 0.0, places=3)

        # Zoomed view keeps its span; scrolling away is undone by centering.
        panel.zoom_slider.setValue(20)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (12500, 25000))
        self.assertAlmostEqual(panel.left_us(), -250.0)
        self.assertAlmostEqual(panel.right_us(), 250.0)
        panel.scroll.setValue(800)
        self.app.processEvents()
        self.assertNotEqual(panel.strip.view_window(), (12500, 25000))
        panel.center_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (12500, 25000))
        self.assertAlmostEqual(panel.zoom(), 20.0)
        self.assertEqual(panel.zoom_label.text(), "×20")
        self.assertEqual(panel.scroll.value(), 26)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_zoom")), 20.0)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_scroll")), 0.026, places=3)

        # Near the period start a span wider than 1000 us clamps to 0.
        panel.set_view(2, 1.0, emit=True)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (250000, 250000))
        panel.center_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (0, 250000))
        self.assertAlmostEqual(panel.left_us(), -500.0)
        self.assertAlmostEqual(panel.right_us(), 4500.0)

    def test_timing_signal_bounds_button(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(10000.0)  # 10 ms = 500 000 cycles
        panel = window.timing_panel
        self.assertEqual(panel.bounds_btn.text(), "По границам сигнала")
        self.assertFalse(panel.bounds_btn.isEnabled())
        window.widgets[p.REG_LEGA_ENABLE].setCurrentIndex(1)
        window.widgets[p.REG_LEGA_WIDTH].setValue(200.0)  # 10 000 cycles
        self.app.processEvents()
        self.assertTrue(panel.bounds_btn.isEnabled())

        # From the full period the button zooms to the HP0 A pulse
        # (25 002..35 002 cycles) with a 5 % margin: 24 502..35 502.
        panel.reset_btn.click()
        self.assertEqual(panel.strip.view_window(), (0, 500000))
        panel.bounds_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (24502, 11000))
        self.assertAlmostEqual(panel.left_us(), -9.96, places=2)
        self.assertAlmostEqual(panel.right_us(), 210.04, places=2)
        self.assertAlmostEqual(panel.zoom(), 500000 / 11000.0, places=4)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_zoom")),
            500000 / 11000.0, places=4)

        # Without enabled signals with activity the button is disabled.
        window.widgets[p.REG_LEGA_ENABLE].setCurrentIndex(0)
        self.app.processEvents()
        self.assertFalse(panel.bounds_btn.isEnabled())

    def test_timing_zoom_settings_persist(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(1000.0)
        window.timing_panel.set_view(16, 0.25, emit=True)
        self.assertEqual(int(self.settings.value("ui/timing_zoom", 1)), 16)
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_scroll", 0.0)), 0.25,
            places=3)
        start, span = window.timing_strip.view_window()
        left_expected = (start - 25000) / 50.0
        right_expected = (start + span - 25000) / 50.0
        window.close()
        self.app.processEvents()
        self.window = None

        window2 = self.make_window(autoload=False)
        self.assertEqual(window2.timing_panel.zoom(), 16)
        self.assertAlmostEqual(window2.timing_panel.scroll_fraction(), 0.25,
                               places=2)
        self.assertAlmostEqual(window2.timing_strip.zoom, 16.0)
        self.assertAlmostEqual(window2.timing_strip.scroll_fraction, 0.25)
        self.assertAlmostEqual(window2.timing_panel.left_us(), left_expected,
                               places=1)
        self.assertAlmostEqual(window2.timing_panel.right_us(), right_expected,
                               places=1)

    def test_timing_signed_bounds_and_persist(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(10000.0)  # 10 ms = 500 000 cycles
        panel = window.timing_panel
        self.assertEqual(panel.strip.view_window(), (0, 500000))
        self.assertTrue(panel.left_slider.isEnabled())
        self.assertTrue(panel.right_slider.isEnabled())
        self.assertEqual(panel.left_slider.value(), -25000)
        self.assertEqual(panel.right_slider.value(), 475000)
        self.assertAlmostEqual(panel.left_spin.value(), -500.0)
        self.assertAlmostEqual(panel.right_spin.value(), 9500.0)
        self.assertAlmostEqual(panel.left_us(), -500.0)
        self.assertAlmostEqual(panel.right_us(), 9500.0)

        # "До +1200 мкс": right edge relative to Leg A, fractional zoom.
        panel.right_spin.setValue(1200.0)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (0, 85000))
        self.assertAlmostEqual(panel.left_us(), -500.0)
        self.assertAlmostEqual(panel.right_us(), 1200.0)
        self.assertAlmostEqual(panel.zoom(), 500000 / 85000.0, places=4)
        self.assertEqual(panel.zoom_label.text(), "×5.88")
        self.assertEqual(panel.zoom_slider.value(), 6)
        self.assertEqual(panel.right_slider.value(), 60000)

        # "От -200 мкс": left edge relative to zero, right edge preserved.
        panel.left_spin.setValue(-200.0)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (15000, 70000))
        self.assertAlmostEqual(panel.left_us(), -200.0)
        self.assertAlmostEqual(panel.right_us(), 1200.0)
        self.assertAlmostEqual(panel.zoom(), 500000 / 70000.0, places=4)
        self.assertEqual(panel.zoom_label.text(), "×7.14")
        self.assertEqual(panel.left_slider.value(), -10000)
        self.assertEqual(panel.left_spin.value(), -200.0)

        # Scrolling moves the window and updates both signed boundaries.
        panel.scroll.setValue(500)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (215000, 70000))
        self.assertAlmostEqual(panel.left_us(), 3800.0)
        self.assertAlmostEqual(panel.right_us(), 5200.0)
        self.assertAlmostEqual(panel.left_spin.value(), 3800.0, places=2)
        self.assertAlmostEqual(panel.right_spin.value(), 5200.0, places=2)

        # Right edge left of the current start resets to the beginning.
        panel.right_spin.setValue(2000.0)
        self.app.processEvents()
        self.assertEqual(panel.strip.view_window(), (0, 125000))
        self.assertAlmostEqual(panel.zoom(), 4.0)
        self.assertEqual(panel.zoom_label.text(), "×4")

        # Left edge cannot leave less than the minimum span.
        panel.left_spin.setValue(1900.0)
        self.app.processEvents()
        start, span = panel.strip.view_window()
        self.assertEqual(span, visible_window(500000, 64, 0.0)[1])
        self.assertEqual(start, 117188)
        self.assertAlmostEqual(panel.right_us(), 2000.0)

        # "До" clamps to the minimum span and its minimum signed value.
        panel.reset_btn.click()
        self.app.processEvents()
        panel.right_spin.setValue(-400.0)
        self.app.processEvents()
        start, span = panel.strip.view_window()
        self.assertEqual(span, visible_window(500000, 64, 0.0)[1])
        self.assertEqual(start, 0)
        self.assertAlmostEqual(panel.right_spin.value(), -343.76, places=2)

        # Fractional zoom and signed boundaries survive a restart.
        panel.reset_btn.click()
        self.app.processEvents()
        panel.right_spin.setValue(1200.0)
        panel.left_spin.setValue(-200.0)
        self.app.processEvents()
        expected_start, expected_span = 15000, 70000
        window.close()
        self.app.processEvents()
        self.window = None
        self.assertAlmostEqual(
            float(self.settings.value("ui/timing_zoom")),
            500000 / expected_span, places=4)
        window2 = self.make_window(autoload=False)
        window2.widgets[p.REG_PERIOD].setValue(10000.0)
        self.app.processEvents()
        start2, span2 = window2.timing_strip.view_window()
        self.assertAlmostEqual(start2, expected_start, delta=2)
        self.assertAlmostEqual(span2, expected_span, delta=2)
        self.assertAlmostEqual(window2.timing_panel.left_us(), -200.0,
                               places=1)
        self.assertAlmostEqual(window2.timing_panel.right_us(), 1200.0,
                               places=1)
        self.assertAlmostEqual(window2.timing_panel.zoom(),
                               500000 / expected_span, places=3)

    def test_leg_a_enable_controls_strip_and_toml(self):
        window = self.make_window(autoload=False)
        window.widgets[p.REG_PERIOD].setValue(1000.0)
        window.widgets[p.REG_LEGA_WIDTH].setValue(20.0)
        enable = window.widgets[p.REG_LEGA_ENABLE]
        self.assertIsInstance(enable, QComboBox)
        enable.setCurrentIndex(1)
        self.assertEqual(window.draft[p.REG_LEGA_ENABLE], 1)
        rows = {r.key: r for r in window.timing_strip.timeline.rows}
        self.assertTrue(rows["hp0a"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 26002)])
        enable.setCurrentIndex(0)
        self.assertEqual(window.draft[p.REG_LEGA_ENABLE], 0)
        rows = {r.key: r for r in window.timing_strip.timeline.rows}
        self.assertFalse(rows["hp0a"].enabled)
        self.assertEqual(rows["hp0a"].segments, ())

        path = self.write_toml("leg_a.toml", regs={48: 1}, port="COM9")
        self.assertTrue(window.load_toml_file(path))
        rows = {r.key: r for r in window.timing_strip.timeline.rows}
        self.assertTrue(rows["hp0a"].enabled)
        out = Path(self.tmp.name) / "leg_a_saved.toml"
        self.assertTrue(window.save_toml_file(out))
        self.assertIn("48 = 1", out.read_text(encoding="utf-8"))
        bad = self.write_toml("leg_a_bad.toml", body="[registers]\n48 = 2\n")
        self.assertFalse(window.load_toml_file(bad))
        self.assertEqual(window.draft[p.REG_LEGA_ENABLE], 1)
        out_of_range = self.write_toml("leg_a_addr.toml", body="[registers]\n49 = 1\n")
        self.assertFalse(window.load_toml_file(out_of_range))

    def test_tabs_layout_and_persist(self):
        window = self.make_window(autoload=False)
        self.assertEqual(window.tabs.count(), 5)
        self.assertEqual(
            [window.tabs.tabText(i) for i in range(window.tabs.count())],
            ["Общие настройки", "HP0 · катод (J10)", "HP1 · подложка (J11)",
             "Каналы CH0…CH11", "Сигналы за период"])
        self.assertTrue(window.tabs.widget(0).isAncestorOf(
            window.widgets[p.REG_PERIOD]))
        self.assertFalse(window.tabs.widget(0).isAncestorOf(
            window.widgets[p.REG_LEGA_WIDTH]))
        self.assertTrue(window.tabs.widget(1).isAncestorOf(
            window.widgets[p.REG_LEGA_ENABLE]))
        self.assertTrue(window.tabs.widget(1).isAncestorOf(
            window.widgets[p.REG_LEGA_WIDTH]))
        self.assertTrue(window.tabs.widget(1).isAncestorOf(
            window.widgets[p.REG_LEGB_ENABLE]))
        self.assertTrue(window.tabs.widget(2).isAncestorOf(
            window.widgets[p.REG_ANODE_DEADTIME]))
        self.assertTrue(window.tabs.widget(3).isAncestorOf(window.ch_table))
        self.assertTrue(window.tabs.widget(4).isAncestorOf(
            window.timing_panel))
        window.tabs.setCurrentIndex(4)
        self.app.processEvents()
        window.close()
        self.app.processEvents()
        self.window = None
        self.assertEqual(int(self.settings.value("ui/tab_index", 0)), 4)
        window2 = self.make_window(autoload=False)
        self.assertEqual(window2.tabs.currentIndex(), 4)

    def test_qt_platform_env_sanitize(self):
        from gui.__main__ import sanitize_qt_platform

        env = {"QT_QPA_PLATFORM": "offscreen "}
        self.assertEqual(sanitize_qt_platform(env), "offscreen")
        self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")
        env = {"QT_QPA_PLATFORM": "  "}
        self.assertIsNone(sanitize_qt_platform(env))
        self.assertNotIn("QT_QPA_PLATFORM", env)
        env = {"QT_QPA_PLATFORM": "wayland"}
        self.assertIsNone(sanitize_qt_platform(env, os_name="nt"))
        self.assertNotIn("QT_QPA_PLATFORM", env)
        env = {"QT_QPA_PLATFORM": "wayland"}
        self.assertEqual(sanitize_qt_platform(env, os_name="posix"), "wayland")
        self.assertIsNone(sanitize_qt_platform({}))


if __name__ == "__main__":
    unittest.main()
