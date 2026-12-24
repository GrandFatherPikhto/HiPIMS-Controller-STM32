"""Main HiPIMS GUI window: settings, timing strip, worker link, TOML and log."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PyQt6.QtCore import QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QToolButton,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from hipims import protocol as p
from hipims.link import list_serial_ports

from .errors_dialog import ErrorsDialog
from .fields import (
    ALL_ADDRS,
    ALL_SPECS,
    ANODE_FIELDS,
    CHANNEL_HEADERS,
    CHANNEL_SPECS,
    GENERAL_FIELDS,
    LEG_A_FIELDS,
    LEG_B_FIELDS,
)
from .timing_strip import TimingPanel
from .widgets import (
    make_widget,
    raw_to_widget,
    set_invalid_style,
    widget_to_raw,
)
from .worker import LinkWorker

ICON_DIR = Path(__file__).parent / "icons"


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None, *,
                 link_factory=None, detector=None, autoload: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("HiPIMS Controller v099")
        self.setWindowIcon(self._icon("app"))
        self.settings = settings or QSettings("HiPIMS", "Controller")

        self.connection_state = "disconnected"
        self.active_port: str | None = None
        self.device_state: dict | None = None
        self.confirmed_regs: dict[int, int] = {}
        self.draft: dict[int, int] = {addr: 0 for addr in ALL_ADDRS}
        self.dirty: set[int] = set()
        self.edit_base: dict[int, int] = {}
        self.invalid: dict[int, int] = {}
        self.widgets: dict[int, QWidget] = {}
        self.kinds: dict[int, str] = {}
        self.ch_widgets: dict[int, tuple[QWidget, QWidget, QWidget]] = {}
        self._updating = False
        self.apply_context: dict | None = None
        self._applying = False
        self._last_mode: int | None = None

        self.selected_mode = 1
        self.active_mode = None
        self._pending_start: int | None = None
        self._stop_pending = False
        self.errors_dialog = ErrorsDialog(self)

        self._build_toolbar()
        self._build_log()
        self._build_body()
        self._init_widgets()
        self._restore_timing_view()
        self.timing_panel.zoomChanged.connect(self._save_timing_view)
        self.timing_panel.scrollChanged.connect(self._save_timing_view)
        self.timing_panel.styleChanged.connect(self._save_timing_view)
        self._set_connection_ui()

        self.worker = LinkWorker(self, link_factory=link_factory, detector=detector)
        self.worker.connected.connect(self._on_connected)
        self.worker.connectFailed.connect(self._on_connect_failed)
        self.worker.disconnected.connect(self._on_disconnected)
        self.worker.linkLost.connect(self._on_link_lost)
        self.worker.stateUpdated.connect(self._on_state_updated)
        self.worker.regsUpdated.connect(self._on_regs_updated)
        self.worker.modeFinished.connect(self._on_mode_finished)
        self.worker.applyFinished.connect(self._on_apply_finished)
        self.worker.commandRejected.connect(self._on_command_rejected)
        self.worker.log.connect(self._on_worker_log)
        self.worker.start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_status)
        self.timer.start(500)
        self.get_timer = QTimer(self)
        self.get_timer.timeout.connect(self._background_get)
        self.get_timer.start(2000)

        if autoload:
            self._autoload_last_toml()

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
        self.connect_btn.setIcon(self._icon("connect"))
        self.connect_btn.setIconSize(QSize(20, 20))
        self.connect_btn.clicked.connect(self.toggle_connect)
        toolbar.addWidget(self.connect_btn)

        self.conn_label = QLabel("○ Не подключено")
        toolbar.addWidget(self.conn_label)

        toolbar.addSeparator()

        self.run_btn = QToolButton()
        self.run_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.run_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.run_btn.setIconSize(QSize(20, 20))
        self.run_menu = QMenu(self)
        self.start_action = QAction(self._icon("play"), "Пуск", self)
        self.test_action = QAction(self._icon("test"), "Тест", self)
        self.start_action.triggered.connect(lambda: self._choose_mode(1))
        self.test_action.triggered.connect(lambda: self._choose_mode(2))
        self.run_menu.addAction(self.start_action)
        self.run_menu.addAction(self.test_action)
        self.run_btn.setMenu(self.run_menu)
        self.run_btn.clicked.connect(self._run_clicked)
        toolbar.addWidget(self.run_btn)
        self._sync_run_button()

        toolbar.addSeparator()
        self.refresh_btn = QPushButton("Обновить")
        self.refresh_btn.clicked.connect(self.refresh_values)
        toolbar.addWidget(self.refresh_btn)

        errors_btn = QPushButton("Ошибки")
        errors_btn.clicked.connect(self.show_errors)
        toolbar.addWidget(errors_btn)

        self.save_btn = QPushButton("Сохранить TOML")
        self.save_btn.clicked.connect(self.save_toml)
        toolbar.addWidget(self.save_btn)
        self.save_as_btn = QPushButton("Сохранить как…")
        self.save_as_btn.clicked.connect(self.save_toml_as)
        toolbar.addWidget(self.save_as_btn)
        self.choose_toml_btn = QPushButton("Выбрать TOML…")
        self.choose_toml_btn.clicked.connect(self.load_toml)
        toolbar.addWidget(self.choose_toml_btn)
        self._update_toml_tooltips()

    def _build_log(self) -> None:
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.appendPlainText("Журнал готов.")

    def _build_body(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("main_tabs")
        self.tabs.setDocumentMode(True)

        general = QWidget()
        general_form = QFormLayout(general)
        general_form.setContentsMargins(12, 12, 12, 12)
        self._add_specs(general_form, GENERAL_FIELDS)
        self.tabs.addTab(general, "Общие настройки")

        hp0 = QWidget()
        form0 = QFormLayout(hp0)
        form0.setContentsMargins(12, 12, 12, 12)
        form0.addRow(QLabel("Leg A"))
        self._add_specs(form0, LEG_A_FIELDS)
        form0.addRow(QLabel("Leg B"))
        self._add_specs(form0, LEG_B_FIELDS)
        self.tabs.addTab(hp0, "HP0 · катод (J10)")

        hp1 = QWidget()
        form1 = QFormLayout(hp1)
        form1.setContentsMargins(12, 12, 12, 12)
        form1.addRow(QLabel(
            "Leg A / Leg B — комплементарная пара, общие параметры"))
        self._add_specs(form1, ANODE_FIELDS)
        self.tabs.addTab(hp1, "HP1 · подложка (J11)")

        channels = QWidget()
        ch_layout = QVBoxLayout(channels)
        ch_layout.setContentsMargins(8, 8, 8, 8)
        self.ch_table = QTableWidget(12, 3)
        self.ch_table.setHorizontalHeaderLabels(CHANNEL_HEADERS)
        self.ch_table.setVerticalHeaderLabels([f"CH{ch}" for ch in range(12)])
        for ch, specs in enumerate(CHANNEL_SPECS):
            widgets = []
            for col, spec in enumerate(specs):
                widget = self._make_field(spec)
                self.ch_table.setCellWidget(ch, col, widget)
                widgets.append(widget)
            self.ch_widgets[ch] = tuple(widgets)
        ch_layout.addWidget(self.ch_table)
        self.tabs.addTab(channels, "Каналы CH0…CH11")

        timing = QWidget()
        timing_layout = QVBoxLayout(timing)
        timing_layout.setContentsMargins(8, 8, 8, 8)
        self.timing_panel = TimingPanel(settings=self.settings)
        self.timing_strip = self.timing_panel.strip
        timing_layout.addWidget(self.timing_panel)
        timing_layout.setStretch(0, 1)
        self.tabs.addTab(timing, "Сигналы за период")

        self.apply_btn = QPushButton("Применить настройки")
        self.apply_btn.clicked.connect(self.apply_settings)
        self.revert_btn = QPushButton("Вернуть значения устройства")
        self.revert_btn.setToolTip(
            "Отменить черновик и вернуть подтверждённые значения устройства "
            "без записи в контроллер")
        self.revert_btn.clicked.connect(self.revert_draft)
        self.draft_label = QLabel("Черновик: нет связи")
        self.draft_label.setAccessibleName("Состояние черновика")

        actions = QHBoxLayout()
        actions.addWidget(self.apply_btn, 1)
        actions.addWidget(self.revert_btn)
        root.addWidget(self.tabs, 1)
        root.addLayout(actions)

        self.status_label = QLabel("Не подключено")
        status_row = QHBoxLayout()
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.draft_label)
        root.addLayout(status_row)
        root.addWidget(self.log)

        self.setCentralWidget(central)

    def _add_specs(self, form: QFormLayout, specs) -> None:
        for spec in specs:
            widget = self._make_field(spec)
            form.addRow(spec.label, widget)

    def _make_field(self, spec):
        widget = make_widget(spec.kind)
        self.widgets[spec.addr] = widget
        self.kinds[spec.addr] = spec.kind
        if isinstance(widget, QComboBox):
            widget.currentIndexChanged.connect(
                lambda _i, a=spec.addr: self._on_widget_changed(a))
            widget.activated.connect(
                lambda _i, a=spec.addr: self._on_widget_changed(a, force=True))
        else:
            widget.valueChanged.connect(
                lambda _v, a=spec.addr: self._on_widget_changed(a))
        return widget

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

    # --- widget/model helpers ------------------------------------------------
    def _init_widgets(self) -> None:
        for addr in ALL_ADDRS:
            self.draft[addr] = 0
            self._set_widget_raw(addr, 0, mark_invalid=False)
        self._update_timing_strip()

    def _widget_raw(self, addr: int) -> int:
        return widget_to_raw(self.kinds[addr], self.widgets[addr])

    def _set_widget_raw(self, addr: int, raw: int, *, mark_invalid: bool = False) -> None:
        widget = self.widgets[addr]
        self._updating = True
        try:
            raw_to_widget(self.kinds[addr], widget, raw)
            if mark_invalid:
                self.invalid[addr] = raw
                set_invalid_style(widget, True, raw)
            else:
                self.invalid.pop(addr, None)
                set_invalid_style(widget, False)
        finally:
            self._updating = False

    def _on_widget_changed(self, addr: int, *, force: bool = False) -> None:
        if self._updating:
            return
        raw = self._widget_raw(addr)
        if not force and self.draft.get(addr) == raw and addr not in self.invalid:
            return
        if addr not in self.dirty:
            if addr in self.confirmed_regs:
                self.edit_base[addr] = self.confirmed_regs[addr]
            else:
                self.edit_base.pop(addr, None)
        self.dirty.add(addr)
        self.draft[addr] = raw
        if addr in self.invalid:
            del self.invalid[addr]
            set_invalid_style(self.widgets[addr], False)
        self._update_timing_strip()
        self._update_controls()

    def _update_timing_strip(self) -> None:
        self.timing_panel.set_registers(dict(self.draft))

    def _pending_changes(self) -> list[tuple[int, int]]:
        pending = []
        for addr in ALL_ADDRS:
            raw = self.draft.get(addr, 0)
            if raw != self.confirmed_regs.get(addr, 0):
                pending.append((addr, raw))
        return pending

    def _apply_device_snapshot(self, regs: dict[int, int]) -> None:
        self.confirmed_regs = {int(k): int(v) for k, v in regs.items()}
        for addr in ALL_ADDRS:
            raw = int(self.confirmed_regs.get(addr, 0))
            if addr in self.dirty:
                if addr not in self.edit_base:
                    self.edit_base[addr] = raw
                continue
            self.draft[addr] = raw
            self._set_widget_raw(addr, raw, mark_invalid=not p.value_valid(addr, raw))
        self._update_timing_strip()
        self._update_controls()

    # --- connection ----------------------------------------------------------
    def _set_connection_ui(self) -> None:
        st = self.connection_state
        if st == "connected":
            self.connect_btn.setText("Отключить")
            self.connect_btn.setIcon(self._icon("disconnect"))
            self.connect_btn.setEnabled(True)
            self.connect_btn.setStyleSheet("QPushButton { color: #1e7e34; font-weight: 600; }")
            self.conn_label.setText(f"● Подключено: {self.active_port or '?'}")
            color = "#1e7e34"
        elif st == "connecting":
            self.connect_btn.setText("Подключение…")
            self.connect_btn.setIcon(self._icon("connect"))
            self.connect_btn.setEnabled(False)
            self.connect_btn.setStyleSheet("QPushButton { color: #9a6700; font-weight: 600; }")
            self.conn_label.setText("◌ Подключение…")
            color = "#9a6700"
        elif st == "disconnecting":
            self.connect_btn.setText("Отключение…")
            self.connect_btn.setIcon(self._icon("disconnect"))
            self.connect_btn.setEnabled(False)
            self.connect_btn.setStyleSheet("QPushButton { color: #9a6700; font-weight: 600; }")
            self.conn_label.setText("◌ Отключение…")
            color = "#9a6700"
        elif st == "lost":
            self.connect_btn.setText("Подключить")
            self.connect_btn.setIcon(self._icon("connect"))
            self.connect_btn.setEnabled(True)
            self.connect_btn.setStyleSheet("QPushButton { color: #c0392b; font-weight: 600; }")
            self.conn_label.setText("● Связь потеряна")
            color = "#c0392b"
        elif st == "error":
            self.connect_btn.setText("Подключить")
            self.connect_btn.setIcon(self._icon("connect"))
            self.connect_btn.setEnabled(True)
            self.connect_btn.setStyleSheet("QPushButton { color: #c0392b; font-weight: 600; }")
            self.conn_label.setText("● Ошибка подключения")
            color = "#c0392b"
        else:
            self.connect_btn.setText("Подключить")
            self.connect_btn.setIcon(self._icon("connect"))
            self.connect_btn.setEnabled(True)
            self.connect_btn.setStyleSheet("")
            self.conn_label.setText("○ Не подключено")
            color = "#6e7681"
        self.conn_label.setStyleSheet(f"color: {color}; font-weight: 600; padding: 0 6px;")
        enabled = st == "connected"
        self.apply_btn.setEnabled(enabled)
        self.refresh_btn.setEnabled(enabled)
        if not enabled:
            self.active_mode = None
            self._pending_start = None
            self._stop_pending = False
        self._update_controls()

    def toggle_connect(self) -> None:
        if self.connection_state == "connected":
            self.connection_state = "disconnecting"
            self._set_connection_ui()
            self.worker.request_disconnect()
        elif self.connection_state in ("disconnected", "error", "lost"):
            self._connect()

    def _connect(self) -> None:
        port = self.port_combo.currentText().strip() or "AUTO"
        self.connection_state = "connecting"
        self._set_connection_ui()
        self.log.appendPlainText(f"Подключение: {port}…")
        self.worker.request_connect(port)

    def _on_connected(self, port: str, state: dict, regs: dict) -> None:
        self.connection_state = "connected"
        self.active_port = port
        self.device_state = state
        self._pending_start = None
        self._stop_pending = False
        self._apply_device_snapshot(regs)
        self._last_mode = state.get("mode", 0)
        self._set_connection_ui()
        self._update_state_view(state)
        self.log.appendPlainText(f"Подключено: {port}")

    def _on_connect_failed(self, message: str) -> None:
        self.connection_state = "error"
        self.active_port = None
        self.device_state = None
        self.active_mode = None
        self.errors_dialog.set_unknown()
        self.status_label.setText("Ошибка подключения · состояние неизвестно")
        self._set_connection_ui()
        self.log.appendPlainText(f"Подключение: {message}")

    def _on_disconnected(self) -> None:
        self.connection_state = "disconnected"
        self.active_port = None
        self.device_state = None
        self.active_mode = None
        self.apply_context = None
        self._applying = False
        self.errors_dialog.set_unknown()
        self.status_label.setText("Не подключено")
        self._set_connection_ui()
        self.log.appendPlainText("Отключено.")

    def _on_link_lost(self, message: str) -> None:
        self.connection_state = "lost"
        self.active_port = None
        self.device_state = None
        self.active_mode = None
        self.apply_context = None
        self._applying = False
        self.errors_dialog.set_unknown()
        self.status_label.setText("Связь потеряна · состояние неизвестно")
        self._set_connection_ui()
        self.log.appendPlainText(f"Связь потеряна: {message}")

    # --- state and GET -------------------------------------------------------
    def poll_status(self) -> None:
        if self.connection_state == "connected":
            self.worker.request_status()

    def _background_get(self) -> None:
        if self.connection_state == "connected" and self.apply_context is None:
            self.worker.request_get("background", background=True)

    def refresh_values(self) -> None:
        if self.connection_state != "connected":
            self.log.appendPlainText("Обновление: сначала подключитесь.")
            return
        self.log.appendPlainText("GET: запрос текущих настроек…")
        self.worker.request_get("manual")

    def _on_state_updated(self, state: dict) -> None:
        if self.connection_state != "connected":
            return
        self.device_state = state
        mode = state.get("mode", 0)
        if self._last_mode is not None and mode != self._last_mode:
            self.log.appendPlainText(f"Режим: {state.get('mode_name', '?')}")
        self._last_mode = mode
        self._update_state_view(state)

    def _on_regs_updated(self, state: dict, regs: dict, context: str) -> None:
        if self.connection_state != "connected":
            return
        self.device_state = state
        self._apply_device_snapshot(regs)
        self._update_state_view(state)
        if context == "pre_apply":
            self._handle_pre_apply(regs)
        elif context == "post_apply":
            self._finish_post_apply(regs)
        elif context == "manual":
            self.log.appendPlainText(f"GET: получено {len(regs)} регистров.")
        self._update_controls()

    def _update_state_view(self, state: dict) -> None:
        self.active_mode = state.get("mode", 0)
        self._update_controls()
        self.errors_dialog.update_state(state)
        flags = []
        if not state.get("settings_ok", True):
            flags.append("D!")
        if state.get("fault_a") or state.get("fault_b"):
            flags.append("FLT")
        if state.get("tx_failures"):
            flags.append("S!")
        if not state.get("ready", False):
            flags.append("!link")
        self.status_label.setText(
            f"{state.get('mode_name', '?')} · ready={state.get('ready')} · " +
            (" ".join(flags) if flags else "OK")
        )

    # --- apply and mode ------------------------------------------------------
    def _confirm_conflicts(self, conflicts: list[tuple[int, int, int, int]]) -> bool:
        lines = [
            f"Адрес {addr}: было {old}, на устройстве {fresh}, в черновике {want}"
            for addr, old, fresh, want in conflicts
        ]
        answer = QMessageBox.question(
            self,
            "Конфликт настроек",
            "Настройки изменились на устройстве:\n" + "\n".join(lines) +
            "\n\nПерезаписать значения устройства?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def apply_settings(self) -> None:
        if self.connection_state != "connected":
            self.log.appendPlainText("Применение: сначала подключитесь.")
            return
        if self.apply_context is not None or self._applying:
            self.log.appendPlainText("Применение уже выполняется.")
            return
        pending = self._pending_changes()
        if not pending:
            self.log.appendPlainText("Нет изменений для применения.")
            return
        self.apply_context = {
            "stage": "checking",
            "base": dict(self.confirmed_regs),
            "pending": pending,
        }
        self._update_controls()
        self.log.appendPlainText("Проверка текущих настроек (GET)…")
        self.worker.request_get("pre_apply")

    def _handle_pre_apply(self, regs: dict[int, int]) -> None:
        ctx = self.apply_context
        if not ctx or ctx.get("stage") != "checking":
            return
        base = ctx["base"]
        pending = ctx["pending"]
        conflicts: list[tuple[int, int, int, int]] = []
        send: list[tuple[int, int]] = []
        satisfied: list[tuple[int, int]] = []
        edited = False
        for addr, want in pending:
            fresh = int(regs.get(addr, 0))
            if self.draft.get(addr) != want:
                # A newer edit arrived while the pre-apply GET was in flight.
                # Keep it visible and dirty for the next Apply.
                if fresh == want:
                    self.edit_base[addr] = fresh
                edited = True
                continue
            origin = int(self.edit_base.get(addr, base.get(addr, 0)))
            if fresh == want:
                satisfied.append((addr, want))
            elif fresh != origin:
                conflicts.append((addr, origin, fresh, want))
            else:
                send.append((addr, want))
        for addr, want in satisfied:
            if self.draft.get(addr) != want:
                continue
            self.dirty.discard(addr)
            self.edit_base.pop(addr, None)
        if conflicts:
            if not self._confirm_conflicts(conflicts):
                self.apply_context = None
                self.log.appendPlainText(
                    "Применение отменено: настройки на устройстве изменились.")
                self._update_controls()
                return
            for addr, _old, _fresh, want in conflicts:
                if self.draft.get(addr) == want:
                    send.append((addr, want))
                else:
                    edited = True
        if not send:
            self.apply_context = None
            if edited:
                self.log.appendPlainText(
                    "Применение: черновик изменён во время проверки.")
            else:
                self.log.appendPlainText(
                    "Настройки уже совпадают с устройством.")
            self._update_controls()
            return
        self._applying = True
        batch_id = self.worker.request_apply(send)
        ctx["stage"] = "sending"
        ctx["batch_id"] = batch_id
        ctx["sent"] = dict(send)
        self.log.appendPlainText(f"Применение: {len(send)} SET…")
        self._update_controls()

    def _on_apply_finished(self, batch_id: int, succeeded: list, error: str,
                           cancelled: bool) -> None:
        ctx = self.apply_context
        if not ctx or ctx.get("stage") != "sending":
            return
        if ctx.get("batch_id") != batch_id:
            return
        self._applying = False
        total = len(ctx.get("pending", []))
        for addr, value in succeeded:
            if self.draft.get(addr) != int(value):
                continue
            self.dirty.discard(addr)
            self.edit_base.pop(addr, None)
        if error:
            self.log.appendPlainText(f"Применение: {error}")
        if cancelled:
            self.log.appendPlainText(
                f"Применение остановлено; применено {len(succeeded)} из {total}.")
        elif succeeded:
            self.log.appendPlainText(f"Применено SET: {len(succeeded)}.")
        sent = dict(ctx.get("sent", {}))
        if self.connection_state == "connected":
            self.apply_context = {"stage": "post_apply", "sent": sent}
            self.worker.request_get("post_apply")
        else:
            self.apply_context = None
        self._update_controls()

    def _finish_post_apply(self, regs: dict[int, int]) -> None:
        ctx = self.apply_context or {}
        for addr, sent in (ctx.get("sent") or {}).items():
            sent_value = int(sent)
            if (self.draft.get(addr) != sent_value
                    and int(regs.get(addr, sent_value)) == sent_value):
                self.edit_base[addr] = sent_value
        self.apply_context = None

    def _on_command_rejected(self, message: str) -> None:
        self.log.appendPlainText(f"Команда: {message}")

    def _on_worker_log(self, message: str) -> None:
        self.log.appendPlainText(message)

    def _apply_in_progress(self) -> bool:
        return bool(self._applying or self.apply_context is not None)

    def _start_block_reason(self) -> str | None:
        if self.connection_state != "connected":
            return "нет подключения"
        if self._apply_in_progress():
            return "идёт применение настроек"
        state = self.device_state
        if state is None or not state.get("ready", False):
            return "контроллер не готов"
        if not state.get("settings_ok", True):
            return "недопустимые задержки на устройстве"
        if self.invalid:
            return "есть недопустимые значения"
        pending = self._pending_changes()
        if pending:
            return f"черновик не применён ({len(pending)})"
        return None

    def _update_draft_state(self) -> None:
        connected = self.connection_state == "connected"
        pending = self._pending_changes() if connected else []
        if not connected:
            self.draft_label.setText("Черновик: нет связи")
            self.draft_label.setStyleSheet("color: #6e7681;")
            self.revert_btn.setEnabled(False)
        elif pending:
            self.draft_label.setText(
                f"Черновик не применён: {len(pending)}")
            self.draft_label.setStyleSheet(
                "color: #d29922; font-weight: 600;")
            self.revert_btn.setEnabled(not self._apply_in_progress())
        else:
            self.draft_label.setText("Черновик совпадает с устройством")
            self.draft_label.setStyleSheet("color: #2ea043;")
            self.revert_btn.setEnabled(False)

    def _update_controls(self) -> None:
        self._update_draft_state()
        self._sync_run_button()

    def revert_draft(self) -> None:
        if self.connection_state != "connected":
            return
        if self._apply_in_progress():
            self.log.appendPlainText(
                "Возврат черновика недоступен во время применения.")
            return
        self.dirty.clear()
        self.edit_base.clear()
        self.invalid.clear()
        self._apply_device_snapshot(dict(self.confirmed_regs))
        self.log.appendPlainText(
            "Черновик возвращён к значениям устройства.")

    def _choose_mode(self, mode: int) -> None:
        mode = int(mode)
        if mode == 0:
            self._request_stop()
            return
        self.selected_mode = mode
        if self.connection_state != "connected":
            self.log.appendPlainText("Режим: сначала подключитесь.")
            self._update_controls()
            return
        if self._pending_start is not None:
            self.log.appendPlainText("Запуск уже ожидает подтверждения.")
            self._update_controls()
            return
        reason = self._start_block_reason()
        if reason is not None:
            self.log.appendPlainText(f"Запуск запрещён: {reason}.")
            self._update_controls()
            return
        if not self.worker.request_mode(mode):
            self.log.appendPlainText("Режим: запуск не принят.")
            self._update_controls()
            return
        self._pending_start = mode
        self.log.appendPlainText(f"Режим: запрос {p.MODE_NAMES.get(mode, '?')}")
        self._update_controls()

    def _request_stop(self) -> None:
        if (self.apply_context
                and self.apply_context.get("stage") == "checking"):
            self.apply_context = None
            self.log.appendPlainText("Применение отменено: нажат Стоп.")
        self._pending_start = None
        self._stop_pending = True
        self.worker.request_stop()
        self.log.appendPlainText("Стоп: запрос…")
        self._update_controls()

    def _run_clicked(self) -> None:
        if self.connection_state != "connected":
            return
        if (self.active_mode in (1, 2) or self._pending_start is not None
                or self._stop_pending):
            self._request_stop()
        else:
            self._choose_mode(self.selected_mode)

    def _on_mode_finished(self, mode: int, _state) -> None:
        if mode == 0:
            self._stop_pending = False
        if mode == 0 or mode == self._pending_start:
            self._pending_start = None
        self._update_controls()

    def _sync_run_button(self) -> None:
        connected = self.connection_state == "connected"
        pending = self._pending_start is not None
        running = self.active_mode in (1, 2)
        if running or pending or self._stop_pending:
            self.run_btn.setText("Стоп")
            self.run_btn.setIcon(self._icon("stop"))
            self.run_btn.setMenu(None)
            self.run_btn.setEnabled(connected)
            self.start_action.setEnabled(False)
            self.test_action.setEnabled(False)
            return
        if self.selected_mode == 2:
            self.run_btn.setText("Тест")
            self.run_btn.setIcon(self._icon("test"))
        else:
            self.run_btn.setText("Пуск")
            self.run_btn.setIcon(self._icon("play"))
        self.run_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.run_btn.setMenu(self.run_menu)
        can_start = connected and self._start_block_reason() is None
        self.run_btn.setEnabled(can_start)
        self.start_action.setEnabled(can_start)
        self.test_action.setEnabled(can_start)

    def set_mode(self, mode: int) -> None:
        self._choose_mode(mode)

    def show_errors(self) -> None:
        self.errors_dialog.show()
        self.errors_dialog.raise_()

    # --- TOML ----------------------------------------------------------------
    @staticmethod
    def _read_toml_file(path: Path) -> tuple[str | None, dict[int, int]]:
        import tomlkit

        doc = tomlkit.loads(path.read_text(encoding="utf-8"))
        for key in doc.keys():
            if key not in ("port", "registers"):
                raise ValueError(f"неизвестная секция [{key}]")
        port = None
        if "port" in doc:
            table = doc["port"]
            if not isinstance(table, dict):
                raise ValueError("секция [port] должна быть таблицей")
            for key in table.keys():
                if key != "device":
                    raise ValueError(f"неизвестный ключ port.{key}")
            if "device" in table:
                device = table["device"]
                if not isinstance(device, str) or not device.strip():
                    raise ValueError("port.device должна быть непустой строкой")
                port = device.strip()
        regs: dict[int, int] = {}
        if "registers" in doc:
            table = doc["registers"]
            if not isinstance(table, dict):
                raise ValueError("секция [registers] должна быть таблицей")
            for key, value in table.items():
                try:
                    addr = int(str(key), 10)
                except ValueError as exc:
                    raise ValueError(f"адрес регистра {key!r} не число") from exc
                if addr < p.REG_PERIOD or addr >= p.NUM_REGS:
                    raise ValueError(f"адрес {addr} вне диапазона 2..48")
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError(f"регистр {addr}: ожидается целое число")
                raw = int(value)
                if not p.value_valid(addr, raw):
                    raise ValueError(f"регистр {addr}: значение {raw} вне диапазона")
                regs[addr] = raw
        return port, regs

    def load_toml_file(self, path: str | Path, *, autoload: bool = False) -> bool:
        try:
            port, regs = self._read_toml_file(Path(path))
        except Exception as exc:
            self.log.appendPlainText(f"TOML не загружен: {exc}")
            return False
        for addr, raw in regs.items():
            if addr not in self.dirty and addr in self.confirmed_regs:
                self.edit_base[addr] = self.confirmed_regs[addr]
            self.dirty.add(addr)
            self.draft[addr] = raw
            self._set_widget_raw(addr, raw, mark_invalid=False)
        if port:
            if self.connection_state == "connected":
                if port != self.active_port:
                    self.log.appendPlainText(
                        f"TOML: порт {port} не применён, активен {self.active_port}.")
            else:
                self.port_combo.setEditText(port)
        self.settings.setValue("last_toml", str(path))
        self._update_toml_tooltips()
        self._update_timing_strip()
        self._update_controls()
        prefix = "Автозагружено" if autoload else "Загружено"
        self.log.appendPlainText(f"{prefix}: {path} (применение — по кнопке)")
        return True

    def save_toml_file(self, path: str | Path) -> bool:
        import tomlkit

        doc = tomlkit.document()
        doc["port"] = {"device": self.port_combo.currentText().strip()}
        table = tomlkit.table()
        for addr in ALL_ADDRS:
            table[str(addr)] = int(self.draft.get(addr, 0))
        doc["registers"] = table
        try:
            Path(path).write_text(tomlkit.dumps(doc), encoding="utf-8")
        except OSError as exc:
            self.log.appendPlainText(f"TOML не сохранён: {exc}")
            return False
        self.settings.setValue("last_toml", str(path))
        self._update_toml_tooltips()
        self.log.appendPlainText(f"Сохранено: {path}")
        return True

    def _last_toml_path(self) -> str:
        return str(self.settings.value("last_toml", "") or "")

    def _update_toml_tooltips(self) -> None:
        path = self._last_toml_path()
        if path:
            self.save_btn.setToolTip(f"Сохранить черновик в {path}")
        else:
            self.save_btn.setToolTip(
                "Сохранить черновик в TOML (первый раз — с выбором файла)")
        self.save_as_btn.setToolTip(
            "Выбрать новый файл TOML и сохранить черновик")
        self.choose_toml_btn.setToolTip(
            "Открыть другой TOML и запомнить его как текущий")

    def save_toml(self) -> None:
        path = self._last_toml_path()
        if not path or not Path(path).is_file():
            self.save_toml_as()
            return
        self.save_toml_file(path)

    def save_toml_as(self) -> None:
        initial = self._last_toml_path() or "hipims.toml"
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить конфигурацию как", initial, "TOML (*.toml)")
        if path:
            self.save_toml_file(path)

    def load_toml(self) -> None:
        initial = self._last_toml_path()
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать конфигурацию TOML", initial, "TOML (*.toml)")
        if path:
            self.load_toml_file(path)

    def _autoload_last_toml(self) -> None:
        path = self._last_toml_path()
        if not path:
            return
        if not Path(path).is_file():
            self.log.appendPlainText(f"Автозагрузка: файл не найден: {path}")
            return
        self.load_toml_file(path, autoload=True)

    # --- UI state persistence ------------------------------------------------
    def _restore_timing_view(self) -> None:
        try:
            zoom = float(self.settings.value("ui/timing_zoom", 1.0))
        except (TypeError, ValueError):
            zoom = 1.0
        try:
            scroll = float(self.settings.value("ui/timing_scroll", 0.0))
        except (TypeError, ValueError):
            scroll = 0.0
        self.timing_panel.set_view(zoom, scroll, emit=False)
        raw_styles = self.settings.value("ui/signal_styles", "")
        if isinstance(raw_styles, str) and raw_styles.strip():
            try:
                data = json.loads(raw_styles)
            except (TypeError, ValueError):
                data = None
            if isinstance(data, dict):
                parsed: dict[str, tuple[str, float]] = {}
                for key, value in data.items():
                    if (isinstance(key, str)
                            and isinstance(value, (list, tuple))
                            and len(value) == 2):
                        parsed[key] = (str(value[0]), value[1])
                self.timing_strip.set_signal_styles(parsed)
        try:
            tab = int(self.settings.value("ui/tab_index", 0))
        except (TypeError, ValueError):
            tab = 0
        if 0 <= tab < self.tabs.count():
            self.tabs.setCurrentIndex(tab)

    def _save_timing_view(self, *_args) -> None:
        self.settings.setValue("ui/timing_zoom", float(self.timing_panel.zoom()))
        self.settings.setValue("ui/timing_scroll",
                               float(self.timing_panel.scroll_fraction()))
        styles = self.timing_strip.custom_signal_styles()
        if styles:
            self.settings.setValue("ui/signal_styles",
                                   json.dumps(styles, sort_keys=True))
        else:
            self.settings.remove("ui/signal_styles")

    # --- lifecycle -----------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_timing_view()
        self.settings.setValue("ui/tab_index", int(self.tabs.currentIndex()))
        self.settings.sync()
        self.timer.stop()
        self.get_timer.stop()
        self.worker.shutdown()
        self.worker.wait(2000)
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())
