"""Kingst-style horizontal timing strip for the configured HiPIMS signals."""

from __future__ import annotations

from PyQt6.QtCore import QLineF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollBar,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from hipims.timing import (
    MAX_DRAW_PULSES,
    MARGIN_PRE,
    ZOOM_MAX,
    ZOOM_MIN,
    SignalRow,
    Timeline,
    build_timeline,
    clamp_scroll,
    clamp_window,
    clamp_zoom,
    clip_segment,
    cycles_at_pixel,
    format_us,
    time_ticks,
    visible_window,
    window_for_center,
    window_for_end,
    window_ticks,
)

from .signal_style_dialog import (
    DEFAULT_LINE_WIDTH,
    MAX_LINE_WIDTH,
    MIN_LINE_WIDTH,
    SignalStyleDialog,
)

LEFT_W = 78
TOP = 28
RIGHT = 12
ROW_H = 16
ROWS = 16  # HP0 A/B, anode A/B, CH0..CH11

BG = "#0f141a"
BORDER = "#30363d"
GRID = "#26303a"
BASELINE = "#212a33"
TEXT = "#c9d1d9"
DIM = "#6e7681"


class TimingStrip(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(TOP + ROWS * ROW_H + 8)
        self.setMouseTracking(True)
        self.setAccessibleName("Временная плашка сигналов")
        self.timeline: Timeline = build_timeline({})
        self.zoom = 1.0
        self.scroll_fraction = 0.0
        self.cursor_x: float | None = None
        self._signal_styles: dict[str, tuple[str, float]] = {}

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(800, TOP + ROWS * ROW_H + 8)

    def _row_metrics(self, row_count: int) -> tuple[float, float]:
        """Return the top offset and the row height for the current window."""
        count = max(1, row_count)
        available = max(float(count * ROW_H), self.height() - TOP - 8.0)
        return float(TOP), available / count

    def _plot_bounds(self, row_count: int | None = None
                     ) -> tuple[float, float, float, float]:
        """Return plot x0, x1, top and bottom in widget coordinates."""
        rows = (len(self.shown_rows()) if row_count is None
                else row_count)
        x0 = float(LEFT_W + 6)
        x1 = max(x0 + 20.0, float(self.width() - RIGHT))
        top, _row_h = self._row_metrics(rows)
        return x0, x1, top, top + rows * _row_h

    def set_registers(self, regs: dict[int, int]) -> None:
        self.timeline = build_timeline(dict(regs))
        self.update()

    def shown_rows(self) -> tuple[SignalRow, ...]:
        """Return only the rows whose signal is enabled."""
        return tuple(row for row in self.timeline.rows if row.enabled)

    def style_for(self, row: SignalRow) -> tuple[str, float]:
        return self._signal_styles.get(
            row.key, (row.color, DEFAULT_LINE_WIDTH))

    def signal_styles(self, rows=None) -> dict[str, tuple[str, float]]:
        selected = self.timeline.rows if rows is None else rows
        return {row.key: self.style_for(row) for row in selected}

    def custom_signal_styles(self) -> dict[str, tuple[str, float]]:
        return dict(self._signal_styles)

    def set_signal_styles(self,
                          styles: dict[str, tuple[str, float]]) -> None:
        rows = {row.key: row for row in self.timeline.rows}
        changed = False
        for key, value in styles.items():
            row = rows.get(key)
            if row is None:
                continue
            try:
                color, width = value
            except (TypeError, ValueError):
                continue
            qcolor = QColor(str(color))
            if not qcolor.isValid():
                continue
            try:
                width_value = float(width)
            except (TypeError, ValueError):
                continue
            width_value = min(
                MAX_LINE_WIDTH,
                max(MIN_LINE_WIDTH, round(width_value * 10.0) / 10.0))
            new_style = (qcolor.name(), width_value)
            if new_style == (row.color, DEFAULT_LINE_WIDTH):
                if key in self._signal_styles:
                    del self._signal_styles[key]
                    changed = True
            elif self._signal_styles.get(key) != new_style:
                self._signal_styles[key] = new_style
                changed = True
        if changed:
            self.update()

    def set_view(self, zoom: float | None = None,
                 scroll: float | None = None) -> None:
        if zoom is not None:
            self.zoom = clamp_zoom(zoom)
        if scroll is not None:
            self.scroll_fraction = clamp_scroll(scroll)
        self.update()

    def view_window(self) -> tuple[int, int]:
        timeline = self.timeline
        if not timeline.valid or not timeline.period_cycles:
            return 0, 0
        if self.zoom <= 1.0 and self.scroll_fraction <= 0.0:
            return 0, timeline.period_cycles
        return visible_window(timeline.period_cycles, self.zoom,
                              self.scroll_fraction)

    def cursor_cycles(self) -> int | None:
        if self.cursor_x is None:
            return None
        start_cycles, span_cycles = self.view_window()
        if span_cycles <= 0:
            return None
        x0, x1, _top, _bottom = self._plot_bounds()
        return cycles_at_pixel(self.cursor_x, x0, x1, start_cycles,
                               span_cycles)

    def cursor_us(self) -> float | None:
        cycles = self.cursor_cycles()
        return None if cycles is None else cycles / 50.0

    def _update_cursor(self, x: float, y: float) -> None:
        new_x: float | None = None
        rows = self.shown_rows()
        if rows and self.timeline.valid and self.timeline.period_cycles:
            x0, x1, _top, bottom = self._plot_bounds(len(rows))
            if x0 <= x <= x1 and 0.0 <= y <= bottom:
                new_x = min(max(x, x0), x1)
        if new_x != self.cursor_x:
            self.cursor_x = new_x
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        rows = self.shown_rows()
        top, row_h = self._row_metrics(len(rows))
        pos = event.position()
        idx = int((pos.y() - top) // row_h)
        if 0 <= idx < len(rows):
            self.setToolTip(f"{rows[idx].label}: {rows[idx].details}")
        else:
            self.setToolTip("")
        self._update_cursor(pos.x(), pos.y())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.setToolTip("")
        if self.cursor_x is not None:
            self.cursor_x = None
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.setBrush(QColor(BG))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

        timeline = self.timeline
        rows = self.shown_rows()
        x0, x1, top, bottom = self._plot_bounds(len(rows))

        painter.setFont(QFont("Segoe UI", 8))
        painter.setPen(QPen(QColor("#8b949e")))
        painter.drawText(8, 16, "мкс")

        if not timeline.valid or not timeline.period_cycles:
            painter.setPen(QPen(QColor("#f85149")))
            painter.drawText(
                QRectF(x0, top, x1 - x0,
                       max(28.0, self.height() - top - 8.0)),
                Qt.AlignmentFlag.AlignCenter,
                "Период вне допустимого диапазона",
            )
            return

        if not rows:
            painter.setPen(QPen(QColor(DIM)))
            painter.drawText(
                QRectF(x0, top, x1 - x0,
                       max(28.0, self.height() - top - 8.0)),
                Qt.AlignmentFlag.AlignCenter,
                "Нет включённых сигналов",
            )
            return

        row_h = (bottom - top) / len(rows)
        pad = max(2.0, row_h * 0.25)
        period = timeline.period_cycles
        start_cycles, span_cycles = self.view_window()
        span_cycles = max(1, span_cycles)
        scale = (x1 - x0) / float(span_cycles)
        window_end = start_cycles + span_cycles

        def px(cycles: int) -> float:
            return x0 + (cycles - start_cycles) * scale

        # Time ruler and vertical guides.
        full_view = start_cycles == 0 and span_cycles == period
        ticks = time_ticks(period) if full_view else window_ticks(
            start_cycles, span_cycles)
        for tick_us in ticks:
            x = px(int(round(tick_us * 50.0)))
            if x < x0 - 0.5 or x > x1 + 0.5:
                continue
            painter.setPen(QPen(QColor(GRID), 1))
            painter.drawLine(QLineF(x, top - 4, x, bottom))
            painter.setPen(QPen(QColor("#8b949e")))
            painter.drawText(
                QRectF(x - 34, 2, 68, 16),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                format_us(tick_us),
            )

        # Leg A start guide (only when it falls into the visible window).
        if start_cycles <= MARGIN_PRE <= window_end:
            x_a = px(MARGIN_PRE)
            pen = QPen(QColor(245, 185, 66, 110), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(QLineF(x_a, top - 2, x_a, bottom))

        for i, row in enumerate(rows):
            y_top = top + i * row_h
            y_hi = y_top + pad
            y_lo = y_top + row_h - pad
            label_color = QColor(TEXT if row.enabled else DIM)
            painter.setPen(QPen(label_color))
            painter.drawText(
                QRectF(8.0, y_top, LEFT_W - 12.0, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                row.label,
            )

            color_hex, line_width = self.style_for(row)
            color = QColor(color_hex)
            if not row.enabled:
                color.setAlpha(95)
            low_color = QColor(color_hex)
            low_color.setAlpha(165 if row.enabled else 75)
            low_pen = QPen(low_color, line_width)
            high_pen = QPen(color, line_width)

            def draw_wave(runs: list[tuple[int, int, bool, bool]]) -> None:
                """Continuous logic trace: low gaps plus high runs."""
                cursor = start_cycles
                for hs, he, rise_visible, fall_visible in runs:
                    if hs > cursor:
                        painter.setPen(low_pen)
                        painter.drawLine(QLineF(px(cursor), y_lo, px(hs), y_lo))
                    painter.setPen(high_pen)
                    if rise_visible:
                        painter.drawLine(QLineF(px(hs), y_lo, px(hs), y_hi))
                    painter.drawLine(QLineF(px(hs), y_hi, px(he), y_hi))
                    if fall_visible:
                        painter.drawLine(QLineF(px(he), y_hi, px(he), y_lo))
                    cursor = max(cursor, he)
                if cursor < window_end:
                    painter.setPen(low_pen)
                    painter.drawLine(QLineF(px(cursor), y_lo,
                                            px(window_end), y_lo))

            if row.pwm is not None:
                pwm = row.pwm
                visible = clip_segment(pwm.start, pwm.end, start_cycles,
                                       window_end)
                if visible is None:
                    draw_wave([])
                else:
                    pwm_period = max(1, pwm.period)
                    first = pwm.start + max(0, pwm.offset)
                    start_ref = max(visible.start, first)
                    count = max(1, (visible.end - start_ref) // pwm_period + 2)
                    if count <= MAX_DRAW_PULSES:
                        runs: list[tuple[int, int, bool, bool]] = []
                        if start_ref > first:
                            k = (start_ref - first) // pwm_period
                            t = first + k * pwm_period
                            if t + pwm.high <= visible.start:
                                t += pwm_period
                        else:
                            t = first
                        while t < pwm.end and t < visible.end:
                            high_end = min(t + pwm.high, pwm.end)
                            a = max(t, visible.start)
                            b = min(high_end, visible.end)
                            if b > a:
                                runs.append((a, b, t >= start_cycles,
                                             high_end <= window_end))
                            t += pwm_period
                        draw_wave(runs)
                    else:
                        xs = px(visible.start)
                        xe = max(xs + 1.0, px(visible.end))
                        painter.setPen(low_pen)
                        painter.drawLine(QLineF(x0, y_lo, x1, y_lo))
                        fill = QColor(color_hex)
                        fill.setAlpha(25 if row.enabled else 12)
                        painter.fillRect(QRectF(xs, y_hi, xe - xs,
                                                y_lo - y_hi), fill)
                        stripe = QColor(color_hex)
                        stripe.setAlpha(170 if row.enabled else 65)
                        painter.setPen(QPen(stripe, line_width))
                        step = max(2.0, line_width + 0.5)
                        x = xs
                        while x <= xe:
                            painter.drawLine(QLineF(x, y_hi, x, y_lo))
                            x += step
            else:
                runs = []
                for seg in row.segments:
                    visible = clip_segment(seg.start, seg.end, start_cycles,
                                           window_end)
                    if visible is None:
                        continue
                    runs.append((visible.start, visible.end,
                                 seg.start >= start_cycles,
                                 seg.end <= window_end))
                draw_wave(runs)

        if self.cursor_x is not None:
            cycles = cycles_at_pixel(self.cursor_x, x0, x1, start_cycles,
                                     span_cycles)
            if cycles is not None:
                cx = self.cursor_x
                painter.setPen(QPen(QColor(230, 237, 243, 210), 1.0))
                painter.drawLine(QLineF(cx, top - 4.0, cx, bottom))
                label = f"{format_us(cycles / 50.0)} мкс"
                metrics = painter.fontMetrics()
                badge_w = metrics.horizontalAdvance(label) + 12.0
                badge_x = max(x0, min(x1 - badge_w, cx - badge_w / 2.0))
                badge = QRectF(badge_x, 2.0, badge_w, 16.0)
                painter.setPen(QPen(QColor("#79c0ff"), 1.0))
                painter.setBrush(QColor("#1f6feb"))
                painter.drawRoundedRect(badge, 4.0, 4.0)
                painter.setPen(QPen(QColor("#ffffff")))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)
                painter.setBrush(Qt.BrushStyle.NoBrush)


class TimingPanel(QWidget):
    """Timing strip plus zoom/end sliders, pan scrollbar and reset button."""

    zoomChanged = pyqtSignal(float)
    scrollChanged = pyqtSignal(float)
    styleChanged = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Панель сигналов за период")
        self.strip = TimingStrip(self)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.zoom_slider.setRange(ZOOM_MIN, ZOOM_MAX)
        self.zoom_slider.setValue(ZOOM_MIN)
        self.zoom_slider.setSingleStep(1)
        self.zoom_slider.setPageStep(4)
        self.zoom_slider.setMinimumWidth(160)
        self.zoom_slider.setAccessibleName("Масштаб плашки сигналов")
        self.zoom_slider.setToolTip("Масштаб по времени: от 1× (весь период) до 64×")

        self.zoom_label = QLabel(f"×{ZOOM_MIN}", self)
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.reset_btn = QPushButton("По периоду", self)
        self.reset_btn.setToolTip("Показать весь период (масштаб 1×)")

        self.center_btn = QPushButton("Центр по запуску", self)
        self.center_btn.setToolTip(
            "Центрировать окно по запуску плеча A (катода); "
            "при 1× — окно 1000 мкс вокруг запуска")
        self.center_btn.setAccessibleName("Центр по запуску")

        self.style_btn = QPushButton("Вид сигналов…", self)
        self.style_btn.setToolTip(
            "Цвета и толщина линий показанных сигналов")
        self.style_btn.setAccessibleName("Вид сигналов")

        self.end_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.end_slider.setRange(1, 1)
        self.end_slider.setEnabled(False)
        self.end_slider.setAccessibleName("Конец отображаемого интервала")
        self.end_slider.setToolTip(
            "Показывать период до указанного момента времени")

        self.end_spin = QDoubleSpinBox(self)
        self.end_spin.setDecimals(2)
        self.end_spin.setSuffix(" мкс")
        self.end_spin.setRange(0.02, 0.02)
        self.end_spin.setSingleStep(1.0)
        self.end_spin.setKeyboardTracking(False)
        self.end_spin.setEnabled(False)
        self.end_spin.setMinimumWidth(110)
        self.end_spin.setAccessibleName(
            "Конец отображаемого интервала, мкс")
        self.end_spin.setToolTip("Правый край видимого окна, микросекунды")

        self.scroll = QScrollBar(Qt.Orientation.Horizontal, self)
        self.scroll.setRange(0, 1000)
        self.scroll.setSingleStep(10)
        self.scroll.setPageStep(100)
        self.scroll.setEnabled(False)
        self.scroll.setAccessibleName("Прокрутка плашки сигналов")

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(QLabel("Масштаб:", self))
        controls.addWidget(self.zoom_slider, 1)
        controls.addWidget(self.zoom_label)
        controls.addWidget(self.reset_btn)
        controls.addWidget(self.center_btn)
        controls.addWidget(self.style_btn)

        end_controls = QHBoxLayout()
        end_controls.setContentsMargins(0, 0, 0, 0)
        end_controls.addWidget(QLabel("До, мкс:", self))
        end_controls.addWidget(self.end_slider, 1)
        end_controls.addWidget(self.end_spin)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.strip, 1)
        layout.addLayout(controls)
        layout.addLayout(end_controls)
        layout.addWidget(self.scroll)

        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        self.scroll.valueChanged.connect(self._on_scroll_changed)
        self.end_slider.valueChanged.connect(self._on_end_changed)
        self.end_spin.valueChanged.connect(self._on_end_spin_changed)
        self.reset_btn.clicked.connect(self.reset_view)
        self.center_btn.clicked.connect(self.center_on_start)
        self.style_btn.clicked.connect(self.edit_signal_styles)
        self.style_btn.setEnabled(bool(self.strip.shown_rows()))

    def set_registers(self, regs: dict[int, int]) -> None:
        self.strip.set_registers(regs)
        self._sync_period_controls()
        self._apply_view()

    def _period(self) -> int | None:
        timeline = self.strip.timeline
        if timeline.valid and timeline.period_cycles:
            return int(timeline.period_cycles)
        return None

    @staticmethod
    def _min_span(period: int) -> int:
        return visible_window(period, ZOOM_MAX, 0.0)[1]

    @staticmethod
    def _set_value_silent(widget, value) -> None:
        blocked = widget.blockSignals(True)
        try:
            widget.setValue(value)
        finally:
            widget.blockSignals(blocked)

    @staticmethod
    def _format_zoom(value: float) -> str:
        if abs(value - round(value)) < 1e-6:
            return f"×{int(round(value))}"
        return f"×{value:.2f}"

    def zoom(self) -> float:
        return float(clamp_zoom(self.strip.zoom))

    def scroll_fraction(self) -> float:
        return self.scroll.value() / 1000.0

    def end_cycles(self) -> int:
        period = self._period()
        if period is None:
            return 0
        start, span = self.strip.view_window()
        return min(period, start + max(0, span))

    def end_us(self) -> float:
        return self.end_cycles() / 50.0

    def set_view(self, zoom: float, scroll: float = 0.0, *,
                 emit: bool = False) -> None:
        z = clamp_zoom(zoom)
        s = clamp_scroll(scroll)
        self.strip.set_view(z, s)
        self._apply_view()
        if emit:
            self.zoomChanged.emit(self.zoom())
            self.scrollChanged.emit(self.scroll_fraction())

    def reset_view(self) -> None:
        self.set_view(ZOOM_MIN, 0.0, emit=True)

    def center_on_start(self) -> None:
        """Center the visible window on the Leg A (cathode) start."""
        period = self._period()
        if period is None:
            return
        _start, span = self.strip.view_window()
        if span >= period:
            span = min(period, 2 * MARGIN_PRE)
        start, span = window_for_center(period, MARGIN_PRE, span)
        self._apply_window(start, span, emit=True)

    def edit_signal_styles(self) -> None:
        rows = self.strip.shown_rows()
        if not rows:
            return
        dialog = SignalStyleDialog(
            rows, self.strip.signal_styles(rows), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_signal_styles(dialog.styles())

    def apply_signal_styles(self,
                            styles: dict[str, tuple[str, float]]) -> None:
        self.strip.set_signal_styles(styles)
        self.styleChanged.emit()

    def _sync_period_controls(self) -> None:
        period = self._period()
        if period is None:
            self.end_slider.setEnabled(False)
            self.end_spin.setEnabled(False)
            return
        min_span = self._min_span(period)
        blockers = [widget.blockSignals(True)
                    for widget in (self.end_slider, self.end_spin)]
        try:
            self.end_slider.setRange(min_span, period)
            self.end_slider.setSingleStep(
                50 if period >= 50000 else max(1, period // 1000))
            self.end_slider.setPageStep(max(min_span, period // 20))
            self.end_spin.setRange(min_span / 50.0, period / 50.0)
            self.end_spin.setSingleStep(1.0)
        finally:
            for widget, blocked in zip((self.end_slider, self.end_spin),
                                       blockers):
                widget.blockSignals(blocked)

    def _apply_view(self) -> None:
        period = self._period()
        if period is None:
            self.zoom_label.setText("×1")
            self.scroll.setEnabled(False)
            self.end_slider.setEnabled(False)
            self.end_spin.setEnabled(False)
            self.style_btn.setEnabled(False)
            return
        z = clamp_zoom(self.strip.zoom)
        s = clamp_scroll(self.strip.scroll_fraction) if z > ZOOM_MIN else 0.0
        self.strip.set_view(z, s)
        start, span = self.strip.view_window()
        self._set_value_silent(self.zoom_slider, int(round(z)))
        self._set_value_silent(self.scroll, int(round(s * 1000)))
        self.zoom_label.setText(self._format_zoom(z))
        self.scroll.setEnabled(span < period)
        self.end_slider.setEnabled(True)
        self.end_spin.setEnabled(True)
        self.style_btn.setEnabled(bool(self.strip.shown_rows()))
        end = max(0, min(period, start + span))
        if self.end_slider.value() != end:
            self._set_value_silent(self.end_slider, end)
        if abs(self.end_spin.value() - end / 50.0) > 1e-6:
            self._set_value_silent(self.end_spin, end / 50.0)

    def _apply_window(self, start: int, span: int, *,
                      emit: bool) -> None:
        period = self._period()
        if period is None:
            return
        start, span = clamp_window(period, start, span)
        zoom = period / float(max(1, span))
        scroll = 0.0 if span >= period else start / float(period - span)
        self.strip.set_view(clamp_zoom(zoom), clamp_scroll(scroll))
        self._apply_view()
        if emit:
            self.zoomChanged.emit(self.zoom())
            self.scrollChanged.emit(self.scroll_fraction())

    def _on_zoom_changed(self, value: int) -> None:
        period = self._period()
        if period is None:
            return
        current_start, current_span = self.strip.view_window()
        center = current_start + current_span / 2.0
        new_zoom = clamp_zoom(value)
        new_span = max(1, min(period, int(round(period / new_zoom))))
        if new_span >= period:
            new_start = 0
        else:
            new_start = int(round(center - new_span / 2.0))
            new_start = max(0, min(period - new_span, new_start))
        self._apply_window(new_start, new_span, emit=True)

    def _on_scroll_changed(self, value: int) -> None:
        period = self._period()
        if period is None:
            return
        start, span = self.strip.view_window()
        if span >= period:
            if value != 0:
                self._set_value_silent(self.scroll, 0)
            self._apply_view()
            return
        s = clamp_scroll(value / 1000.0)
        new_start = int(round((period - span) * s))
        self.strip.set_view(clamp_zoom(period / float(max(1, span))), s)
        self._apply_view()
        self.scrollChanged.emit(self.scroll_fraction())

    def _apply_end(self, end_cycles: int, *, emit: bool) -> None:
        period = self._period()
        if period is None:
            return
        current_start, _span = self.strip.view_window()
        start, span = window_for_end(period, end_cycles, current_start,
                                     self._min_span(period))
        self._apply_window(start, span, emit=emit)

    def _on_end_changed(self, value: int) -> None:
        self._apply_end(value, emit=True)

    def _on_end_spin_changed(self, value: float) -> None:
        self._apply_end(int(round(value * 50.0)), emit=True)
