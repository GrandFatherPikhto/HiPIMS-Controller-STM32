# HiPIMS Controller (STM32 + Cyclone 10 LP) — v099

Control board for a **HiPIMS** pulse generator used in vacuum deposition. HiPIMS (High Power Impulse
Magnetron Sputtering) is a physical vapour deposition technique in which the magnetron is powered by
short, high-power pulses instead of a continuous discharge: the pulse shapes the plasma, the average
power stays low and the coating is denser and better adhered.

This board is the **digital (timing + operator interface) part** of the generator. It does not switch
power itself: it produces the gate-control pulses and synchronisation signals, monitors driver fault
lines, and gives the operator a small front-panel interface. Power stages, isolated channel boards and
gate drivers are separate assemblies connected through the board connectors.

The timing-critical part is implemented in an FPGA (IC1, Cyclone 10 LP 10CL006YE144), the operator
interface and configuration storage live on an STM32F103C8 (U4). Both run their own firmware, see
[`docs/firmware-fpga.md`](docs/firmware-fpga.md) and
[`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md). The PC operator console (PyQt6) is
described in [`docs/gui.md`](docs/gui.md).

## What the board does

* **Cathode channel HP0 (J10)** — the main process pulse. Two half-bridge legs A/B (leg A is the
  working one); each leg has its own width, leg B also has a signed delay relative to leg A. Hardware
  interlock makes it impossible to have both legs on at the same time, with at least 1 µs of dead
  time; leg A has priority. Period is adjustable from 1 ms up, pulse widths from tens of ns
  (20 ns resolution, raw 50 MHz cycles). Leg A (cathode) has its own Enable; switching it Off
  allows a run without the cathode pulse while the substrate and CH channels keep working.
* **Anode channel HP1 (J11)** — PWM burst for the anode (SiC) half-bridge. Inside a programmable
  window (start delay, duration) the FPGA produces a 50 % square wave with a programmable PWM period.
  Dead time has a fixed 300 ns floor that cannot be reduced from the firmware, plus a programmable
  extra that saturates at 100 µs. Separate fault/reset lines for both legs. In the pulse sequence
  the anode substrate signal starts **with a delay after the cathode has finished**: the start delay
  is a menu setting and the FPGA does not interlock the two channels — see
  [the capture example](docs/hardware-tests.md#logic-analyzer-capture-2026-12-24).
* **Twelve synchronisation channels CH0–CH11 (J8/J9)** — a set of outputs for firing the test probes
  and the Rogowski coil ring that watches the installation during a discharge, plus diagnostics.
  Each channel has Enable, a signed delay relative to the cathode leg A start (from −500 µs up to
  period + 500 µs) and a width. Implemented as 12 identical channels from a single parameterised
  primitive.
* **Hardware fault handling** — driver FLT inputs are active-low. A fault on an enabled channel
  blocks its outputs immediately, waits 100 µs, then pulses the driver reset for 2 µs. Restart is
  only possible by cycling Enable (a new 0→1 edge). A fault on the enabled anode channel also
  inhibits the cathode and the CH outputs; a fault on HP0 blocks HP0 only.
* **Operator interface** — 2×16 character LCD (HD44780 over I²C via PCF8574) and a rotary encoder
  with a push button. Settings are edited in a flat menu, saved to the STM32 internal flash and
  pushed to the FPGA over SPI.
* **Safe defaults** — every output is held low until the FPGA is configured and Enable is set:
  inputs of the output buffers and the FLT lines are pulled down on the board, so an unconfigured
  FPGA means "switch off, driver in reset".

## Repository layout

| Path | Content |
| --- | --- |
| `HiPiMS-Controller-STM32-v099.kicad_sch` | root schematic; `mcu`, `fpga`, `power`, `connector` subsheets |
| `HiPiMS-Controller-STM32-v099*.kicad_pcb` | board layouts (working, `_end`, `_final`) |
| `HiPiMS-Controller-STM32-v099.net`, `ERC.rpt` | netlist and ERC report |
| `firmware/fpga/HiPIMS-Generator/` | Quartus project and VHDL RTL of the FPGA |
| `firmware/fpga/test/` | bring-up and diagnostics projects for the FPGA (pin test, monitor) |
| `firmware/STM32F103C8T6/LCD_Menu/` | STM32 firmware (PlatformIO, LL) |
| `docs/` | firmware documentation, see [Documentation](#documentation) |
| `docs/img/` | SVG figures for the documentation, built by the script below |
| `scripts/` | Python tools: PyQt6 GUI and binary USART protocol for the STM32 ([`scripts/README.md`](scripts/README.md)), plus `make_period_timing.py` and `make_capture_figure.py` that build the SVG figures in `docs/img/`, and `capture_summary.py` that summarises a logic analyzer CSV |

## Board

* 4 layers, 1.6 mm, about 115 × 94 mm.
* One `GND_ALL` zone on all four layers, no split grounds.
* Four M3 mounting holes (Ø 3.2 mm), 100.43 × 76.32 mm grid.

## Power

Input is **+5 V on J1** (JST VH, 1 = +5 V, 2 = GND). There is no reverse-polarity protection; the
connector is keyed.

```mermaid
flowchart LR
    J1[J1 +5V_DIRTY] --> C13[C13 100 µF] --> GND[GND]
    J1 --> C16[C16 100 nF] --> GND
    J1 --> FB4[FB4] --> P5V[+5V]
    P5V --> C1[C1, C2 10 µF] --> GND
    P5V --> C5[C5, C6 100 nF] --> GND
    P5V --> U2[U2 AMS1117-3.3] --> D3V3[+3V3_DIRTY] --> C3[C3 47 µF] --> GND
    D3V3 --> FB1[FB1] --> P3V3[+3V3]
    P3V3 --> C9[C9 1 µF] --> GND
    P3V3 --> FB10[FB10] --> VCCIO[VCCIO FPGA]
    P3V3 --> FB6[FB6] --> VDD[VDD MCU]
    P3V3 --> FB5[FB5] --> VDDA[VDDA MCU]
    P3V3 --> R26[R26 2.2 Ω] --> U5[flash U5]
    P3V3 --> R19[R19 2.2 Ω] --> Y3[oscillator Y3]
    P5V --> U1[U1 AMS1117-1.2] --> D1V2[+1V2_DIRTY] --> C4[C4 47 µF] --> GND
    D1V2 --> FB2[FB2] --> P1V2[+1V2]
    P1V2 --> FB7[FB7] --> VCCINT[VCCINT]
    P1V2 --> FB8[FB8] --> VCCD[VCCD_PLL]
    P5V --> U3[U3 LM317] --> D2V5[+2V5_DIRTY] --> C15[C15 100 nF] --> GND
    D2V5 --> FB3[FB3] --> P2V5[+2V5] --> FB9[FB9] --> VCCA[VCCA]
    P5V --> J5[J5 LCD]
    P5V --> J6[J6 encoder]
    P5V --> D6[LED D6]
```

* Input: C13 100 µF tantalum and C16 100 nF from `+5V_DIRTY` to GND, before FB4.
* At the AMS1117 inputs: 10 µF + 100 nF at pin 3 (U1: C2/C6, U2: C1/C5).
* At the AMS1117 outputs: 47 µF tantalum (C3, C4) — it provides the ESR those regulators need for
  stability. C9 1 µF is one of the `+3V3` decoupling capacitors; the ones next to the loads are not
  shown.
* The LM317 has D3 (output → input) and D4 (ADJ → output), the usual protection against capacitor
  discharge; R3 = R4 = 240 Ω set its 2.5 V output, C18 10 µF goes from ADJ to GND and C15 100 nF
  from `+2V5_DIRTY` to GND.
* Power LEDs: D6 blue (+5V), D1 green (+3V3), D5 orange (+2V5), D2 white (+1V2) — see "To verify"
  about D2.

## Connectors

| Connector | Type | Purpose |
| --- | --- | --- |
| J1 | JST VH 2P | +5 V input |
| J2 | 1×2 pin header | STM32 BOOT0 jumper |
| J3 | 1×5 pin header | STM32 SWD |
| J4 | JST XH 4P | UART: 1 GND, 2 TX, 3 GND, 4 RX (through 330 Ω) |
| J5 | JST XH 4P | LCD 1602 (I²C): 1 GND, 2 +5V, 3 SDA (PB7), 4 SCL (PB6) |
| J6 | JST XH 5P | encoder: 1 +5V, 2 A (PA0), 3 B (PA1), 4 button (PA2), 5 GND |
| J7 | IDC 2×5 | FPGA JTAG (USB-Blaster) |
| J8 | IDC 2×6 | CH_OUT 0–5 on even pins, odd pins are GND |
| J9 | IDC 2×6 | CH_OUT 6–11 on even pins, odd pins are GND |
| J10 | IDC 2×6 | HP channel 0 — cathode, legs A/B |
| J11 | IDC 2×6 | HP channel 1 — anode, legs A/B |

### HP channels (J10, J11)

| Pin | Signal |
| --- | --- |
| 2 / 8 | leg A / B CTL (output) |
| 4 / 10 | leg A / B RST (output) |
| 6 / 12 | leg A / B FLT (input) |
| odd | GND |

* They mate through an IDC 2×6 cable with J1 of the
  [HP-ISO-Channel](https://github.com/GrandFatherPikhto/HP-ISO-Channel) board (galvanic isolation,
  followed by 5 V logic on [HP-Channel](https://github.com/GrandFatherPikhto/HP-Channel) /
  HP-Power). Logic level on this connector is 3.3 V.
* **CTL and RST** are pulled down (2.2 kΩ at the 74HC14 input). While the FPGA is not configured the
  outputs read "0": switch off, driver in reset.
* **FLT** is pulled down (10 kΩ, R48–R51). "0" means fault; an unplugged cable also reads as a
  fault. This matches the fail-safe-low behaviour of the ISO7720F on HP-ISO-Channel.

### CH channels (J8, J9)

Twelve FPGA outputs through 74HC14 buffers. The buffer inputs are pulled down with 2.2 kΩ, so the
outputs stay "0" while the FPGA is being configured. These outputs go to the
[ISO-Channel](https://github.com/GrandFatherPikhto/ISO-Channel) isolation board.

## STM32 (U4)

* Crystals: Y2 8 MHz (HSE, 12 pF), Y1 32.768 kHz (LSE, 6.8 pF).
* SPI1 to the FPGA: PA4 CS_N (10 kΩ pull-up), PA5 SCK, PA6 MISO, PA7 MOSI; PB0 — IRQ from the FPGA.
* I²C (LCD): PB6 SCL, PB7 SDA. These pins are 5 V tolerant (FT), so pull-ups of the LCD module to
  +5 V are acceptable.
* Encoder: PA0, PA1, PA2. No pull-ups on the board — use the MCU internal pull-ups or the ones on
  the encoder module. See "To verify".
* Reset button SW1 (through 100 Ω to NRST).

## FPGA (IC1)

* Clock — oscillator Y3 (3225 package), output through 33 Ω. Its ST pin is pulled up to the supply
  (1 kΩ), the oscillator supply goes through 2.2 Ω.
* Configuration from flash U5 — see "Firmware".

## To verify

1. **D2 (white, +1V2) will not light up.** A white LED has about 3 V forward voltage while the rail
   is 1.2 V. Even a red one (≈ 1.8 V) would not make it. If a 1.2 V indicator is wanted, drive the
   LED from +3V3 through a transistor keyed by +1V2; otherwise drop D2 and R2.
2. **Encoder on J6 — accepted as is.** The encoder module with pull-ups is powered from +5 V and its
   signals go to PA0–PA2, which are not 5 V tolerant on the STM32F103. The current through the
   protection diodes is about 0.1–0.2 mA (10 kΩ to 5 V), which works in practice, but strictly per
   the datasheet it is out of the input range. To make it clean, power J6.1 from +3V3 or move the
   signals to FT pins (PB…).
3. **Y3: Value is already "50 MHz" and the footprint is 3225**, but the symbol is taken from the
   `Oscillator:SG-7050CAN` library part (7.0 × 5.0 mm) and the Datasheet field still points to the
   SG-7050CAN. Update the Datasheet (and the library symbol, if convenient) to the real 3225 part
   number so that the BOM and the documentation do not reference the wrong package.
4. **TCK has a 4.7 kΩ pull-down** (R15), Intel recommends 1 kΩ — if JTAG is unreliable.
5. **A CL_NCONFIG pad** for clip-programming the flash — a candidate for the next board revision (see
   "Firmware").
6. **On the first board**, check with a scope: +5V at the AMS1117 inputs and their outputs at
   power-up and when a hot source is connected. A damped overshoot for 1–2 periods is normal; long
   ringing is cured by 0.5–1 Ω in series with one of the 10 µF capacitors.
7. **An unpowered SWD probe holds the STM32 in reset.** A debugger plugged into J3 but not powered
   holds NRST at about 0.8 V — that is the V_IL maximum of the STM32F1 NRST pin (datasheet, table
   39, see References) — so the core stays in reset: the firmware never starts, the menu is
   missing, and the LCD shows a block row with the backlight on (the PCF8574 powers up with
   BL = P3 high, and the HD44780 is never initialised). Measured: NRST 3.3 V without the probe,
   0.8 V with an unpowered probe. Only about 0.25 mA flows through R9, so this is a clamp on the
   reset line, not a supply sag; the most likely clamp is the protection diode of the unpowered
   probe (not verified inside the probe). Keep the probe powered, unplug it, or use a 4-wire SWD
   cable without NRST. A stronger NRST pull-up does not help; an open-drain isolator between
   J3.4 and NRST is a candidate for the next revision.

## Firmware

**Update both firmwares together: the current pair implements SPI v3 with 47 parameters (2..48,
register 48 = Leg A enable).** An older SPI v3 image without register 48 (46 parameters) is rejected
by the current STM32 firmware; rebuild the `.jic` from the current RTL. Keep the power modules
disconnected and J10/J11 unplugged during bench work — neither the firmware nor the test projects
replace the power-stage protection.

* STM32 starts in `Off`. After an FPGA reset the controller restores the pulse parameters and a
  bench `Test` session (all four RST_N stay low), while `On` drops to `Off` until the operator gives
  a new command. An STM32 reset or a full power cycle always leaves the controller in `Off`.
  Pulse settings live in the STM32 flash and survive both.
* The FPGA stops generation if no valid status poll arrives for 1 s (50 000 000 CLK50 cycles;
  20 ms in simulation). The watchdog uses CLK50 and does not protect against a stopped oscillator.
* Build, programming, the U5 flash image and the checks after a power cycle:
  [`docs/firmware-build.md`](docs/firmware-build.md).
* Bench diagnostics: [`docs/fpga-diagnostics.md`](docs/fpga-diagnostics.md).
* Bench results and the recovery test plan: [`docs/hardware-tests.md`](docs/hardware-tests.md).

### STM32 (U4)

SWD connector **J3**: 1 +3V3, 2 SWDIO (PA13), 3 SWCLK (PA14), 4 NRST, 5 GND. BOOT0 jumper is
**J2**; the system bootloader on **J4** (UART) is the fallback. Programming over SWD keeps the
settings page in the STM32 flash (verified on the v3 board); a full chip erase removes it.

### FPGA (IC1)

JTAG connector **J7** (USB-Blaster) is used for two different things: loading `.sof` into the FPGA
SRAM (lost at power-off) and programming the configuration flash U5 for power-on configuration.
The tested board carries **W25Q32JV** (ID 0x16, 4 MiB, **EPCQ32A** profile), while the schematic
lists W25Q128JVS: match the image profile to the fitted part, and set "Disable EPCS/EPCQ ID check"
when generating `.jic`/`.rpd`. TCK has a 4.7 kΩ pull-down (R15); Intel recommends 1 kΩ if JTAG is
unreliable on a long cable.

Architecture, register map, SPI protocol and hardware safety interlocks:
[`docs/firmware-fpga.md`](docs/firmware-fpga.md). Menu, storage and the STM32 side of the
protocol: [`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md).

## Documentation

Each document under `docs/` exists in English (`*.md`) and Russian (`*_ru.md`); every file starts
with a language switcher.

* [`docs/firmware-fpga.md`](docs/firmware-fpga.md) — FPGA firmware: clocking and time base,
  modules, SPI v3 register map and protocol, watchdog, interlocks and fault handling, simulation
  notes.
* [`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md) — STM32 firmware: native table-driven
  menu and LCD, encoder, settings storage in flash, SPI master and synchronisation, mode recovery,
  diagnostics.
* [`docs/firmware-build.md`](docs/firmware-build.md) — building and programming both firmwares,
  `.sof` versus the U5 flash image, checks after a power cycle, troubleshooting.
* [`docs/fpga-diagnostics.md`](docs/fpga-diagnostics.md) — bench test and monitor projects for
  the FPGA (pin test, diag, probe, monitor).
* [`docs/hardware-tests.md`](docs/hardware-tests.md) — results of bench tests on real hardware
  and the recovery test plan. Simulation and host-test results are listed separately from bench
  data.
* [`docs/notes/2026-12-09-v099-fpga.md`](docs/notes/2026-12-09-v099-fpga.md) — historical
  working note from the v099 FPGA bring-up (SPI v2 era): half-bridges, Test mode, period on the
  LCD. Not a current protocol reference.
* [`docs/gui.md`](docs/gui.md) — PyQt6 operator console: installation and launch,
  AUTO/SIM connection, tabs and fields, draft/Apply and conflicts, timing strip,
  TOML workflow and the Errors window.
* [`docs/uart-protocol.md`](docs/uart-protocol.md) — binary USART protocol between the PC
  and the STM32, the Python link, simulator and background worker.
* [`docs/simulation.md`](docs/simulation.md) — the local `simulation/` scratch area: GHDL testbench
  run, the flash-bridge experiment, and what is tracked in git.
* [`README_ru.md`](README_ru.md) — Russian version of this file (links to the Russian `docs/*.md`).

## Related projects

The power and isolation boards are separate repositories:

* [HP-ISO-Channel](https://github.com/GrandFatherPikhto/HP-ISO-Channel) — galvanic isolation for the
  HP half-bridge channels (J10/J11): passes CTL and RST to the gate-driver board and reads FLT
  back. Interfaces the UCC21750QDWRQ1 half-bridge driver board.
* [HP-Channel](https://github.com/GrandFatherPikhto/HP-Channel) — a pair of UCC21750 gate drivers
  driving the cathode switches and the anode substrate: cathode on CM200DU-24NFH (Infineon IGBT
  module), anode substrate on C2M0080120D (Wolfspeed SiC MOSFET).
* [ISO-Channel](https://github.com/GrandFatherPikhto/ISO-Channel) — galvanic isolation for the
  remaining outputs (J8/J9): probe control, oscilloscope triggering, Rogowski coils, etc.

## References

* [Cyclone 10 LP Handbook — MSEL Pin Settings](https://www.intel.com/content/www/us/en/docs/programmable/683777/current/msel-pin-settings.html)
* [AN 1013: Using Generic QSPI Flash — Disable Flash ID Check](https://www.intel.com/content/www/us/en/docs/programmable/855235/current/disable-flash-id-check.html)
* [Intel KB: When should the "Disable EPCS/EPCQ ID check" option be enabled](https://community.altera.com/kb/knowledge-base/when-should-the-%C2%93disable-epcsepcq-id-check%C2%94-option-be-enabled-in-the-convert-pro/340830)
* [Intel forum — W25Q128JVSIQ: which flash for .jic](https://community.altera.com/discussions/fpga-device/w25q128jvsiq-which-flash-for-jic-file/337276)
* [Intel forum — Cyclone 10 LP boot issue with W25Q128JVSIM](https://community.altera.com/discussions/quartus-prime/cyclone-10-lp-boot-up-issue-for-winbond-flash-w25q128jvsim-tr/313210)
* [STMicroelectronics — STM32F103x8/xB datasheet: NRST pin characteristics, table 39](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf)
