"""Errors window: live FLT / SPI / delay flags from the STATE reply."""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QFormLayout, QLabel, QDialogButtonBox


class ErrorsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Errors · HiPIMS")
        self.setMinimumWidth(320)

        self.mode = QLabel("-")
        self.ready = QLabel("-")
        self.delay_flag = QLabel("-")
        self.fault_a = QLabel("-")
        self.fault_b = QLabel("-")
        self.spi_failures = QLabel("-")
        self.nacks = QLabel("-")
        self.reboots = QLabel("-")
        self.losses = QLabel("-")

        form = QFormLayout(self)
        form.addRow("Режим", self.mode)
        form.addRow("Связь", self.ready)
        form.addRow("Задержки (D!)", self.delay_flag)
        form.addRow("HP1 A", self.fault_a)
        form.addRow("HP1 B", self.fault_b)
        form.addRow("Ошибки записи SPI", self.spi_failures)
        form.addRow("NACK", self.nacks)
        form.addRow("Перезагрузки ПЛИС", self.reboots)
        form.addRow("Потери связи", self.losses)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_state(self, state: dict) -> None:
        ok = state.get("settings_ok", False)
        self.mode.setText(state.get("mode_name", "?"))
        self.ready.setText("OK" if state.get("ready") else "нет связи")
        self.delay_flag.setText("OK" if ok else "D!")
        self.fault_a.setText("FLT" if state.get("fault_a") else "OK")
        self.fault_b.setText("FLT" if state.get("fault_b") else "OK")
        self.spi_failures.setText(str(state.get("tx_failures", 0)))
        self.nacks.setText(str(state.get("nack_count", 0)))
        self.reboots.setText(str(state.get("reboots", 0)))
        self.losses.setText(str(state.get("losses", 0)))

    def set_unknown(self) -> None:
        """Link is down or was never established: never show a stale OK."""
        self.mode.setText("?")
        self.ready.setText("нет данных")
        for label in (self.delay_flag, self.fault_a, self.fault_b,
                      self.spi_failures, self.nacks, self.reboots, self.losses):
            label.setText("—")
