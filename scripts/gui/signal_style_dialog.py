"""Dialog for per-signal trace colour and line width."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from hipims.timing import SignalRow

DEFAULT_LINE_WIDTH = 1.6
MIN_LINE_WIDTH = 0.5
MAX_LINE_WIDTH = 8.0


class SignalStyleDialog(QDialog):
    """Edit colour and line width for every timing signal."""

    def __init__(self, rows: Iterable[SignalRow],
                 styles: Mapping[str, tuple[str, float]],
                 parent=None, *, settings=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Вид сигналов · HiPIMS")
        self.setMinimumWidth(440)
        self.resize(460, 440)

        self._rows = list(rows)
        self._labels = {row.key: row.label for row in self._rows}
        self._defaults = {
            row.key: (row.color, DEFAULT_LINE_WIDTH) for row in self._rows
        }
        self._colors: dict[str, str] = {}
        self._widths: dict[str, float] = {}
        self._color_buttons: dict[str, QPushButton] = {}
        self._width_spins: dict[str, QDoubleSpinBox] = {}

        self.table = QTableWidget(len(self._rows), 3, self)
        self.table.setHorizontalHeaderLabels(["Сигнал", "Цвет", "Толщина"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        for index, row in enumerate(self._rows):
            color, width = styles.get(row.key, self._defaults[row.key])
            qcolor = QColor(str(color))
            if not qcolor.isValid():
                qcolor = QColor(row.color)
            try:
                width_value = float(width)
            except (TypeError, ValueError):
                width_value = DEFAULT_LINE_WIDTH
            width_value = min(MAX_LINE_WIDTH,
                              max(MIN_LINE_WIDTH, round(width_value * 10.0) / 10.0))
            self._colors[row.key] = qcolor.name()
            self._widths[row.key] = width_value

            self.table.setItem(index, 0, QTableWidgetItem(row.label))

            color_btn = QPushButton(self)
            color_btn.setMinimumWidth(92)
            color_btn.clicked.connect(
                lambda _checked=False, key=row.key: self.pick_color(key))
            self._set_swatch(color_btn, self._colors[row.key])
            self.table.setCellWidget(index, 1, color_btn)
            self._color_buttons[row.key] = color_btn

            width_spin = QDoubleSpinBox(self)
            width_spin.setDecimals(1)
            width_spin.setRange(MIN_LINE_WIDTH, MAX_LINE_WIDTH)
            width_spin.setSingleStep(0.5)
            width_spin.setSuffix(" px")
            width_spin.setValue(width_value)
            width_spin.valueChanged.connect(
                lambda value, key=row.key: self.set_width(key, value))
            self.table.setCellWidget(index, 2, width_spin)
            self._width_spins[row.key] = width_spin

        self.reset_btn = QPushButton("По умолчанию", self)
        self.reset_btn.setToolTip(
            "Вернуть цвета Kingst и толщину линий для всех сигналов")
        self.reset_btn.clicked.connect(self.reset_defaults)

        buttons_row = QHBoxLayout()
        buttons_row.addWidget(self.reset_btn)
        buttons_row.addStretch(1)
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel, self)
        cancel = self.button_box.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel is not None:
            cancel.setText("Отмена")
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        buttons_row.addWidget(self.button_box)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons_row)

        if settings is not None:
            geometry = settings.value("ui/style_dialog_geometry")
            if geometry is not None:
                try:
                    self.restoreGeometry(geometry)
                except TypeError:
                    pass

    @staticmethod
    def _set_swatch(button: QPushButton, color: str) -> None:
        qcolor = QColor(color)
        text_color = "#000000" if qcolor.lightness() > 140 else "#ffffff"
        button.setText(color)
        button.setStyleSheet(
            f"background-color: {color}; color: {text_color}; "
            "border: 1px solid #555; padding: 2px 6px;"
        )

    def pick_color(self, key: str) -> None:
        if key not in self._colors:
            return
        initial = QColor(self._colors[key])
        label = self._labels.get(key, key)
        color = QColorDialog.getColor(initial, self, f"Цвет сигнала {label}")
        if color.isValid():
            self.set_color(key, color.name())

    def set_color(self, key: str, color: str) -> None:
        if key not in self._colors:
            return
        qcolor = QColor(str(color))
        if not qcolor.isValid():
            return
        name = qcolor.name()
        self._colors[key] = name
        button = self._color_buttons.get(key)
        if button is not None:
            self._set_swatch(button, name)

    def set_width(self, key: str, width: float) -> None:
        if key not in self._widths:
            return
        try:
            value = float(width)
        except (TypeError, ValueError):
            return
        value = min(MAX_LINE_WIDTH,
                    max(MIN_LINE_WIDTH, round(value * 10.0) / 10.0))
        self._widths[key] = value
        spin = self._width_spins.get(key)
        if spin is not None:
            blocked = spin.blockSignals(True)
            try:
                spin.setValue(value)
            finally:
                spin.blockSignals(blocked)

    def reset_defaults(self) -> None:
        for key, (color, width) in self._defaults.items():
            self.set_color(key, color)
            self.set_width(key, width)

    def _save_geometry(self) -> None:
        if self._settings is None:
            return
        self._settings.setValue("ui/style_dialog_geometry",
                                self.saveGeometry())

    def done(self, result: int) -> None:
        self._save_geometry()
        super().done(result)

    def styles(self) -> dict[str, tuple[str, float]]:
        return {
            key: (self._colors[key], self._widths[key])
            for key in self._colors
        }
