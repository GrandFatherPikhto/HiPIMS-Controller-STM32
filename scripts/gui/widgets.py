"""Qt widgets and raw-cycle conversion for the HiPIMS settings form."""

from __future__ import annotations

from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QSpinBox

from hipims import protocol as p

INVALID_STYLE = "background-color: #ffd7d5; color: #7a1f1f;"


class CycleSpinBox(QDoubleSpinBox):
    """Microsecond field whose value is always aligned to one 50 MHz cycle."""

    def __init__(self, minimum: float, maximum: float) -> None:
        super().__init__()
        self.setDecimals(2)
        self.setRange(minimum, maximum)
        self.setSingleStep(0.02)  # one 20 ns cycle
        self.setAccelerated(False)
        self.setKeyboardTracking(False)

    @staticmethod
    def _snap(value: float) -> float:
        return round(float(value) * 50.0) / 50.0

    def setValue(self, value: float) -> None:  # noqa: N802 (Qt API)
        super().setValue(self._snap(value))

    def valueFromText(self, text: str) -> float:  # noqa: N802
        return self._snap(super().valueFromText(text))


class DeadtimeSpinBox(QSpinBox):
    """Nanosecond deadtime field; only multiples of 20 ns are reachable."""

    def __init__(self) -> None:
        super().__init__()
        self.setRange(0, p.DEADTIME_MAX * 20)
        self.setSingleStep(20)
        self.setAccelerated(False)
        self.setKeyboardTracking(False)
        self.setSuffix(" нс")

    @staticmethod
    def _snap(value: int) -> int:
        return max(0, min(p.DEADTIME_MAX, int(round(int(value) / 20.0))) * 20)

    def setValue(self, value: int) -> None:  # noqa: N802
        super().setValue(self._snap(value))

    def valueFromText(self, text: str) -> int:  # noqa: N802
        digits = "".join(ch for ch in text if ch.isdigit())
        return self._snap(int(digits) if digits else 0)


def make_widget(kind: str):
    if kind == "enable":
        box = QComboBox()
        box.addItems(["Off", "On"])
        return box
    if kind == "period":
        return CycleSpinBox(
            (0 + p.PERIOD_OFFSET) / 50.0,
            (p.PERIOD_RAW_MAX + p.PERIOD_OFFSET) / 50.0,
        )
    if kind == "delay":
        return CycleSpinBox(p.DELAY_MIN / 50.0, p.DELAY_MAX / 50.0)
    if kind == "width":
        return CycleSpinBox(0.0, p.WIDTH_MAX / 50.0)
    if kind == "deadtime":
        return DeadtimeSpinBox()
    raise ValueError(f"unknown field kind: {kind}")


def widget_to_raw(kind: str, widget) -> int:
    if kind == "enable":
        return 1 if widget.currentIndex() == 1 else 0
    if kind == "deadtime":
        return int(round(widget.value() / 20.0))
    if kind == "period":
        return int(round(widget.value() * 50.0)) - p.PERIOD_OFFSET
    if kind in ("delay", "width"):
        return int(round(widget.value() * 50.0))
    raise ValueError(f"unknown field kind: {kind}")


def raw_to_widget(kind: str, widget, raw: int) -> None:
    """Show the closest reachable value; the caller tracks invalid raws."""
    if kind == "enable":
        widget.setCurrentIndex(1 if raw == 1 else 0)
    elif kind == "deadtime":
        widget.setValue(int(raw) * 20)
    elif kind == "period":
        widget.setValue((int(raw) + p.PERIOD_OFFSET) / 50.0)
    elif kind in ("delay", "width"):
        widget.setValue(int(raw) / 50.0)
    else:
        raise ValueError(f"unknown field kind: {kind}")


def set_invalid_style(widget, invalid: bool, raw: int | None = None) -> None:
    if invalid:
        widget.setStyleSheet(INVALID_STYLE)
        widget.setToolTip(
            f"Недопустимое значение из устройства: {raw}. "
            "Оно не будет записано без явного изменения поля."
        )
    else:
        widget.setStyleSheet("")
        widget.setToolTip("")
