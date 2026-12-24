# PyQt6 GUI

![HiPIMS Controller GUI](img/HiPIMS-Controller-GUI.png)

Language: **English** | [Русский](gui_ru.md)

The PC operator console for HiPIMS Controller v099 is a PyQt6 application in
[`scripts/gui/`](../scripts/gui). It talks to the STM32F103C8T6 over USART1
(115200 8N1) with the binary protocol described in
[`uart-protocol.md`](uart-protocol.md); the short implementation map is
[PC and USART](map/gui.md). The same code can run against an in-process device
simulator (`SIM`) without a board.

## 1. Installation and launch

The Python package lives in [`scripts/`](../scripts/README.md):

```sh
cd scripts
python -m venv .venv
.venv/Scripts/python -m pip install -U pip
.venv/Scripts/python -m pip install -e ".[gui]"
.venv/Scripts/python -m gui
```

In Linux/macOS use `.venv/bin/python`; after installation the `hipims-gui`
console script does the same as `python -m gui`. Dependencies are listed in
[`scripts/pyproject.toml`](../scripts/pyproject.toml): `pyserial`, `tomlkit`,
and the optional `gui` group with `PyQt6`.

Do not set `QT_QPA_PLATFORM` for a normal desktop launch — Qt selects `windows`
or `xcb` itself. If the variable was left over from tests, set it in cmd with
quotes (`set "QT_QPA_PLATFORM=offscreen"`); without quotes the value gets a
trailing space and Qt aborts with «no Qt platform plugin could be initialized».
[`sanitize_qt_platform()`](../scripts/gui/__main__.py#L11) trims whitespace and
drops an unusable Windows platform name automatically.

### Standalone executable

Standalone builds are produced by [`build_release.py`](../scripts/build_release.py)
from the PyInstaller configuration in
[`packaging/hipims-gui.spec`](../scripts/packaging/hipims-gui.spec). Install the
build extra once, then run the script:

```sh
cd scripts
.venv/Scripts/python -m pip install -e ".[gui,build]"
.venv/Scripts/python build_release.py
```

The single self-contained file is written to `scripts/releases/`:
`HiPIMS-Controller-v099-windows-x64.exe` on Windows 10/11 x64 (on Linux the
same command produces `HiPIMS-Controller-v099-linux-x64`). Python, PyQt6/Qt
plugins and the SVG icons are inside; no Python installation is needed on the
target PC. `scripts/releases/` is ignored by git.

The window and executable icon is [`app.svg`](../scripts/gui/icons/app.svg);
[`make_icon.py`](../scripts/packaging/make_icon.py) renders `app.png` and the
multi-size `app.ico` from it. The Windows exe embeds `app.ico`, while the
window icon at runtime comes from `app.svg`.

One x64 executable covers both Windows 10 and Windows 11; separate builds are
not needed. Windows 8/8.1 is outside the supported range of the current
Python 3.13 + PyQt6 6.12/Qt 6.12 stack; supporting it would require a separate
legacy build with an older Python/Qt toolchain.

## 2. Connection, mode and run controls

The toolbar contains:

* **Порт:** `AUTO`, `SIM`, or a manual COM port. `AUTO` probes USB COM ports
  (ports with a `vid`) with a short `PING` and accepts only a CRC-valid
  `OK(PING)`; legacy/virtual ports are not opened. The **Порты** button refreshes
  the list. A real controller is connected to J4 (USART1, 115200 8N1).
* **Подключить / Отключить** with the [`connect.svg`](../scripts/gui/icons/connect.svg)
  and [`disconnect.svg`](../scripts/gui/icons/disconnect.svg) plug/unplug icons
  and a separate state indicator: disconnected, connecting, connected with the
  port, link lost, or connection error. Connection, `AUTO` detection and the
  initial `GET` run in the background worker; the window is considered connected
  only after a successful `GET`.
* **Пуск / Тест / Стоп** — one split button with a drop-down menu («Пуск» = `On`,
  «Тест» = `Test`). While a mode is active, a start is waiting for confirmation
  or Stop is pending, the button becomes the common «Стоп» (`Off`) and stays
  enabled during Apply. A start requires an explicit command after a successful
  `GET`; it is refused while settings are being applied, while draft values
  differ from the confirmed device snapshot, while values are invalid or when
  the controller is not ready
  ([`_start_block_reason()`](../scripts/gui/main_window.py#L701)). Stop
  invalidates queued `On`/`Test` and `RESET` requests, cancels a pending start
  and suppresses stale replies; after a confirmed `Off` a new explicit start is
  possible. There is no automatic start and no duplicate start while one is
  pending.
* **Обновить** requests a fresh `GET`; **Ошибки** opens the Errors window;
  **Сохранить TOML**, **Сохранить как…** and **Выбрать TOML…** manage the
  configuration file (section 6).

On link loss the stale `OK` values are cleared, the Errors window switches to
unknown (`?`, «нет данных», `—`), and Apply/Run stay disabled until the next
successful `GET`. The worker performs all serial I/O in a separate `QThread`;
one request is in flight at a time, `STATUS` and background `GET` are coalesced,
and «Стоп» cancels the remaining queued `SET`s of the batch and sends `MODE 0`
ahead of them. A Stop also bumps the worker epoch so a delayed or queued start
and a queued reset are dropped instead of running after Stop.

## 3. Tabs and fields

The window is split into five tabs; the active tab is stored in `QSettings`
(`ui/tab_index`) and restored on start. The Apply button, status line and log
stay below the tabs.

| Tab | Contents |
| --- | --- |
| «Общие настройки» | **Period (общий), мкс** — the full period for all channels. The FPGA and flash store the period without the two 500 µs margins, so the form shows the full value and subtracts 50 000 on write. |
| «HP0 · катод (J10)» | **Leg A enable** (Off/On, register 48, default On) and **Leg A width, мкс**; below the heading «Leg B» — **Leg B enable**, **Leg B delay, мкс**, **Leg B width, мкс**. |
| «HP1 · подложка (J11)» | Caption «Leg A / Leg B — комплементарная пара, общие параметры»; shared fields **Anode enable**, **Anode period, мкс**, **Anode delay, мкс**, **Anode duration, мкс**, **Anode deadtime, нс**. |
| «Каналы CH0…CH11» | Table of 12 channels (vertical headers `CH0…CH11`) with **Enable**, **Delay, мкс**, **Width, мкс**. |
| «Сигналы за период» | Timing strip and zoom/end/scroll controls (section 4). |

Notes:

* **Leg A enable** controls the cathode pulse. Switching it Off allows runs
  without the cathode while the substrate (HP1) and CH channels keep working.
  In the timing strip the `HP0 A` row is hidden when Leg A enable is Off and
  its calculated output stays low; Leg B is then no longer blocked by Leg A's
  request window. The LCD menu has the same Enable switch under Leg A; the
  default is On, so old flash keeps the cathode running after an upgrade.
* **HP1 / подложка** has two bridge halves A and B, but the FPGA generates them
  complementarily from one register set, therefore HP1 shows shared pair fields.
  The LCD menu still calls this channel «HP2 - Anode» for historical reasons;
  the GUI tab is «HP1 · подложка (J11)».
* **Leg A width** has no 1 ms edit factor in the LCD menu; in the GUI all time
  fields use the same unit and step rules below.
* **Units and steps.** Time fields are microseconds with two decimals, always
  snapped to one 50 MHz cycle (0.02 µs) in
  [`CycleSpinBox`](../scripts/gui/widgets.py#L12). Anode deadtime is in
  nanoseconds, stepped and snapped by 20 ns with the suffix « нс» in
  [`DeadtimeSpinBox`](../scripts/gui/widgets.py#L34); it is an addition on top
  of the hard 300 ns dead-time floor (0…100 raw cycles = 0…2000 ns).
* Field labels and the field catalogue are in
  [`fields.py`](../scripts/gui/fields.py). The HP1 shared pair and Leg A/Leg B
  groupings are created in [`_build_body()`](../scripts/gui/main_window.py#L192).

## 4. Draft, Apply, conflicts and invalid values

The confirmed device snapshot is kept separately from the form draft. The status
row shows the draft state: «Черновик совпадает с устройством», «Черновик не
применён: N» or «Черновик: нет связи». Only fields whose draft value differs
from the confirmed snapshot are sent when **Применить настройки** is clicked.
Start and Test are blocked while the draft differs from the device (values are
compared, not just the dirty flag), while values are invalid, or while the
controller is not ready; **Вернуть значения устройства**
([`revert_draft()`](../scripts/gui/main_window.py#L740)) restores the draft from
the confirmed snapshot locally and sends no `SET`. The Apply order is:

1. A fresh `GET` is requested; the value at the moment editing started is
   compared with the returned snapshot
   ([`_handle_pre_apply()`](../scripts/gui/main_window.py#L593)).
2. If the device changed a field behind the draft, a confirmation dialog shows
   the conflict ([`_confirm_conflicts()`](../scripts/gui/main_window.py#L558));
   cancelling leaves the draft unchanged and sends nothing.
3. On confirmation the changed fields are sent as `SET` commands in order, then
   a control `GET` refreshes the snapshot. A succeeded field is removed from the
   dirty set only if its current draft is still the sent value
   ([`_on_apply_finished()`](../scripts/gui/main_window.py#L654)); a failed
   field and a newer edit stay in the draft for the next Apply.

During the checking `GET`, the `SET` batch and the post-apply `GET` Start/Test
are blocked and Stop remains available. A newer draft edit made while Apply is
in flight is preserved: the post-apply snapshot updates the conflict baseline
without overwriting it, and an already matching value edited after the
pre-apply `GET` stays dirty for the next Apply.

Periodic `STATUS` runs every 500 ms and background `GET` every 2 s; neither
overwrites fields changed by the operator. If there are no changes, the log
shows «Нет изменений» and no `SET` is sent.

A register read from the device outside its valid range is marked in red with a
tooltip; the raw value is kept and the field is not sent until the operator
explicitly changes it. This also applies to damaged values loaded from TOML or
received in a `GET`.

## 5. Timing strip

The «Сигналы за период» tab contains [`TimingPanel`](../scripts/gui/timing_strip.py#L403)
with [`TimingStrip`](../scripts/gui/timing_strip.py#L68), drawn like a logic
analyser:

* Rows `HP0 A`, `HP0 B`, `Подложка A`, `Подложка B`, `CH0…CH11`, but only signals
  that
  are enabled in the form are shown (the timeline still computes all 16 rows).
  If nothing is enabled the strip shows «Нет включённых сигналов». Every shown
  signal is drawn as a continuous logic trace: the low level spans the full
  window width, while high pulses add transitions and high levels (as in
  Kingst), so the zero state stays visible on enabled idle channels too.
* Default trace colours follow the Kingst palette in row order (violet, blue,
  green, yellow, orange, red, …); colours and line width (`0.5…8 px`, default
  `1.6 px`) are edited per shown signal in the **Вид сигналов…** dialog
  ([`SignalStyleDialog`](../scripts/gui/signal_style_dialog.py#L29)). The
  «По умолчанию» button restores Kingst colours and line width. Changes are
  stored in `QSettings` as `ui/signal_styles` and restored on start.
* The strip stretches vertically with the window: row height and logic-level
  swing are recomputed from the available height
  ([`_row_metrics()`](../scripts/gui/timing_strip.py#L85)).
* The time axis zero is the Leg A (cathode) start at `MARGIN_PRE` = 25 000
  cycles (500 µs) inside the full period; time to the left of zero is negative.
  A full 10 ms period therefore shows −500…+9500 µs (1 ms → −500…+500 µs). The
  pre-roll is a fixed FPGA margin, not a form field: Leg B, anode and channel
  delays are measured from the Leg A start (for example, Leg B Delay 200 µs
  starts at +200 µs, absolute cycle 35 000).
* Geometry is computed without Qt in [`build_timeline()`](../scripts/hipims/timing.py#L474):
  full period = raw period + 50 000, Leg A starts at 25 000, negative delays and
  segments beyond the period are clipped, disabled channels stay in the
  geometry but are hidden in the strip, dense PWM is shown as a band, and an
  invalid period shows a message instead of a picture. Anode legs A/B are
  computed in
  [`_anode_legs()`](../scripts/hipims/timing.py#L319): complementary PWM burst
  (`REG_ANODE_PERIOD + 1` cycles), dead time 15 cycles (300 ns) +
  `REG_ANODE_DEADTIME`, A priority, pulses cut by the window end.
* HP0 A/B are calculated as the effective outputs of `pulse_channel` and
  `leg_interlock` in [`_hp0_legs()`](../scripts/hipims/timing.py#L386), not as
  raw request windows: the registered pipeline delays the outputs by two cycles
  (a window starting at 25 000 appears at 25 002), Leg A has priority on
  overlapping requests and the 50-cycle (1 µs) dead time is enforced. Leg A Off
  removes its request while Leg B keeps working. This is a calculated model of
  the RTL, also marked in the row tooltip, not a measured waveform; it is
  checked cycle by cycle against GHDL in
  [`tb_hp0_interlock.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd)
  for coincident and partially overlapping requests, B before A, Leg A Off, the
  exact 51/52-cycle dead-time boundary and a window crossing the period end.
* The strip follows the form draft live, including a loaded TOML.
* The vertical cursor follows the mouse inside the plot: a thin line spans the
  ruler to the last row and a badge near the top shows the signed time relative
  to the Leg A start (for example `-250 мкс`, `0 мкс`, `200.02 мкс`), also in a
  zoomed/scrolled window. The zero line itself is drawn at the Leg A start. It
  disappears when the pointer leaves the plot; the row tooltip still shows
  signal parameters. Pixel-to-cycle mapping is
  [`cycles_at_pixel()`](../scripts/hipims/timing.py#L585), the current readout
  is [`cursor_us()`](../scripts/gui/timing_strip.py#L180).

Controls:

* **Масштаб** — zoom slider 1–64×; the actual zoom is shown fractionally (for
  example ×8.33 for 1200 µs on a 10 ms period).
* **От, мкс** — slider plus exact field for the left edge of the visible window
  in signed microseconds relative to the Leg A start; the current right edge is
  kept.
* **До, мкс** — slider plus exact field for the right edge in the same signed
  units; the left edge is adjusted only when the minimum window (1/64 of the
  period) would be violated. Both boundaries are clamped to the period and can
  be negative (for example −500…+1200 µs on a 10 ms period).
* Horizontal **scrollbar** moves the window without changing its span; zooming
  keeps the view centre.
* **По периоду** returns to 1× and the full period (−500…+9500 µs on a 10 ms
  period).
* **Центр по запуску** centers the visible window on the Leg A (cathode) start,
  i.e. on 0. In a zoomed window the current span is kept and only the position
  changes; at 1× it selects a 1000 µs window (500 µs on each side of the start,
  −500…+500 µs). The window is clamped to the period bounds; the helper is
  [`window_for_center()`](../scripts/hipims/timing.py#L602) and the button
  handler is [`center_on_start()`](../scripts/gui/timing_strip.py#L621).
* **По границам сигнала** zooms the window to the extent of the enabled signals
  from the leftmost to the rightmost active edge with a 5 % margin on each side
  (never narrower than 1/64 of the period); the button is disabled when no
  enabled signal has activity. The helpers are
  [`signal_bounds()`](../scripts/hipims/timing.py#L615) and
  [`window_for_signals()`](../scripts/hipims/timing.py#L645); the button handler
  is [`fit_signal_bounds()`](../scripts/gui/timing_strip.py#L632).
* All display buttons (**По периоду**, **По границам сигнала**, **Центр по
  запуску**, **Вид сигналов…**) are placed in one row below the zoom,
  «От»/«До» and pan sliders.
* **Вид сигналов…** opens a dialog for all 16 signals, including disabled ones:
  click a colour swatch to choose a trace colour and set the line width in `px`;
  «По умолчанию» restores Kingst defaults. The button is available whenever the
  period is valid. Colour/width changes are applied live and stored as
  `ui/signal_styles`; the dialog geometry is stored as
  `ui/style_dialog_geometry`.
* Zoom, scroll (including the signed «От»/«До» window), trace styles and the
  style dialog geometry are stored in `QSettings` (`ui/timing_zoom`,
  `ui/timing_scroll`, `ui/signal_styles`, `ui/style_dialog_geometry`) and
  restored on start
  ([`_restore_timing_view()`](../scripts/gui/main_window.py#L974),
  [`_save_timing_view()`](../scripts/gui/main_window.py#L1005)).
* Visible window and signed ticks are computed in
  [`visible_window()`](../scripts/hipims/timing.py#L125),
  [`window_for_end()`](../scripts/hipims/timing.py#L139),
  [`window_for_start()`](../scripts/hipims/timing.py#L159) and
  [`window_ticks()`](../scripts/hipims/timing.py#L227); zero is
  [`relative_us()`](../scripts/hipims/timing.py#L176) of `MARGIN_PRE`.

## 6. TOML configuration

TOML stores the connection port and a snapshot of raw register values. The
sample file is [`scripts/hipims.toml`](../scripts/hipims.toml); the format is:

```toml
[port]
device = "COM5"

[registers]
2 = 450000
3 = 5000
48 = 1
```

* `[port] device` is `AUTO`, `SIM` or a COM port name. The `[registers]` table
  contains addresses 2..48 (47 values) in raw 50 MHz cycles; values are checked
  by the same [`value_valid()`](../scripts/hipims/protocol.py#L75) policy as
  the firmware.
* The whole file is validated before the form is touched
  ([`_read_toml_file()`](../scripts/gui/main_window.py#L842)): only the `port`
  and `registers` sections are allowed, `device` must be a non-empty string,
  register keys must be integers 2..48, values must be integers (not strings or
  booleans) inside the valid range. Any error rejects the whole file and leaves
  the form, draft and port unchanged.
* Loading fills the draft only and does not apply anything
  ([`load_toml_file()`](../scripts/gui/main_window.py#L882)). The port is
  placed into the port combo only while disconnected; if the window is already
  connected to another port, the active port is kept and a note is written to
  the log. Loaded registers are marked as dirty and will be sent on Apply.
* Saving works offline and writes all 47 draft values plus the current port
  ([`save_toml_file()`](../scripts/gui/main_window.py#L909)). **Сохранить TOML**
  writes to the remembered file without a dialog
  ([`save_toml()`](../scripts/gui/main_window.py#L943)); the dialog opens only
  when no file is remembered or the file disappeared. **Сохранить как…**
  selects a new file ([`save_toml_as()`](../scripts/gui/main_window.py#L950));
  **Выбрать TOML…** opens and loads another file
  ([`load_toml()`](../scripts/gui/main_window.py#L957)). Button tooltips show
  the current path.
* The last loaded/saved path is kept in `QSettings` (`last_toml`) and loaded
  automatically at start ([`_autoload_last_toml()`](../scripts/gui/main_window.py#L964)).
  If the remembered file is missing, the event is logged and the window starts
  with defaults; autoload only fills the draft and never sends `SET`.

## 7. SIM mode

Select `SIM` in the port combo to work without a board. The window uses
[`SimHipims`](../scripts/hipims/sim.py#L46) through
[`LoopbackLink`](../scripts/hipims/sim.py#L153): `PING/GET/SET/MODE/RESET/STATUS`
work in-process with strict payload lengths, the same 47-register range policy
(Leg A enable defaults to On), and `MODE` refusal (falls back to `Off`) when
delays are invalid or the link is not ready. The simulator records `set_log`,
`set_count` and `mode_count` counters for tests. `SIM` is useful for checking
the form, TOML and timing strip without hardware, but it does not replace the
firmware host checks (see [`uart-protocol.md`](uart-protocol.md), section 8).

## 8. Errors window and log

The **Ошибки** button opens [`ErrorsDialog`](../scripts/gui/errors_dialog.py#L8)
with live fields from the `STATE`/`DATA` status header:

| Field | Meaning |
| --- | --- |
| Режим | `Off`, `On`, `Test` |
| Связь | `OK` or «нет связи» |
| Задержки (D!) | `OK` or `D!` — a stored delay is outside −25 000…8 363 607 |
| HP1 A / HP1 B | live anode fault flags: `OK` or `FLT` |
| Ошибки записи SPI | failed SPI writes counter |
| NACK | rejected SPI attempts counter |
| Перезагрузки ПЛИС | detected FPGA reboots counter |
| Потери связи | link loss counter |

When the link is down or was never established, [`set_unknown()`](../scripts/gui/errors_dialog.py#L51)
shows `?`, «нет данных» and `—` instead of stale values. A `D!` flag means
`On`/`Test` will be refused and a running mode is stopped to `Off`; fix the
delay in the menu or the GUI and select the mode again. The log below the tabs
keeps the last 2000 lines of connection, Apply, TOML and error messages.

## 9. Source layout and architecture

| File | Role |
| --- | --- |
| [`scripts/gui/main_window.py`](../scripts/gui/main_window.py#L58) | Main window, toolbar, tabs, draft/snapshot, Apply/GET logic, TOML actions, timing panel embedding |
| [`scripts/gui/fields.py`](../scripts/gui/fields.py) | `FieldSpec` catalogue, labels and `ALL_ADDRS` |
| [`scripts/gui/widgets.py`](../scripts/gui/widgets.py#L12) | `CycleSpinBox`, `DeadtimeSpinBox`, raw-value conversion, invalid style |
| [`scripts/gui/worker.py`](../scripts/gui/worker.py#L27) | `LinkWorker` `QThread`: serial I/O, priority queue, coalescing, Stop epoch invalidating queued starts/resets, async connect |
| [`scripts/gui/timing_strip.py`](../scripts/gui/timing_strip.py#L68) | `TimingStrip` painting and `TimingPanel` controls |
| [`scripts/gui/signal_style_dialog.py`](../scripts/gui/signal_style_dialog.py#L29) | «Вид сигналов…» dialog: colour and line width per signal |
| [`scripts/hipims/timing.py`](../scripts/hipims/timing.py#L474) | Pure period-timing geometry without Qt (including the calculated HP0 interlock model) |
| [`scripts/gui/errors_dialog.py`](../scripts/gui/errors_dialog.py#L8) | Errors window |
| [`scripts/gui/__main__.py`](../scripts/gui/__main__.py#L11) | Entry point and `QT_QPA_PLATFORM` sanitising |
| [`scripts/hipims/protocol.py`](../scripts/hipims/protocol.py), [`link.py`](../scripts/hipims/link.py), [`sim.py`](../scripts/hipims/sim.py) | Frame layer, strict serial link and simulator |

The worker priority order is urgent/Stop `0/−100`, user `10`, Apply `20`,
background GET `85`, STATUS `90`. Only the worker touches the serial port;
the GUI thread only enqueues commands and receives signals.

## 10. Tests

From `scripts/` run the PC unit tests:

```sh
set "QT_QPA_PLATFORM=offscreen"
.venv/Scripts/python -m unittest discover -s tests -v
```

In Linux/macOS set `QT_QPA_PLATFORM=offscreen` for the command. Currently there
are 75 tests: [`test_protocol.py`](../scripts/tests/test_protocol.py),
[`test_link.py`](../scripts/tests/test_link.py),
[`test_sim.py`](../scripts/tests/test_sim.py),
[`test_timing.py`](../scripts/tests/test_timing.py) (no Qt), and
[`test_gui.py`](../scripts/tests/test_gui.py) (Qt offscreen, skipped when PyQt6
is not installed). GUI tests cover connection and icons, TOML save/load and
autoload, units and invalid values, GET/conflicts, Apply and Stop priority,
Stop invalidating queued starts/resets, start guards during Apply and on draft
mismatch, local revert, preserving newer drafts during Apply, link loss, timing
strip painting and vertical stretch, only enabled signals, all-channel
colour/line dialog (geometry and `ui/signal_styles`), mouse cursor time readout,
«Центр по запуску» button, signed «От»/«До» bounds and their persistence, «По
границам сигнала», tabs, Leg A enable, HP0 interlock geometry, SIM
and `QT_QPA_PLATFORM` normalisation.

Firmware-side checks are described in [`uart-protocol.md`](uart-protocol.md),
section 8. For a headless session keep the `QT_QPA_PLATFORM` setting in a
separate cmd window so it does not affect a normal GUI launch.

## 11. What to change together

* Window, fields or UI behaviour: [`scripts/gui/`](../scripts/gui),
  [`scripts/tests/test_gui.py`](../scripts/tests/test_gui.py), this page and
  [`gui_ru.md`](gui_ru.md), [`map/gui.md`](map/gui.md),
  [`scripts/README.md`](../scripts/README.md).
* New register or range: [`hipims_spi.h`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_spi.h),
  [`protocol.py`](../scripts/hipims/protocol.py), [`sim.py`](../scripts/hipims/sim.py),
  [`fields.py`](../scripts/gui/fields.py), [`main_window.py`](../scripts/gui/main_window.py)
  and the menu table if the LCD menu should follow.
* Timing geometry: [`hipims/timing.py`](../scripts/hipims/timing.py),
  [`timing_strip.py`](../scripts/gui/timing_strip.py),
  [`test_timing.py`](../scripts/tests/test_timing.py) and this page.
