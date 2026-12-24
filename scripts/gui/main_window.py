"""Main HiPIMS GUI window: settings, run/test buttons, errors and log."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from hipims import protocol as p
from hipims.link import HipimsLink, LinkError, autodetect_port, list_serial_ports
from hipims.sim import SimHipims, LoopbackLink

from .errors_dialog import ErrorsDialog

ICON_DIR = Path(__file__).parent / "icons"

# kind: enable | us | us_period | ns_deadtime
FIELDS: list[tuple[str, int, str]] = [
    ("Period (HP0)", p.REG_PERIOD, "us_period"),
    ("Leg A width", p.REG_LEGA_WIDTH, "us"),
    ("Leg B enable", p.REG_LEGB_ENABLE, "enable"),
    ("Leg B delay", p.REG_LEGB_DELAY, "us"),
    ("Leg B width", p.REG_LEGB_WIDTH, "us"),
]
ANODE_FIELDS: list[tuple[str, int, str]] = [
    ("Anode enable", p.REG_ANODE_ENABLE, "enable"),
    ("Anode period", p.REG_ANODE_PERIOD, "us"),
    ("Anode delay", p.REG_ANODE_DELAY, "us"),
    ("Anode duration", p.REG_ANODE_DURATION, "us"),
    ("Anode deadtime", p.REG_ANODE_DEADTIME, "ns_deadtime"),
]

DELAY_MIN_US = p.DELAY_MIN / 50.0
DELAY_MAX_US = p.DELAY_MAX / 50.0
WIDTH_MAX_US = p.WIDTH_MAX / 50.0
PERIOD_MIN_US = 1000.0
PERIOD_MAX_US = p.WIDTH_MAX / 50.0


def make_field(kind: str):
    if kind == "enable":
        box = QComboBox()
        box.addItems(["Off", "On"])
        return box
    spin = QDoubleSpinBox()
    spin.setDecimals(2)
    if kind == "us_period":
        spin.setRange(PERIOD_MIN_US, PERIOD_MAX_US)
    elif kind == "us":
        spin.setRange(DELAY_MIN_US, DELAY_MAX_US)
    elif kind == "ns_deadtime":
        spin.setRange(0.0, 2000.0)
        spin.setSingleStep(20.0)
    return spin


def raw_from_field(kind: str, widget) -> int:
    if kind == "enable":
        return widget.currentIndex()
    value = widget.value()
    if kind == "ns_deadtime":
        return round(value / 20.0)
    raw = round(value * 50.0)
    if kind == "us_period":
        raw -= p.PERIOD_OFFSET
    return raw


def set_field_value(kind: str, widget, raw: int) -> None:
    if kind == "enable":
        widget.setCurrentIndex(1 if raw == 1 else 0)
    elif kind == "ns_deadtime":
        widget.setValue(raw * 20.0)
    elif kind == "us_period":
        widget.setValue((raw + p.PERIOD_OFFSET) / 50.0)
    else:
        widget.setValue(raw / 50.0)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("HiPIMS Controller v099")
        self.link = None
        self.device = None
        self.values: dict[int, int] = {}
        self.fields: dict[int, QWidget] = {}
        self.errors_dialog = ErrorsDialog(self)

        self._build_toolbar()
        self._build_log()
        self._build_body()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_status)
        self.timer.start(500)

    # --- UI -----------------------------------------------------------------
    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Управление")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        toolbar.addWidget(QLabel("Порт: "))
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.addItem("AUTO")
        self.port_combo.addItem("SIM")
        self.port_combo.addItems(self._list_ports())
        toolbar.addWidget(self.port_combo)

        self.refresh_ports_btn = QPushButton("Порты")
        self.refresh_ports_btn.clicked.connect(self._refresh_ports)
        toolbar.addWidget(self.refresh_ports_btn)

        self.connect_btn = QPushButton("Подключить")
        self.connect_btn.clicked.connect(self.toggle_connect)
        toolbar.addWidget(self.connect_btn)

        toolbar.addSeparator()

        self.start_btn = QPushButton("Пуск")
        self.start_btn.setIcon(self._icon("play"))
        self.start_btn.clicked.connect(lambda: self.set_mode(1))
        toolbar.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Стоп")
        self.stop_btn.setIcon(self._icon("stop"))
        self.stop_btn.clicked.connect(lambda: self.set_mode(0))
        toolbar.addWidget(self.stop_btn)

        self.test_btn = QPushButton("Тест")
        self.test_btn.setIcon(self._icon("test"))
        self.test_btn.clicked.connect(lambda: self.set_mode(2))
        toolbar.addWidget(self.test_btn)

        self.test_stop_btn = QPushButton("Тест-стоп")
        self.test_stop_btn.setIcon(self._icon("test_stop"))
        self.test_stop_btn.clicked.connect(lambda: self.set_mode(0))
        toolbar.addWidget(self.test_stop_btn)

        toolbar.addSeparator()

        errors_btn = QPushButton("Ошибки")
        errors_btn.clicked.connect(self.show_errors)
        toolbar.addWidget(errors_btn)

        save_btn = QPushButton("Сохранить TOML")
        save_btn.clicked.connect(self.save_toml)
        toolbar.addWidget(save_btn)
        load_btn = QPushButton("Загрузить TOML")
        load_btn.clicked.connect(self.load_toml)
        toolbar.addWidget(load_btn)

    def _build_body(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)

        hp0 = QGroupBox("HP0 · катод (J10)")
        form0 = QFormLayout(hp0)
        self._add_fields(form0, FIELDS)

        hp1 = QGroupBox("HP1 · анод (J11)")
        form1 = QFormLayout(hp1)
        self._add_fields(form1, ANODE_FIELDS)

        channels = QGroupBox("Каналы CH0…CH11")
        ch_layout = QVBoxLayout(channels)
        self.ch_table = QTableWidget(12, 3)
        self.ch_table.setHorizontalHeaderLabels(["Enable", "Delay, µs", "Width, µs"])
        self.ch_widgets: dict[int, tuple[QComboBox, QDoubleSpinBox, QDoubleSpinBox]] = {}
        for ch in range(12):
            enable = QComboBox()
            enable.addItems(["Off", "On"])
            delay = QDoubleSpinBox()
            delay.setDecimals(2)
            delay.setRange(DELAY_MIN_US, DELAY_MAX_US)
            width = QDoubleSpinBox()
            width.setDecimals(2)
            width.setRange(0.0, WIDTH_MAX_US)
            self.ch_table.setCellWidget(ch, 0, enable)
            self.ch_table.setCellWidget(ch, 1, delay)
            self.ch_table.setCellWidget(ch, 2, width)
            self.ch_widgets[ch] = (enable, delay, width)
        ch_layout.addWidget(self.ch_table)

        apply_btn = QPushButton("Применить настройки")
        apply_btn.clicked.connect(self.apply_settings)

        row = QHBoxLayout()
        row.addWidget(hp0)
        row.addWidget(hp1)
        root.addLayout(row)
        root.addWidget(channels)
        root.addWidget(apply_btn)

        self.status_label = QLabel("Не подключено")
        root.addWidget(self.status_label)
        root.addWidget(self.log)

        self.setCentralWidget(central)

    def _build_log(self) -> None:
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.appendPlainText("Журнал готов.")

    def _add_fields(self, form: QFormLayout, specs) -> None:
        for label, addr, kind in specs:
            widget = make_field(kind)
            self.fields[addr] = widget
            form.addRow(label, widget)

    def _icon(self, name: str) -> QIcon:
        path = ICON_DIR / f"{name}.svg"
        if path.exists():
            return QIcon(str(path))
        return QIcon()

    @staticmethod
    def _list_ports() -> list[str]:
        try:
            return list_serial_ports()
        except Exception:
            return []

    def _refresh_ports(self) -> None:
        current = self.port_combo.currentText().strip()
        self.port_combo.clear()
        self.port_combo.addItem("AUTO")
        self.port_combo.addItem("SIM")
        ports = self._list_ports()
        self.port_combo.addItems(ports)
        if current:
            self.port_combo.setEditText(current)
        self.log.appendPlainText("Порты: " + (", ".join(ports) if ports else "не найдены"))

    # --- link ---------------------------------------------------------------
    def toggle_connect(self) -> None:
        if self.link is not None:
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        port = self.port_combo.currentText().strip()
        try:
            if port.upper() == "SIM":
                self.device = SimHipims()
                self.link = LoopbackLink(self.device)
            else:
                if port.upper() in ("", "AUTO"):
                    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                    try:
                        detected = autodetect_port()
                    finally:
                        QApplication.restoreOverrideCursor()
                    if detected is None:
                        self.log.appendPlainText("Автоопределение: контроллер не найден.")
                        QMessageBox.warning(
                            self, "Подключение",
                            "Контроллер HiPIMS не найден ни на одном COM-порте.")
                        return
                    port = detected
                    self.port_combo.setEditText(port)
                    self.log.appendPlainText(f"Найден порт: {port}")
                self.device = None
                self.link = HipimsLink(port)
        except Exception as exc:
            QMessageBox.critical(self, "Подключение", str(exc))
            return
        self.connect_btn.setText("Отключить")
        self.log.appendPlainText(f"Подключено: {port}")
        self.refresh_values()

    def _disconnect(self) -> None:
        if self.link is not None and hasattr(self.link, "close"):
            try:
                self.link.close()
            except Exception:
                pass
        self.link = None
        self.device = None
        self.connect_btn.setText("Подключить")
        self.status_label.setText("Не подключено")
        self.log.appendPlainText("Отключено.")

    def refresh_values(self) -> None:
        if self.link is None:
            return
        try:
            state, regs = self.link.get()
        except LinkError as exc:
            self.log.appendPlainText(f"GET: {exc}")
            return
        self.values = dict(regs)
        for addr, kind, _ in [(a, k, l) for l, a, k in FIELDS + ANODE_FIELDS]:
            if addr in self.values:
                set_field_value(kind, self.fields[addr], self.values[addr])
        for ch in range(12):
            enable, delay, width = self.ch_widgets[ch]
            enable.setCurrentIndex(1 if self.values.get(p.ch_enable(ch)) == 1 else 0)
            delay.setValue(self.values.get(p.ch_delay(ch), 0) / 50.0)
            width.setValue(self.values.get(p.ch_width(ch), 0) / 50.0)
        self.errors_dialog.update_state(state)
        self.status_label.setText(f"{state['mode_name']} · ready={state['ready']}")

    def apply_settings(self) -> None:
        if self.link is None:
            QMessageBox.information(self, "Применить", "Сначала подключитесь.")
            return
        pending = []
        for addr, widget in self.fields.items():
            kind = next(k for _l, a, k in FIELDS + ANODE_FIELDS if a == addr)
            raw = raw_from_field(kind, widget)
            if self.values.get(addr) != raw:
                pending.append((addr, raw))
        for ch in range(12):
            enable, delay, width = self.ch_widgets[ch]
            for addr, raw in (
                (p.ch_enable(ch), enable.currentIndex()),
                (p.ch_delay(ch), round(delay.value() * 50.0)),
                (p.ch_width(ch), round(width.value() * 50.0)),
            ):
                if self.values.get(addr) != raw:
                    pending.append((addr, raw))
        if not pending:
            self.log.appendPlainText("Нет изменений для применения.")
            return
        for addr, raw in pending:
            try:
                self.link.set_register(addr, raw)
                self.values[addr] = raw
                self.log.appendPlainText(f"SET {addr} = {raw}")
            except (LinkError, RuntimeError) as exc:
                self.log.appendPlainText(f"SET {addr}: {exc}")
                return
        self.log.appendPlainText("Настройки применены.")

    def set_mode(self, mode: int) -> None:
        if self.link is None:
            QMessageBox.information(self, "Режим", "Сначала подключитесь.")
            return
        try:
            state = self.link.mode(mode)
        except (LinkError, RuntimeError) as exc:
            self.log.appendPlainText(f"MODE {mode}: {exc}")
            return
        self._update_state(state)
        self.log.appendPlainText(f"Режим: {state['mode_name']}")

    def poll_status(self) -> None:
        if self.link is None:
            return
        try:
            state = self.link.status()
        except (LinkError, RuntimeError) as exc:
            self.log.appendPlainText(f"STATUS: {exc}")
            return
        self._update_state(state)

    def _update_state(self, state: dict) -> None:
        self.errors_dialog.update_state(state)
        flags = []
        if not state["settings_ok"]:
            flags.append("D!")
        if state["fault_a"] or state["fault_b"]:
            flags.append("FLT")
        if state["tx_failures"]:
            flags.append("S!")
        if not state["ready"]:
            flags.append("!link")
        self.status_label.setText(
            f"{state['mode_name']} · ready={state['ready']} · " +
            (" ".join(flags) if flags else "OK")
        )

    def show_errors(self) -> None:
        self.errors_dialog.show()
        self.errors_dialog.raise_()

    # --- TOML ---------------------------------------------------------------
    def save_toml(self) -> None:
        if self.link is None:
            QMessageBox.information(self, "Сохранить", "Сначала подключитесь.")
            return
        import tomlkit

        doc = tomlkit.document()
        doc["port"] = {"device": self.port_combo.currentText().strip()}
        regs = tomlkit.table()
        for addr, raw in sorted(self.values.items()):
            regs[str(addr)] = raw
        doc["registers"] = regs

        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить конфигурацию", "hipims.toml", "TOML (*.toml)")
        if not path:
            return
        Path(path).write_text(tomlkit.dumps(doc), encoding="utf-8")
        self.log.appendPlainText(f"Сохранено: {path}")

    def load_toml(self) -> None:
        from PyQt6.QtWidgets import QFileDialog
        import tomlkit

        path, _ = QFileDialog.getOpenFileName(self, "Загрузить конфигурацию", "", "TOML (*.toml)")
        if not path:
            return
        doc = tomlkit.loads(Path(path).read_text(encoding="utf-8"))
        port = doc.get("port", {}).get("device")
        if port:
            self.port_combo.setEditText(str(port))
        regs = doc.get("registers", {})
        for addr, widget in self.fields.items():
            raw = regs.get(str(addr))
            if raw is None:
                continue
            kind = next(k for _l, a, k in FIELDS + ANODE_FIELDS if a == addr)
            set_field_value(kind, widget, int(raw))
            self.values[addr] = int(raw)
        for ch in range(12):
            enable, delay, width = self.ch_widgets[ch]
            for addr, widget in (
                (p.ch_enable(ch), enable),
                (p.ch_delay(ch), delay),
                (p.ch_width(ch), width),
            ):
                raw = regs.get(str(addr))
                if raw is None:
                    continue
                if addr == p.ch_enable(ch):
                    widget.setCurrentIndex(1 if int(raw) == 1 else 0)
                else:
                    widget.setValue(int(raw) / 50.0)
                self.values[addr] = int(raw)
        self.log.appendPlainText(f"Загружено: {path} (применение — по кнопке)")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())
