# PC ↔ STM32 binary USART protocol and Python GUI

Language: **English** | [Русский](uart-protocol_ru.md)

This document describes the binary exchange between the PC tools in
[`scripts/`](../scripts/README.md) and the STM32F103C8T6 firmware over USART1
(PA9 TX, PA10 RX, 115200 8N1). The PyQt6 GUI built on top of it is described
separately in [`gui.md`](gui.md) ([Русский](gui_ru.md)). The same port also
carries the debug console, now through the same TX ring.

Firmware side: [`hipims_uart.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c)
and [`hipims_uart.h`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_uart.h).
PC side: [`scripts/hipims/protocol.py`](../scripts/hipims/protocol.py),
[`scripts/hipims/link.py`](../scripts/hipims/link.py),
[`scripts/hipims/sim.py`](../scripts/hipims/sim.py) and
[`scripts/gui/`](../scripts/gui). A shorter map is in [PC and USART](map/gui.md).

## 1. Link layer

* USART1 is initialised in [`hipims_debug.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_debug.c).
* Byte reception and transmission are interrupt-driven in
  [`USART1_IRQHandler`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L383)
  (RXNE/TXE, ORE/FE/NE are cleared and counted) through 256-byte RX/TX rings.
  A 10-ms main-loop pause or an SPI burst therefore does not lose bytes.
* [`hipims_uart_tick()`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L434)
  parses a bounded number of bytes per iteration (8), so the encoder and the
  FPGA poll keep priority. The link is strictly one request until its reply.
* A whole frame (including the 202-byte `DATA` reply) reserves space in the TX
  ring atomically. Debug text goes through
  [`hipims_uart_write_raw()`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L136)
  into the same ring, so ASCII output cannot split a binary frame or block the
  CPU. RX/TX drops and line errors are exposed by the accessors in `hipims_uart.h`.
* [`hipims_uart_init()`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L418)
  clears stale flags and enables RXNEIE/TXEIE and the USART1 NVIC interrupt.

## 2. Frame

```
[0xAA sync][type][payload length][payload ...][CRC16 lo][CRC16 hi]
```

* `type` — 1 byte, `payload length` — 1 byte, `0..220` (`MAX_PAYLOAD`); a DATA
  payload needs 201 bytes.
* CRC16-CCITT (poly `0x1021`, init `0xFFFF`, reflected) over `type`, `length`
  and `payload`, little-endian on the wire.
* The firmware parser keeps the CRC state in its own static storage, not in a
  local variable, so arbitrary byte splits and compiler optimisations are safe.
  A truncated frame is dropped after two idle ticks.
* A frame with a bad CRC or an oversized length is discarded and the parser
  resynchronises on the next `0xAA`. On the PC side
  [`FrameParser`](../scripts/hipims/protocol.py#L116) continues parsing the
  rest of the same input, so a valid frame following a corrupted one in one
  read is still returned.

## 3. Commands PC → STM32

| Type | Code | Payload | Reply |
| --- | ---: | --- | --- |
| PING | 0x01 | empty | OK |
| GET | 0x02 | empty | DATA |
| SET | 0x03 | `addr u8`, `value s32 LE` | OK / ERR |
| MODE | 0x04 | `mode u8` (0 Off, 1 On, 2 Test) | STATE |
| RESET | 0x05 | empty | STATE |
| STATUS | 0x06 | empty | STATE |

Payload lengths are checked before any side effect: PING/GET/RESET/STATUS must
be empty, MODE exactly 1 byte, SET exactly 5 bytes; otherwise the firmware
replies `ERR FORMAT` and does not touch SPI, flash or the mode. A `RESET` with
an extra byte therefore cannot restart generation in `On`.

## 4. Replies STM32 → PC

| Type | Code | Payload |
| --- | ---: | --- |
| OK | 0x80 | `type` (echo of the command type) |
| ERR | 0x81 | `type`, `code` (1 FORMAT, 2 RANGE, 3 UNKNOWN) |
| DATA | 0x82 | status header (13 bytes) + registers 2..48, 47 × `s32 LE` |
| STATE | 0x83 | status header (13 bytes) |

Status header (13 bytes): `mode u8`, `ready u8`, `settings_ok u8`,
`fault_a u8`, `fault_b u8`, `tx_failures u16 LE`, `nack_count u16 LE`,
`reboots u16 LE`, `losses u16 LE`. It is decoded by
[`parse_state()`](../scripts/hipims/protocol.py#L173); the register snapshot by
[`parse_data()`](../scripts/hipims/protocol.py#L192).

## 5. Register ranges and command semantics

* `SET` accepts only addresses 2..48 (0/1 are the mode commands, changed only
  through `MODE`). Every value is checked by the shared
  [`hipims_spi_value_valid()`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_spi.h#L70),
  mirrored on the PC as
  [`value_valid()`](../scripts/hipims/protocol.py#L75):

  | Field | Range |
  | --- | --- |
  | Enable (Leg A, Leg B, anode, CH0..CH11) | 0 or 1 |
  | Delays (Leg B, anode, CH0..CH11) | −25 000…8 363 607 |
  | Widths, anode period, anode duration | 0…8 388 607 |
  | HP0 Period raw (full period − 50 000) | 0…8 338 607 |
  | Anode deadtime | 0…100 cycles |

  Address 48 (`REG_LEGA_ENABLE`) defaults to On in `storage_init`, so old flash
  keeps the cathode running after an upgrade; setting it to 0 allows runs
  without the cathode. `DATA` payload = 13 + 47 × 4 = 201 bytes (max 220).
  A value outside its range returns `ERR RANGE` with no flash or SPI write.
* FPGA-image compatibility is checked before any start without changing the
  wire protocol. After writing parameters 2..47 the STM32 performs a separate
  `STATUS` write: on the current FPGA (`NUM_REGS = 49`, 47 parameters)
  `CONFIG_VALID` is still 0 before the mandatory register 48 and becomes 1
  after it, while the previous SPI v3 FPGA (46 parameters) raises
  `CONFIG_VALID` after 2..47 and ACKs register 48 while ignoring it. That old
  image is rejected (`ready = 0`, `MODE On/Test` stays `Off`, no `ENABLE = 1`
  is sent) and the check repeats on every reconfiguration. Old STM32 firmware
  on the current FPGA also fails its `CONFIG_VALID` check after 2..47. Boot
  signature, flash format, register addresses and Test recovery policy are
  unchanged; image names are distinguished in
  [`firmware-build.md`](firmware-build.md).
* `SET` on a delay runs `hipims_sync_precommit_check()` first (stops the
  generator on the OLD stored value if needed), then `storage_set()` and
  `hipims_sync_update()`, exactly like a menu confirm. Other registers follow
  `storage_set()` → `hipims_sync_update()`; Period is offset once by
  `hipims_menu_glue.c`.
* `MODE` calls `hipims_sync_select()`, `RESET` calls `hipims_sync_reset_fault()`.
  There is no automatic start: `On`/`Test` require an explicit command and
  always return the actual mode; a refusal (invalid delays, no link) falls back
  to `Off` in the `STATE` reply.
* `GET` and `STATUS` only read state.

## 6. PC link and simulator

* [`HipimsLink`](../scripts/hipims/link.py#L37) is a strict request/response
  link: before each request it resets its parser and the serial input buffer,
  matches replies by type and, for `OK`/`ERR`, by the echoed command type,
  and ignores stale frames addressed to another command. There is no automatic
  retry for `MODE`/`RESET`; a timeout or serial error marks the link
  desynchronised (`desynced`) so a late reply can never be taken for the next
  answer and a fresh connection is required. Read timeout is short (≤ 50 ms),
  write timeout bounded.
* [`autodetect_port()`](../scripts/hipims/link.py#L184) probes USB COM ports
  (`vid` present) with a short `PING` and accepts only a CRC-valid `OK(PING)`;
  legacy/virtual ports are not opened. `AUTO` in the GUI uses this function.
* [`SimHipims`](../scripts/hipims/sim.py#L46) mirrors the firmware: strict
  command lengths, the same 47-register range policy (Leg A enable defaults to
  On), `MODE` refused (falls
  back to `Off`) when delays are invalid or the link is not ready, and
  `set_log`/`set_count`/`mode_count` counters for tests.
  [`LoopbackLink`](../scripts/hipims/sim.py#L153) presents it through the same
  request API as `HipimsLink` (`port == "SIM"`).

## 7. GUI architecture and behaviour

The user guide and UI layout are in [`gui.md`](gui.md) ([Русский](gui_ru.md));
the protocol-level GUI behaviour is summarised below.

* **Worker thread.** [`LinkWorker`](../scripts/gui/worker.py#L27) owns all
  serial I/O in a `QThread` with a priority queue; the GUI thread only
  enqueues commands and receives signals. One request is in flight at a time;
  `STATUS` and background `GET` are coalesced so they cannot pile up. Priority
  order: urgent/Stop 0/−100, user 10, Apply 20, background GET 85, STATUS 90.
  Connection, `AUTO` detection and the initial `GET` run in the worker. A Stop
  increments the epoch, cancels remaining queued `SET`s of the batch, sends
  `MODE 0` ahead of them and invalidates queued `On`/`Test` starts and
  `RESET`s. A pending start blocks duplicate starts; after a confirmed `Off` a
  new explicit start is allowed.
* **Connection state.** The toolbar button switches between the
  [`connect.svg`](../scripts/gui/icons/connect.svg) and
  [`disconnect.svg`](../scripts/gui/icons/disconnect.svg) plug/unplug icons
  and the text «Подключить»/«Отключить»; a separate indicator shows
  disconnected, connecting, connected (with the port), lost or failed. The
  window is considered connected only after a successful `GET`; link loss
  clears stale `OK` values, shows the state as unknown in
  [`ErrorsDialog`](../scripts/gui/errors_dialog.py#L8)
  ([`set_unknown()`](../scripts/gui/errors_dialog.py#L51)) and blocks Apply/Run
  until the next successful `GET`.
* **Tabs.** The window is split into five tabs: «Общие настройки» (common
  Period for all channels), «HP0 · катод (J10)» (Leg A enable/width and Leg B
  enable/delay/width), «HP1 · подложка (J11)» (Leg A/B — complementary pair
  sharing enable/period/delay/duration/deadtime), «Каналы CH0…CH11» and
  «Сигналы за период». The substrate (HP1) has two bridge halves A and B, but
  the FPGA generates them complementarily from one register set, so HP1 shows
  shared pair fields and the caption «Leg A / Leg B — комплементарная пара,
  общие параметры». Leg A has its own Enable (register 48, default On):
  switching it Off allows runs without the cathode while the substrate and CH
  channels keep working; the LCD menu has Enable and Width under Leg A. The
  Apply button, status line and log stay below the tabs; the active tab is
  stored in `QSettings` (`ui/tab_index`) and restored on start.
* **Snapshot, draft and Apply.** The confirmed device snapshot is separate from
  the form draft; only fields whose draft differs from the snapshot are sent.
  The status row shows whether the draft matches the device; Start and Test are
  blocked while the draft differs (values are compared, not only `dirty`),
  while Apply is running or while the device is not ready, and Stop stays
  available. **Вернуть значения устройства**
  ([`revert_draft()`](../scripts/gui/main_window.py#L740)) restores the draft
  locally without `SET`. Apply first requests a fresh `GET`
  ([`_handle_pre_apply()`](../scripts/gui/main_window.py#L593)), compares it
  with the value at the moment editing started and asks for confirmation on a
  conflict ([`_confirm_conflicts()`](../scripts/gui/main_window.py#L558)). On
  completion ([`_on_apply_finished()`](../scripts/gui/main_window.py#L654))
  a field is cleared from the dirty set only if its current draft still equals
  the sent value, and a follow-up `GET` refreshes the snapshot. A newer edit
  made while the pre-apply `GET`, `SET` batch or post-apply `GET` is in flight
  is preserved for the next Apply. Periodic `GET` runs every 2 s and never
  overwrites fields the operator has changed.
* **Units, steps and names.** Time fields are microseconds with two decimals,
  always snapped to one 50 MHz cycle (0.02 µs) in
  [`CycleSpinBox`](../scripts/gui/widgets.py#L12); anode deadtime is in
  nanoseconds, stepped and snapped by 20 ns with the suffix « нс» in
  [`DeadtimeSpinBox`](../scripts/gui/widgets.py#L34). Period is displayed full
  and subtracts 50 000 on write. Channels are labelled `CH0…CH11` (vertical
  table headers); the field catalogue is in
  [`fields.py`](../scripts/gui/fields.py).
* **Invalid device values.** A register read from the device outside its valid
  range is marked in red with a tooltip, the raw value is kept, and the field
  is not sent until the operator explicitly changes it.
* **TOML.** `[port] device = "COM…"` and `[registers]` with `addr = raw` entries
  for addresses 2..48. The file is fully validated before the form is touched
  ([`_read_toml_file()`](../scripts/gui/main_window.py#L842)); loading fills
  the draft (and the port combo only while disconnected) without applying
  anything ([`load_toml_file()`](../scripts/gui/main_window.py#L882)). Saving
  works offline and stores all 47 draft values
  ([`save_toml_file()`](../scripts/gui/main_window.py#L909)). «Сохранить TOML»
  writes to the current file without a dialog (the dialog opens only when the
  file is still absent or has disappeared)
  ([`save_toml()`](../scripts/gui/main_window.py#L943)); «Сохранить как…»
  selects a new file ([`save_toml_as()`](../scripts/gui/main_window.py#L950))
  and «Выбрать TOML…» opens and loads another file
  ([`load_toml()`](../scripts/gui/main_window.py#L957)). The path of the last
  loaded/saved file is kept in `QSettings` and reloaded on start
  ([`_autoload_last_toml()`](../scripts/gui/main_window.py#L964)).
* **Timing strip.** [`TimingStrip`](../scripts/gui/timing_strip.py#L68) draws
  the visible part of the period left-to-right like a logic analyser, with a
  signed µs ruler on top (zero = Leg A start, negative to the left) and rows
  `HP0 A`, `HP0 B`, `Подложка A`, `Подложка B` and
  `CH0…CH11`; only enabled signals are drawn, and with none enabled the strip
  shows «Нет включённых сигналов». The strip stretches vertically with the
  window: row height and the logic level swing are recomputed from the
  available height
  ([`_row_metrics()`](../scripts/gui/timing_strip.py#L85)). Each shown signal is
  drawn as a continuous logic trace: the low level
  spans the full window width, while high pulses add transitions and high
  levels (as in Kingst), so the zero state is visible on enabled idle channels
  too. The time axis zero is the Leg A (cathode) start at `MARGIN_PRE` =
  25 000 cycles (500 µs) inside the full period; time to the left of zero is
  negative, so a full 10 ms period shows −500…+9500 µs (1 ms → −500…+500 µs).
  The pre-roll is a fixed FPGA margin, not a form field: Leg B, anode and
  channel delays are measured from the Leg A start (for example, Leg B Delay
  200 µs starts at +200 µs, absolute cycle 35 000). The geometry is computed
  without Qt in
  [`build_timeline()`](../scripts/hipims/timing.py#L474): full period =
  raw + 50 000, Leg A starts at 25 000, negative delays and segments beyond
  the period are clipped, disabled channels stay computed but are hidden in the
  strip (Leg A Off hides `HP0 A`),
  dense PWM is shown as
  a band, and an invalid period shows a message instead of a picture. Anode
  legs A/B are computed in [`_anode_legs()`](../scripts/hipims/timing.py#L319):
  complementary PWM burst (`REG_ANODE_PERIOD + 1` cycles), dead time 15 cycles
  (300 ns) + `REG_ANODE_DEADTIME`, A priority, pulses cut by the window end.
  HP0 A/B are calculated as the effective outputs of `pulse_channel` and
  `leg_interlock` in [`_hp0_legs()`](../scripts/hipims/timing.py#L386):
  registered two-cycle pipeline, Leg A priority on overlapping requests and
  the 50-cycle (1 µs) dead time; Leg A Off removes its request while Leg B
  keeps working. This is a calculated model, not a measured waveform, marked
  in the row tooltip and checked cycle by cycle against GHDL in
  [`tb_hp0_interlock.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd).
  The strip follows the form draft live, including a loaded TOML. A thin
  vertical cursor follows the mouse inside the plot and shows the signed time
  relative to the Leg A start in a badge near the top (`-250 мкс`, `0 мкс`,
  `200.02 мкс`); the zero line is drawn at the Leg A start. It clears when the
  mouse leaves the plot
  ([`cycles_at_pixel()`](../scripts/hipims/timing.py#L585)).
  [`TimingPanel`](../scripts/gui/timing_strip.py#L403) adds a 1–64× zoom slider,
  two signed rows «От, мкс» and «До, мкс» (sliders plus exact fields),
  horizontal panning and one row of display buttons below the sliders:
  «По периоду» reset, «По границам сигнала» (zoom to the extent of the enabled
  signals with a 5 % margin via
  [`window_for_signals()`](../scripts/hipims/timing.py#L645) and
  [`signal_bounds()`](../scripts/hipims/timing.py#L615), never narrower than
  1/64 of the period, disabled without activity), «Центр по запуску» that
  centers the window on the Leg A start (keeping the span when zoomed,
  1000 µs at 1×, via
  [`window_for_center()`](../scripts/hipims/timing.py#L602)) and «Вид
  сигналов…» for per-signal colour and line width of all 16 signals (Kingst
  default palette, [`SignalStyleDialog`](../scripts/gui/signal_style_dialog.py#L29),
  saved as `ui/signal_styles`, dialog geometry as `ui/style_dialog_geometry`);
  the visible
  window and ruler ticks are computed in
  [`visible_window()`](../scripts/hipims/timing.py#L125),
  [`window_for_end()`](../scripts/hipims/timing.py#L139),
  [`window_for_start()`](../scripts/hipims/timing.py#L159) and
  [`window_ticks()`](../scripts/hipims/timing.py#L227), and zooming keeps the
  view centre. «От» keeps the current right edge, «До» keeps the left edge and
  clamps «От» so the window stays at least 1/64 of the period; both are clamped
  to the period. The actual zoom is shown fractionally (for example ×8.33).
  Zoom, scroll, trace style and dialog geometry are stored in `QSettings`
  (`ui/timing_zoom`, `ui/timing_scroll`, `ui/signal_styles`,
  `ui/style_dialog_geometry`) and restored on
  start
  ([`_restore_timing_view()`](../scripts/gui/main_window.py#L974),
  [`_save_timing_view()`](../scripts/gui/main_window.py#L1005)).

## 8. Verification without a board

* Firmware host tests: [`test/uart_host.c`](../firmware/STM32F103C8T6/LCD_Menu/test/uart_host.c)
  (CRC across splits and a clobbered stack, strict lengths, range boundaries
  for all 47 registers, TX/RX rings, debug text in the ring) and
  [`test/uart_sync_host.c`](../firmware/STM32F103C8T6/LCD_Menu/test/uart_sync_host.c)
  (malformed RESET with an extra byte does not restart `On`, a valid RESET
  does, a width `SET` reaches the LCD and survives view-and-confirm). Both are
  part of `python scripts/check_firmware.py host` (five C tests); `all` also
  runs two GHDL testbenches, `tb_generator_v099` and `tb_hp0_interlock`.
* PC unit tests (75 tests, PyQt6 tests skipped if Qt is missing) from
  `scripts/`:

  ```sh
  .venv/Scripts/python -m unittest discover -s tests -v
  ```

  Files: [`test_protocol.py`](../scripts/tests/test_protocol.py),
  [`test_link.py`](../scripts/tests/test_link.py),
  [`test_sim.py`](../scripts/tests/test_sim.py),
  [`test_timing.py`](../scripts/tests/test_timing.py) and
  [`test_gui.py`](../scripts/tests/test_gui.py) (Qt offscreen). For a headless
  run use `set "QT_QPA_PLATFORM=offscreen"` quoted; `python -m gui` normalises
  whitespace and drops an unusable Windows platform name
  ([`sanitize_qt_platform()`](../scripts/gui/__main__.py#L11)).

## 9. What to change together

* Frame/command format: `hipims_uart.h`/`hipims_uart.c`,
  `scripts/hipims/protocol.py`, `scripts/hipims/sim.py`,
  `test/uart_host.c`, `test/uart_sync_host.c`, `scripts/tests/test_protocol.py`
  and this page.
* Register ranges: `hipims_spi.h`, `scripts/hipims/protocol.py` and
  `scripts/tests/test_protocol.py`, plus the menu table if the menu should
  follow.
* GUI behaviour: `scripts/gui/` and `scripts/tests/test_gui.py`; update
  [`gui.md`](gui.md)/[`gui_ru.md`](gui_ru.md), [PC and USART](map/gui.md) and
  [`scripts/README.md`](../scripts/README.md).
