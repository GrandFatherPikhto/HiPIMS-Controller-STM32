# STM32 firmware: menu, LCD, settings, SPI

Language: **English** | [Русский](firmware-stm32-menu_ru.md)

This document describes the STM32F103C8T6 (U4) firmware — the operator interface of the HiPIMS
Controller v099: menu on an LCD 1602, encoder, settings storage in flash, SPI master to the FPGA,
Test mode, fault indication and build.

Sources: [`firmware/STM32F103C8T6/LCD_Menu/`](../firmware/STM32F103C8T6/LCD_Menu). Entry point —
[`src/main.c`](../firmware/STM32F103C8T6/LCD_Menu/src/main.c), build configuration —
[`platformio.ini`](../firmware/STM32F103C8T6/LCD_Menu/platformio.ini).

## 1. Role of the STM32

* All operator interface logic (menu, LCD, encoder) runs on the STM32. The FPGA only handles timing
  and keeps its configuration registers, which are lost on reset.
* The STM32 is the SPI1 master towards the FPGA (register map and protocol:
  [`firmware-fpga.md`](firmware-fpga.md)).
* Settings are stored in the STM32 internal flash (last page) and sent to the FPGA again during
  synchronisation. The mode (On/Test) is not stored: the STM32 always starts in Off.
* The STM32 is not part of the fault protection loop: FLT lines run directly between the FPGA and
  the drivers, the STM32 only reads their state from the SPI status byte and shows it on screen.

## 2. Clocking and peripherals

* HSE 8 MHz × PLL 9 → 72 MHz; APB1 = 36 MHz, APB2 = 72 MHz.
* **SPI1** (PA5 SCK, PA6 MISO, PA7 MOSI), software `CS_N` on PA4, mode 0, MSB first, divider 64 →
  SCK ≈ 1.1 MHz.
* **I²C1** (PB6 SCL, PB7 SDA) — LCD 1602 via PCF8574. The display RW line must be connected to P1
  of the expander. After a 250 ms delay the STM32 initialises the LCD and reads the HD44780 address
  counter at two positions; on success USART1 prints `LCD AC 45 0A OK`. On mismatch the startup is
  repeated until the check passes. In the main loop the address 0x50 is checked every 100 ticks
  after both rows are drawn; on mismatch the driver logs `LCD frame AC`, re-initialises the LCD and
  redraws the menu. The address check does not prove that the characters are visible.
* **TIM2** — hardware quadrature decoder for the encoder (PA0/PA1); the encoder button is PA2.
* **USART1** (PA9 TX, PA10 RX) — shared port: the PC binary protocol (see
  [the USART protocol](uart-protocol.md) and [PC and USART](map/gui.md)) and
  debug output through the TX ring, 115200 8N1.
* **PB0** — input connected to the FPGA `SPI_IRQ` output; unused (the FPGA holds it low), the state
  is polled over SPI.

Main loop ([`main.c`](../firmware/STM32F103C8T6/LCD_Menu/src/main.c)):

```text
init (clock, debug, SPI, LCD, fault, encoder, storage, menu)
  -> load stored values into the menu
  -> hipims_sync_init(): select Off, check 0xFD, CFG1 and load 47 parameters 2..48
  -> 10 ms loop:
        encoder -> hipims_menu_position()
        button  -> hipims_menu_enter() / hipims_menu_back()
        redraw the menu (if changed)
        hipims_fault_tick()      - synchronisation and status poll (every 20th tick, ~200 ms)
        hipims_menu_glue_tick()  - update mode and diagnostics on the LCD
```

## 3. Source layout

| File | Purpose |
| --- | --- |
| [`src/hipims_spi.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_spi.c), [`include/hipims_spi.h`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_spi.h) | SPI master, 7-byte frame + CRC-8, retries, error counters, register address map |
| [`src/hipims_lcd1602.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_lcd1602.c) | LCD 1602 driver via PCF8574 (I²C), readiness check and recovery |
| [`src/hipims_encoder.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_encoder.c) | encoder (TIM2, 4 counts per detent) and button (short/long press) |
| [`src/hipims_fault.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_fault.c) | synchronisation with the FPGA (every 20th tick) and fault flags from the status byte |
| [`src/hipims_storage.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_storage.c) | address/value log in the last flash page, compaction |
| [`src/hipims_menu.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu.c), [`include/hipims_menu.h`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_menu.h) | native menu: item table, state machine, navigation and editing, row formatting |
| [`src/hipims_menu_glue.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c) | menu-to-hardware glue: register writes, Enable/Test modes, Errors rows, LCD drawing |
| [`src/hipims_sync.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c) | configuration, polling, recovery and mode control |
| [`src/hipims_debug.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_debug.c) | debug UART (TX, 115200) |

The menu is standalone C code with no generator and no external description. The `s_menu_items[]`
table in `src/hipims_menu.c` holds one row per item: title, kind, register tag, limits, step, factors
or choices and navigation links. The twelve identical channels are built by the `HIPIMS_CH_ITEMS()`
macro through `HIPIMS_REG_CH_*`. Application logic (flash, SPI, synchronisation, faults) stays in
`hipims_menu_glue.c`: the menu calls three hooks declared in `hipims_menu.h` — edit commit, Errors
row text and the reset action.

## 4. Menu

A 16×2 screen: row 0 is the item title, row 1 the value. Rotating the encoder moves through items or
changes the value; a short press enters editing or triggers an action; a long press confirms an edit
or goes one level up.

Interaction states ([`hipims_menu.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu.c)):

```mermaid
stateDiagram-v2
    [*] --> NAVIGATION
    NAVIGATION --> EDIT: short press on a leaf
    EDIT --> NAVIGATION: long press confirms, hipims_menu_on_commit
    NAVIGATION --> NAVIGATION: rotate, enter a branch, or go to the parent
    EDIT --> EDIT: rotate changes the value; short press cycles a choice or step
    note right of NAVIGATION
        rotate moves to the next or previous item and stops at the list edge,
        cyclic lists (top level, Leg A, Leg B, each Channel, HP2 - Anode) wrap;
        short press on a branch enters the child;
        long press goes to the parent, the service root has no screen
    end note
    note left of EDIT
        leaving edit calls hipims_menu_on_commit: the value goes to flash and to the FPGA;
        branches and Errors have no commit handler, the Errors action resets faults
    end note
```

Menu tree:

```text
root
├─ Enable                 Off / On / Test
├─ Options
│   ├─ Period (>=1ms)     full period (includes the 500+500 us margins)
│   ├─ Leg A
│   │   ├─ Enable         leg A (cathode) On / Off
│   │   └─ Width          leg A pulse width
│   ├─ Leg B
│   │   ├─ Enable
│   │   ├─ Delay          signed delay from leg A start
│   │   └─ Width
│   ├─ Channel 0 .. 11
│   │   ├─ Enable
│   │   ├─ Delay          signed delay from leg A start
│   │   └─ Width
│   └─ HP2 - Anode         (anode channel HP1 on J11; the menu name is historical)
│       ├─ Enable
│       ├─ Period          PWM period of the burst
│       ├─ Delay           burst start delay from leg A start
│       ├─ Duration        burst duration
│       └─ Deadtime        addition on top of the 300 ns floor, shown in ns
└─ Errors                  FLT state, SPI error counter, reset action
```

### 4.1. Units and ranges

* Registers and the menu store time values in raw 50 MHz cycles (1 cycle = 20 ns). They are drawn in
  `hipims_menu.c` as microseconds with three digits (exactly nanoseconds), e.g. `100.000us`, plus a
  step label `1u`, `10u`, `100u` or `1m`.
* The edit step is selected from a list of factors (raw cycles): 50 (1 µs), 500 (10 µs), 5000
  (100 µs), 50 000 (1 ms). Leg A width has no 1 ms step.
* **Leg A enable** is a 0/1 switch under Leg A; Off stops the cathode pulse (HP0 A) while the
  substrate and CH channels keep working. `storage_init` defaults it to 1, so old flash keeps
  the cathode running after an upgrade.
* **Period** is displayed as the full period, but in the FPGA and in flash it is stored without the
  margins: write `value − 50 000`, load `value + 50 000` (`HIPIMS_PERIOD_OFFSET_CYCLES`). Menu
  minimum — 50 000 cycles (1 ms), maximum — 8 388 607 cycles; the register gets 0..8 338 607.
* **Delays** — from −25 000 cycles (−500 µs) to 8 363 607 cycles, signed. The FPGA does not
  shift a delay: `resolve_start_time` adds 25 000 and takes the low 23 bits, so the upper bound is
  chosen so the sum does not wrap (8 388 607 − 25 000). A delay beyond the current period but
  within this limit is allowed: the window start falls past the end of the period, so no pulse
  appears in that period. Old flash values outside the range (for example 8 380 000 or 8 413 607)
  are kept as stored on load and shown as is. Any non-zero rotation in the menu immediately clamps
  the result on both sides: 8 380 000 with a −50 step gives 8 363 607, −26 000 with +50 gives
  −25 000, and a value one step away from a bound moves by that step if it stays in range.
  Opening the item, a zero step and leaving with a long press without rotation do not change flash.
  On every draw and background tick every register-backed menu item is reconciled with
  `storage_get()`: if a stored value changed or was corrupted after load (including a USART SET),
  the item shows the current stored value, including direct navigation and an already-open screen.
  A draft already changed by the operator is never overwritten by background polls; an untouched
  draft follows `storage_get()`, including when the error appears during editing. If the cache is
  corrupted right before the first rotation (before the next `draw()` or `tick()`), editing starts
  from the current normalised `storage_get()` value. Confirming without change never writes a stale
  value to flash; the old invalid Enable (not 0/1) displays Off and is normalised to 0 on confirm.
  Values too large for the 15 columns of
  "value + step" (for example INT32_MIN, INT32_MAX, 1 073 741 824) are shown as `!OVER` (negative —
  `-!OVER`) with the marker in column 16; the Errors screen shows `D!` in that case.
* **Widths** — from 0 to 8 388 607 cycles.
* **Anode Deadtime** — a separate `HIPIMS_MENU_DEADTIME` kind, 0..100 cycles (0..2000 ns), drawn in
  nanoseconds; in the FPGA this is an addition to the hard 300 ns floor, the sum saturates at
  100 µs.
* Defaults: all zeros except the period — 500 000 cycles in the menu (10 ms full period, 450 000 is
  written to the register/flash); Leg A enable defaults to 1.

### 4.2. Enable and Test mode

Rotate to choose Off, On or Test and confirm with a long press. On power-up the STM32 always selects
Off, even if a previous version stored On. Neither On nor Test is stored in non-volatile memory —
pulse parameters are, the mode is not. Test exists only in STM32 RAM. In Test all RST_N are low and
CTL outputs can toggle, so J10/J11 must be unplugged. An STM32 reset or a full power cycle always
gives Off.

### 4.3. Errors item

* Value row: `A:OK B:OK` (or `FLT`) — live anode channel fault levels from status bits 1 and 2;
  `S!` is appended when failed writes or an unconfirmed link are present, `D!` when a stored delay
  is unrepresentable. With both flags they are written together as `S!D!` so `A:FLT B:FLT S!D!`
  is exactly 16 characters.
* Title `Errors Rn` shows the number of detected FPGA reboots since the first synchronisation after
  STM32 start. Several resets between polls appear as one. The watchdog does not increment R. A `!`
  in the title means there is no confirmed synchronisation; FLT readings may be stale then.
* Fault reset in On first checks the mode and then sends 0 and 1 to REG_ENABLE, verifying the state
  after each transition. With lost configuration a start is not allowed. Confirmation clears SPI
  errors when the link is healthy; R is preserved. Before the new 0→1 front the reset re-checks the
  current delays: an invalid delay (including a corrupted cache) moves the state machine to Off
  without a repeated ENABLE=1, and after a fix the start stays manual.
* The reset action runs only in edit mode, so a reset takes two presses (enter the item with a short
  press, then press again; hook `hipims_menu_on_action`). This is the retained behaviour of the old
  menu.
* Status bits 3 and 4 (`hp0_fault_a_live`, `hp0_fault_b_live`) are not shown on screen yet; they
  are already available through `hipims_spi_last_status()`.

### 4.4. Diagnostics: R, link loss and SPI errors

These are three independent indicators and should not be confused:

| Indicator | Where | Meaning |
| --- | --- | --- |
| `R<n>` in the Errors title | `hipims_sync_reboots()` | number of detected FPGA reboots (0xFD signature: `0xA5` after an FPGA reset, `0x5B` after a watchdog expiry), counted from the first synchronisation after STM32 start; several resets between polls appear as one. The watchdog does not increment R |
| Link loss `!` | Errors title | no confirmed synchronisation: the state check failed (no ACK, unexpected bits 5..7 or a wrong signature). The loss counter `hipims_sync_losses()` grows when the link leaves the ready state; it is not displayed and is used for redraws. FLT readings may be stale while `!` is shown |
| SPI errors `S!` | Errors value row | failed writes (`hipims_spi_tx_failures()` ≠ 0) or an unconfirmed link. The number of rejected attempts `hipims_spi_nack_count()` is kept separately. A single NACK may be hidden by a retry and not cause a link loss |
| Unrepresentable delay `D!` | Errors value row | at least one of the 14 delays (Leg B, CH0…CH11, anode) is outside −25 000…8 363 607. On/Test are refused, a running mode is stopped to Off, a temporary 0 is sent to the FPGA, and the stored value stays in flash until fixed in the menu. On `D!` the menu aligns the displayed delays with `storage_get()`; confirming without rotation never overwrites the stored value |

## 5. SPI master

Implementation — [`hipims_spi.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_spi.c). The frame,
CRC and status byte match [`firmware-fpga.md`](firmware-fpga.md), section 5.

* One `hipims_spi_write_reg(addr, value)` call is `CS_N = 0`, 7 bytes (address, big-endian value,
  CRC-8, dummy byte to read the status), `CS_N = 1`.
* On NACK the whole frame is retried, up to 10 attempts (`HIPIMS_SPI_MAX_RETRIES`), each with its
  own `CS_N = 0 ... CS_N = 1`. Between attempts there is a `CS_N = 1` gap (busy loop of ~200
  iterations), well above the FPGA glitch filter (80 ns).
* Counters `hipims_spi_nack_count()` (rejected attempts) and `hipims_spi_tx_failures()` (writes that
  never got an ACK) are available to the menu and cleared by the Errors action.
* ACK confirms only the frame CRC. Command acceptance and the actual mode transition are verified by
  a separate status poll (bits 5..7). `RUN_ACTIVE` is the mode logic's permission, but with an
  active FLT fault the outputs may have no pulses.
* The `0xFF, 0` poll updates the watchdog. A `0xFD` request returns the separate boot signature.
* Debug output: by default only NACKs are printed to UART (`SPI tx#…` lines); build with
  `-DHIPIMS_DEBUG_SPI_FULL=1` to log every exchange. The reason is that a full register upload at
  115200 would visibly stall the main loop.

## 6. Settings storage

Implementation — [`hipims_storage.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_storage.c).

* The last 1 KB page of the STM32F103C8 flash is used (page 63, `0x0800FC00`). The firmware is about
  16 KB, so the page is not touched by the linker; there is a lot of headroom before 63 KB, but if
  the firmware approaches that limit a dedicated linker region will be required.
* Format: a log of 6-byte records (value low word, value high word, register address). The address
  is written last, so a write interrupted by a power failure reads back as "empty" and is ignored.
* `storage_set(addr, value)` does nothing if the value did not change (no flash wear) and is called
  only when an edit is finished (long press, `hipims_menu_on_commit`), not on every encoder click.
* Invalid values from old flash are not rewritten on load: binary enables are shown as Off and
  written as 0 only when the item is confirmed, out-of-range delays are shown as stored until they
  are fixed (see 4.1 and 7). A mismatch between the menu cache and `storage_get()` for delays is
  refreshed on screen and never writes a stale value when confirmed without rotation.
* When the log is full (170 records), the page is erased and the current values of all 48 registers
  are written again (compaction).
* The default period on a clean flash is 450 000 (500 000 cycles in the menu, 10 ms).

## 7. Menu and FPGA synchronisation

[`hipims_menu_glue.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c):

* `hipims_menu_on_commit(item, value, changed)` (called by the menu when an edit of a
  register-backed item finishes): takes the address from the item tag, subtracts the period offset
  if required, stores the value in flash (`storage_set`) and queues the register for the FPGA
  (`hipims_sync_update`). `changed` is true when the operator changed the value by rotation or a
  choice click. With `changed == false` the stale value is not written: the cache is realigned to
  `storage_get()` (Period offset and Enable normalisation applied), `hipims_sync_update` is called,
  and flash keeps the stored value. With `changed == true` the clamped draft is written once; the
  Period offset is subtracted once; before replacing a delay `hipims_sync_precommit_check()` validates
  and stops the OLD stored settings first, so a corrupted value is not erased before the check. Enable
  is not stored: it calls `hipims_sync_select` and the actual `hipims_sync_mode()` is mirrored back
  onto the screen, including a refusal (then Off). Old invalid Enable values (not 0/1) display Off
  and are normalised to 0 on confirm.
* `hipims_menu_on_read_value(item, value)` is called when editing starts and before the first
  value-changing rotation while `changed` is still false. For every register-backed item (except the
  live Enable mode) it returns the normalised `storage_get()`, so a corrupted cache never becomes the
  starting point of an edit.
* `hipims_menu_on_action_text(title, value)` builds the Errors rows (`Errors R…`, `A:… B:…`, `S!`,
  `S!D!` or `D!`); `hipims_menu_on_action(item)` performs the manual fault reset
  (`hipims_sync_reset_fault`, SPI counters cleared only with a healthy link).
* `hipims_menu_glue_load_from_storage()` fills the items from flash (adds 50 000 to Period) and
  always starts with Enable = Off; `hipims_menu_glue_tick()` and `hipims_menu_glue_draw()` mirror
  the mode and diagnostics and align every register-backed item with `storage_get()` without
  overwriting a changed draft (an untouched draft follows storage). Conflict policy: a changed draft
  (`edit_changed == true`) is preserved and wins on confirm; otherwise the item follows storage.
* Delay validation in `hipims_sync.c` (`hipims_sync_settings_ok()`): all 14 delays (Leg B,
  CH0…CH11, anode) are checked against −25 000…8 363 607 via `storage_get`. With an invalid delay
  `hipims_sync_select()` refuses On/Test and keeps a healthy Off session; `configure()` does not
  set REG_TEST and never sends the start command, and writes a temporary 0 instead of the invalid
  delay (flash is unchanged). If a delay becomes invalid while On/Test is running or Test is
  pending, the next `hipims_sync_poll()` or `hipims_sync_update()` cancels the request, writes
  ENABLE = 0 and drops the state machine to Off. The same check runs before the early return of
  `hipims_sync_select()` when the current mode is selected again and at the start of
  `hipims_sync_reset_fault()`: a corrupted cache while On stops generation to Off and does not
  send a repeated ENABLE=1. Fixing the delay in the menu writes the new value to flash and the FPGA
  and clears `D!`, but nothing restarts by itself: On/Test must be selected again.
* USART commands validate the payload length before any side effect (PING/GET/RESET/STATUS — 0
  bytes, MODE — 1, SET — 5; otherwise `ERR FORMAT`). `SET` checks all 47 registers with the shared
  `hipims_spi_value_valid()` (Enable 0/1, delays −25 000…8 363 607, widths/period/duration
  0…8 388 607, HP0 Period raw 0…8 338 607, Deadtime 0…100) and returns `ERR RANGE` without writing on
  failure. The parser keeps CRC in its state, survives arbitrary splits and drops a truncated frame
  after two idle ticks; debug output shares the TX ring.

Start policy is implemented in
[`hipims_sync.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c). The STM32 stops generation,
checks the `0xFD` signature and sends CFG1. It then checks that bits 5..7 are cleared, writes
parameters 2..47 with ACK checks, polls STATUS to verify that CONFIG_VALID is still 0 on the
current FPGA, writes the mandatory register 48 (Leg A enable) and checks CONFIG_VALID = 1. A
previous SPI v3 FPGA with 46 parameters raises CONFIG_VALID after 2..47 and ACKs register 48 while
ignoring it; it is rejected before any start (ready = 0, no ENABLE = 1, the check repeats on every
reconfiguration). Old STM32 firmware on the current FPGA fails the same CONFIG_VALID check after
2..47. After that the STM32 selects the mode and verifies the status. On and Test use different
start commands, and RUN_ACTIVE is then confirmed by a separate poll. In normal operation the status
is read every 20 ticks (~200 ms plus processing time). There are no background start commands in On.

Mode state machine:

```mermaid
stateDiagram-v2
    [*] --> Off: hipims_sync_init, configure Off
    Off --> On: operator selects On, configure passed
    Off --> Test: operator selects Test, configure passed
    On --> Test: operator selects Test
    Test --> On: operator selects On
    On --> Off: Off selected, manual switch failed, link loss or FPGA reset
    Test --> Off: Off selected, or a manual switch failed
    Test --> Test: link loss or FPGA reset, the Test request is kept and configure is retried
    Off --> Off: link loss or FPGA reset
    note right of Off
        configure: ENABLE 0, 0xFD signature, CFG1, 2..47, CONFIG_VALID 0,
        48, CONFIG_VALID 1, REG_TEST, then verify bits 5..7
    end note
```

| Mode before the FPGA reset | Behaviour after the link is restored |
| --- | --- |
| Off | Load the settings and stay in Off |
| On | Load the settings in Off and wait for a new On selection |
| Test | Load the settings again and enable Test; all RST_N stay low |

A failed manual mode switch falls back to Off. A link loss does not clear a Test request: the poll
keeps it and repeats `configure(Test)` until the link is back (only a failed manual switch or
choosing another mode cancels it), while On drops to Off and needs a new operator command. Without
an SPI response an immediate stop cannot be guaranteed: the STM32 tries to write zero, and when
polls stop the FPGA watchdog expires (50 000 000 CLK50 cycles = 1 s; 20 ms in the testbench). An
STM32 reset or a full power cycle always gives Off while pulse parameters remain in flash. A full
STM32 reset always cancels Test.

* Drawing: the title and value rows are padded with spaces to 16 characters; if the LCD is not
  ready, a recovery is attempted (`lcd1602_recover`).

## 8. Fault handling

[`hipims_fault.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_fault.c):

* Every 20th tick (~200 ms) a frame to address `0xFF` reads the status byte; flags
  `hipims_fault_a()` (bit 1, anode leg A) and `hipims_fault_b()` (bit 2, anode leg B) are updated
  from it.
* On the STM32 side a fault only causes an indication in the Errors menu; switching generation off
  and resetting the drivers is done by the FPGA in hardware.
* A restart is an explicit operator action (Errors → reset, see 4.3), which gives the 0→1 edge on
  `REG_ENABLE`.

## 9. Build and programming

```text
pio run
pio run -t upload
```

* Environment `bluepill_f103c8` (PlatformIO, `framework = stm32cube`, LL drivers:
  `-DUSE_FULL_LL_DRIVER`).
* Upload in this environment uses CMSIS-DAP (`upload_protocol = cmsis-dap`); for ST-Link change the
  protocol/tool or use `ST-LINK_CLI`/`openocd`. Hardware connections (SWD J3, UART bootloader J4
  with jumper J2) and the full build/programming procedure are in
  [`firmware-build.md`](firmware-build.md).
* Serial monitor: 115200; the COM port number depends on the PC.

### Verification without a board

In the LCD_Menu directory there are three host tests with substituted SPI transport, storage and
LCD. From the repository root all are run by `python3 scripts/check_firmware.py host` (requires a
C compiler `cc` or the `CC` variable). For MSVC in a Developer Command Prompt:

```bat
cl /std:c11 /W4 /Iinclude src/hipims_sync.c test/sync_host.c /Fe:sync_test.exe
sync_test.exe
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c test/menu_host.c /Fe:menu_test.exe
menu_test.exe test/menu_host.golden
menu_test.exe --fields test/menu_host.fields
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c src/hipims_sync.c test/menu_sync_host.c /Fe:menu_sync_test.exe
menu_sync_test.exe
```

* `sync_host` covers recovery from Off, On and Test, link loss, a single failure of each address
  2..48, detection of old firmware, watchdog versus reboot, the delay bounds −25 000 / 8 363 607,
  the temporary 0 instead of an invalid delay, and refusal/stop of a start on bad settings without
  an automatic restart.
* `menu_host` drives the menu with synthetic encoder events and compares both LCD rows and the
  storage/sync journal with
  [`test/menu_host.golden`](../firmware/STM32F103C8T6/LCD_Menu/test/menu_host.golden) (221 lines),
  and the item table with
  [`test/menu_host.fields`](../firmware/STM32F103C8T6/LCD_Menu/test/menu_host.fields) (addresses,
  ranges, steps, choices). The baselines were captured from the old menu and extended for the appended
  Leg A Enable item (id 65); assertions in the test
  check list edges, extreme steps −128/127, invalid Enable values from flash (0, 1, 2, −1 and int32
  extremes), loading a stored Enable, a refused mode switch, the delay limit, two-sided clamping on
  rotation, flash unchanged without rotation, the `!OVER` / `-!OVER` rows and the `D!` / `S!D!`
  Errors flags. The combined `check_firmware.py host` run compares both the transcript and the
  table.
* `menu_sync_host` links the real `hipims_menu.c`, `hipims_menu_glue.c` and `hipims_sync.c`: `D!`
  appears and clears, On is refused with one and with two invalid delays, after the last fix the
  state machine stays Off and needs a manual start, and a reset from Errors with a corrupted cache
  stops generation to Off without a new ENABLE=1. It also checks a menu cache mismatch against
  `storage_get()` on direct navigation and on an already-open screen, confirm without rotation not
  writing a stale value, an error appearing during editing (untouched draft refreshed, changed draft
  preserved), cache corruption right before the first rotation without `draw()` or `tick()`, two bad
  delays while `D!` is already set, fixing them one by one and a manual start; the `storage_set` stub
  counts only real data changes. It also checks a changed delay confirmed after cache corruption
  before the next poll, in both event orders for On and Test, RUN_ACTIVE and the 0x20/0xA0/0xE0 bits,
  the start count, the written draft, no invalid value on SPI, no automatic Test return, and a healthy
  delay edit that keeps On running. The all-fields flow covers all 47 register-backed items (Period
  offset, CH7/CH8, invalid Enable, stale/changed commit) and the width/CH8 LCD paths. The old
  46-parameter SPI v3 FPGA is rejected through the same menu/glue/sync stack.
* `uart_host` checks the real parser and command layer: CRC kept across calls (bytewise with a
  clobbered stack), bad/incomplete frames, strict payload lengths before side effects, range
  boundaries for all 47 registers, whole-frame TX reservation, debug text in the same ring and
  RX/TX/line loss counters. `uart_sync_host` links real USART + menu + glue + sync: a malformed
  RESET with an extra byte does not restart On, a valid RESET still does, a USART width SET
  reaches the LCD and survives view-and-confirm, and the old 46-parameter FPGA is rejected before
  any start.
Bench checks are described in [the test plan](hardware-tests.md).

## 10. Known quirks and open questions

* `SPI_IRQ` (PB0) is unused: the FPGA holds the line low and polling is done over SPI.
* Fault reset in Errors requires two presses (enter editing + confirm) — the retained behaviour of
  the old menu; making it a single-press action is a small change in `hipims_menu_enter()`.
* Cathode channel (HP0) fault bits are in the status byte but are not shown in the menu.
* `Anode Deadtime` in the menu is limited to 100 cycles (2 µs), while the FPGA allows a total
  addition of up to 100 µs; the range can be widened in the menu table if needed.
* Delays from older versions above the representable bound (8 363 607 cycles) do not start the
  generator: the state machine refuses On/Test and, when detected while running, stops generation
  and goes to Off; the value can be fixed in the menu (see 4.1 and 7).
* The item set is defined by the table in `src/hipims_menu.c`; there is no external description or
  generator any more, see section 11.

## 11. Native menu

The menu is a table of constant descriptions plus a small state machine in
[`src/hipims_menu.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu.c)
([`include/hipims_menu.h`](../firmware/STM32F103C8T6/LCD_Menu/include/hipims_menu.h)). There is no
generator, template or YAML: changing the interface means editing one file.

* The `s_menu_items[]` table has one row per screen: title, kind (`BRANCH`, `CHOICE`, `TIME`,
  `DEADTIME`, `ACTION`), register tag, limits, step, factor or choice list and `parent`/`child`/
  `prev`/`next` links. The `HIPIMS_MENU_ITEM_*` ids (0…64) and row order are inherited from the old
  menu.
* The twelve identical channels are described once by `HIPIMS_CH_ITEMS(n, prev, next)`: one code
  path for CH0…CH11, addresses come from `HIPIMS_REG_CH_ENABLE/DELAY/WIDTH(n)`, so the CH7 → CH8
  transition automatically skips the anode block 31…35.
* State machine: current screen, mode (navigation/editing), draft values, step index, `dirty`,
  `update` and `edit_changed` flags, and two row buffers. Navigation: the top level cycles
  `Enable → Options → Errors`, the `Options` list (`Period` … `HP2 - Anode`) does not wrap, the
  `Leg B`, each `Channel n` and `HP2 - Anode` submenus cycle. A positive step moves forward, `−128/127`
  are handled without overflow, a zero step changes nothing.
* Editing: a short press enters the item; while editing, rotation changes the value within limits, a
  short press cycles the choice (`Off → On → Test` for Enable) or the step factor, and Deadtime has
  no click action. Changing the TIME step factor alone does not count as a value change;
  `edit_changed` stays set until editing ends, even if the operator rotates back to the starting
  value. A long press finishes editing and calls `hipims_menu_on_commit(item, value, changed)`; on a
  branch or in navigation it goes to the parent. The service `root` has no screen.
* When editing starts and before the first value-changing rotation the menu asks for the current
  value through `hipims_menu_on_read_value(item, value)`; the glue returns the normalised
  `storage_get()` for every register-backed item (except the live Enable mode), so a corrupted cache
  never becomes the starting point of an edit.
* Time formatting: the magnitude is computed with unsigned subtraction (INT32_MIN does not overflow),
  microseconds are `mag / 50` and nanoseconds `(mag % 50) * 20`; valid values and long step labels
  are truncated as before, while values that do not fit in the 15 columns of "value + step" are
  shown as `!OVER` / `-!OVER` with the marker in column 16. Deadtime in nanoseconds, the `>`/`*`
  marker and the Errors rows are produced by the glue (`hipims_menu_on_action_text`).
* When the item set changes, update the table and then the test baselines: `menu_host --print` and
  `menu_host --fields` show the actual transcript and table used to refresh
  `test/menu_host.golden` and `test/menu_host.fields`. The register address must match
  `hipims_spi.h`. A `CHOICE` value outside the list reads as 0 (Off): a corrupted Enable in old
  flash never becomes On and is written as 0 when confirmed without rotation; the top-level
  `Enable` is still driven only through sync.
* The delay upper bound is 8 363 607 cycles (`HIPIMS_TIME_DELAY_MAX` in `hipims_spi.h`, shared with
  `hipims_sync.c`). This is an intentional range change from the previous 8 413 607 cycles; the new
  values are reflected in `test/menu_host.fields`. After every non-zero rotation a TIME/DEADTIME
  value is clamped on both sides through 64-bit intermediate arithmetic; without rotation flash is
  not changed.
