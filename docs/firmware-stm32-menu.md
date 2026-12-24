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
* **USART1** (PA9 TX, PA10 RX) — debug output, 115200 8N1; the firmware only transmits.
* **PB0** — input connected to the FPGA `SPI_IRQ` output; unused (the FPGA holds it low), the state
  is polled over SPI.

Main loop ([`main.c`](../firmware/STM32F103C8T6/LCD_Menu/src/main.c)):

```text
init (clock, debug, SPI, LCD, fault, encoder, storage, menu)
  -> load stored values into the menu
  -> hipims_sync_init(): select Off, check 0xFD, CFG1 and load 46 parameters 2..47
  -> 10 ms loop:
        encoder -> menu_position()
        button  -> menu_enter() / menu_back()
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
| [`src/hipims_menu_glue.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c) | menu-to-hardware glue: register writes, Enable/Test modes, value drawing |
| [`src/hipims_sync.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c) | configuration, polling, recovery and mode control |
| [`src/hipims_debug.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_debug.c) | debug UART (TX, 115200) |
| [`src/menu/`](../firmware/STM32F103C8T6/LCD_Menu/src/menu) | generated menu layer: tree, configuration, context, drawing, navigation, editing |

`src/menu` is generated (MenuCraft) code: the tree is in
[`menu_data_tree.c`](../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_data_tree.c) and the values and
callbacks are in
[`menu_data_config.c`](../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_data_config.c). Do not edit it
by hand: application logic lives in `hipims_menu_glue.c` and is connected through callbacks
(`event_cb`, `draw_value_cb`, `click_cb`). Every leaf bound to an FPGA register carries a `tag`
equal to the SPI register address.

## 4. Menu

A 16×2 screen: row 0 is the item title, row 1 the value. Rotating the encoder moves through items or
changes the value; a short press enters editing or triggers an action; a long press confirms an edit
or goes one level up.

Interaction states ([`menu.c`](../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu.c),
[`menu_navigate.c`](../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_navigate.c)):

```mermaid
stateDiagram-v2
    [*] --> NAVIGATION
    NAVIGATION --> EDIT: short press on a leaf, MENU_EVENT_START_EDIT
    EDIT --> NAVIGATION: long press confirms, MENU_EVENT_STOP_EDIT
    NAVIGATION --> NAVIGATION: rotate, enter a branch, or go to the parent
    EDIT --> EDIT: rotate changes the value or short press runs click_cb
    note right of NAVIGATION
        rotate moves to the next or previous item and stops at the list edge;
        short press on a branch enters the child;
        long press goes to the parent, the service root has no screen
    end note
    note left of EDIT
        STOP_EDIT saves the value to flash and writes the register to the FPGA;
        click_cb is the action, for example the fault reset in Errors
    end note
```

Menu tree:

```text
root
├─ Enable                 Off / On / Test
├─ Options
│   ├─ Period (>=1ms)     full period (includes the 500+500 us margins)
│   ├─ Leg A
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

* Registers and the menu store time values in raw 50 MHz cycles (1 cycle = 20 ns). They are drawn by
  `hipims_draw_time_value_cb` as microseconds with three digits (exactly nanoseconds), e.g.
  `100.000us`, plus a step label `1u`, `10u`, `100u` or `1m`.
* The edit step is selected from a list of factors (raw cycles): 50 (1 µs), 500 (10 µs), 5000
  (100 µs), 50 000 (1 ms). Leg A width has no 1 ms step.
* **Period** is displayed as the full period, but in the FPGA and in flash it is stored without the
  margins: write `value − 50 000`, load `value + 50 000` (`HIPIMS_PERIOD_OFFSET_CYCLES`). Menu
  minimum — 50 000 cycles (1 ms), maximum — 8 388 607 cycles; the register gets 0..8 338 607.
* **Delays** — from −25 000 cycles (−500 µs) to 8 413 607 cycles (period + 500 µs), signed.
* **Widths** — from 0 to 8 388 607 cycles.
* **Anode Deadtime** — a separate `dword_simple` type, 0..100 cycles (0..2000 ns), drawn in
  nanoseconds; in the FPGA this is an addition to the hard 300 ns floor, the sum saturates at
  100 µs.
* Defaults: all zeros except the period — 500 000 cycles in the menu (10 ms full period, 450 000 is
  written to the register/flash).

### 4.2. Enable and Test mode

Rotate to choose Off, On or Test and confirm with a long press. On power-up the STM32 always selects
Off, even if a previous version stored On. Neither On nor Test is stored in non-volatile memory —
pulse parameters are, the mode is not. Test exists only in STM32 RAM. In Test all RST_N are low and
CTL outputs can toggle, so J10/J11 must be unplugged. An STM32 reset or a full power cycle always
gives Off.

### 4.3. Errors item

* Value row: `A:OK B:OK` (or `FLT`) — live anode channel fault levels from status bits 1 and 2;
  `S!` is appended when failed writes or an unconfirmed link are present.
* Title `Errors Rn` shows the number of detected FPGA reboots since the first synchronisation after
  STM32 start. Several resets between polls appear as one. The watchdog does not increment R. A `!`
  in the title means there is no confirmed synchronisation; FLT readings may be stale then.
* Fault reset in On first checks the mode and then sends 0 and 1 to REG_ENABLE, verifying the state
  after each transition. With lost configuration a start is not allowed. Confirmation clears SPI
  errors when the link is healthy; R is preserved.
* Generated-menu quirk: `click_cb` is called only in edit mode, so a reset takes two presses (enter
  the item with a short press, then press again).
* Status bits 3 and 4 (`hp0_fault_a_live`, `hp0_fault_b_live`) are not shown on screen yet; they
  are already available through `hipims_spi_last_status()`.

### 4.4. Diagnostics: R, link loss and SPI errors

These are three independent indicators and should not be confused:

| Indicator | Where | Meaning |
| --- | --- | --- |
| `R<n>` in the Errors title | `hipims_sync_reboots()` | number of detected FPGA reboots (0xFD signature: `0xA5` after an FPGA reset, `0x5B` after a watchdog expiry), counted from the first synchronisation after STM32 start; several resets between polls appear as one. The watchdog does not increment R |
| Link loss `!` | Errors title | no confirmed synchronisation: the state check failed (no ACK, unexpected bits 5..7 or a wrong signature). The loss counter `hipims_sync_losses()` grows when the link leaves the ready state; it is not displayed and is used for redraws. FLT readings may be stale while `!` is shown |
| SPI errors `S!` | Errors value row | failed writes (`hipims_spi_tx_failures()` ≠ 0) or an unconfirmed link. The number of rejected attempts `hipims_spi_nack_count()` is kept separately. A single NACK may be hidden by a retry and not cause a link loss |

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
  only when an edit is finished (`MENU_EVENT_STOP_EDIT`), not on every encoder click.
* When the log is full (170 records), the page is erased and the current values of all 48 registers
  are written again (compaction).
* The default period on a clean flash is 450 000 (500 000 cycles in the menu, 10 ms).

## 7. Menu and FPGA synchronisation

[`hipims_menu_glue.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c):

* `hipims_on_value_changed` (called on `MENU_EVENT_STOP_EDIT` for leaves with a `tag`): takes the
  register address from `tag`, subtracts the period offset if required, stores the value in flash
  (`storage_set`) and writes it to the FPGA (`hipims_spi_write_reg`).

Start policy is implemented in
[`hipims_sync.c`](../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c). The STM32 stops generation,
checks the `0xFD` signature and sends CFG1. It then checks that bits 5..7 are cleared, writes all
46 parameters with ACK checks, checks CONFIG_VALID, selects the mode and verifies the status. On and
Test use different start commands, and RUN_ACTIVE is then confirmed by a separate poll. In normal
operation the status is read every 20 ticks (~200 ms plus processing time). There are no background
start commands in On.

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
        configure: ENABLE 0, 0xFD signature, CFG1, 46 parameters 2..47,
        REG_TEST, then verify bits 5..7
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
  `-DUSE_FULL_LL_DRIVER`, `-Isrc/menu/include`).
* Upload in this environment uses CMSIS-DAP (`upload_protocol = cmsis-dap`); for ST-Link change the
  protocol/tool or use `ST-LINK_CLI`/`openocd`. Hardware connections (SWD J3, UART bootloader J4
  with jumper J2) and the full build/programming procedure are in
  [`firmware-build.md`](firmware-build.md).
* Serial monitor: 115200; the COM port number depends on the PC.

### Verification without a board

In the LCD_Menu directory build the test with substituted SPI transport and storage. For MSVC in a
Developer Command Prompt run:

```bat
cl /std:c11 /W4 /WX /Iinclude src/hipims_sync.c test/sync_host.c /Fe:sync_test.exe
sync_test.exe
```

The test covers recovery from Off, On and Test, link loss, a single failure of each address 2..47,
detection of old firmware and separation of the watchdog from a reboot. Bench checks are described
in [the test plan](hardware-tests.md).

## 10. Known quirks and open questions

* `SPI_IRQ` (PB0) is unused: the FPGA holds the line low and polling is done over SPI.
* Fault reset in Errors requires two presses (enter editing + confirm) — a generated-menu quirk;
  making it a single-press action needs a change in the menu generator.
* Cathode channel (HP0) fault bits are in the status byte but are not shown in the menu.
* `Anode Deadtime` in the menu is limited to 100 cycles (2 µs), while the FPGA allows a total
  addition of up to 100 µs; the range can be widened in the menu description if needed.
* The `firmware/STM32F103C8T6/LCD_Menu` directory does not contain the menu source description —
  changing the item set means editing the menu description in MenuCraft and regenerating `src/menu`,
  see section 11.

## 11. Menu generation (MenuCraft)

`src/menu/` is a generated layer: the tree and item descriptions are produced by MenuCraft from the
menu description (YAML) and are never edited by hand. Changing the item set means editing the
description and regenerating `src/menu`.

Requirements already implemented in the current menu:

* Top-level `Enable` with cyclic values `Off → On → Test`, without a separate `Start` item;
  `id: enable`, `tag: 0`, `event_cb: hipims_on_value_changed`. The commands to `REG_ENABLE` and
  `REG_TEST` are formed by the handler (`hipims_sync.c`), not by the menu.
* Layout: `Options` (`Period (>=1ms)`, `Leg A`, `Leg B`, `Channel 0..11`, `HP2 - Anode`) and
  `Errors`. Register addresses: CH0–CH7 — 7..30, anode — 31..35, CH8–CH11 — 36..47; period — minimum
  50 000 cycles and default 500 000.
* Navigation: a positive encoder step (`delta > 0`) moves through `next`, a negative one through
  `prev`; the step is handled by a type that holds 128 (no overflow at `-128`). At list edges the
  tree rules apply (stop or wrap). A long press confirms an edit and returns to the parent (also
  from a branch item); the service `root` stays outside the visible menu.

The verified return logic and traversal direction live in the navigation template of the MenuCraft
project; the generated result is in `src/menu/`.
