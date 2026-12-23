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
[`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md).

## What the board does

* **Cathode channel HP0 (J10)** — the main process pulse. Two half-bridge legs A/B (leg A is the
  working one); each leg has its own width, leg B also has a signed delay relative to leg A. Hardware
  interlock makes it impossible to have both legs on at the same time, with at least 1 µs of dead
  time; leg A has priority. Period is adjustable from 1 ms up, pulse widths from tens of ns
  (20 ns resolution, raw 50 MHz cycles).
* **Anode channel HP1 (J11)** — PWM burst for the anode (SiC) half-bridge. Inside a programmable
  window (start delay, duration) the FPGA produces a 50 % square wave with a programmable PWM period.
  Dead time has a fixed 300 ns floor that cannot be reduced from the firmware, plus a programmable
  extra that saturates at 100 µs. Separate fault/reset lines for both legs.
* **Twelve synchronisation channels CH0–CH11 (J8/J9)** — for oscilloscope, probes and diagnostics.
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

## Board

* 4 layers, 1.6 mm, about 115 × 94 mm.
* One `GND_ALL` zone on all four layers, no split grounds.
* Four M3 mounting holes (Ø 3.2 mm), 100.43 × 76.32 mm grid.

## Power

Input is **+5 V on J1** (JST VH, 1 = +5 V, 2 = GND). There is no reverse-polarity protection; the
connector is keyed.

```text
J1 +5V_DIRTY ─ C9 100 µF ─ FB4 ─ +5V ─┬─ U2 AMS1117-3.3 ─ +3V3_DIRTY ─ FB1 ─ +3V3 ─┬─ FB10 ─ VCCIO FPGA
                                      │                                           ├─ FB6 ─ VDD MCU
                                      │                                           ├─ FB5 ─ VDDA MCU
                                      │                                           ├─ R26 2.2 Ω ─ flash U5
                                      │                                           └─ R19 2.2 Ω ─ oscillator Y3
                                      ├─ U1 AMS1117-1.2 ─ +1V2_DIRTY ─ FB2 ─ +1V2 ─┬─ FB7 ─ VCCINT
                                      │                                           └─ FB8 ─ VCCD_PLL
                                      ├─ U3 LM317 (R3 = R4 = 240 Ω) ─ +2V5_DIRTY ─ FB3 ─ +2V5 ─ FB9 ─ VCCA
                                      ├─ J5 (LCD), J6 (encoder)
                                      └─ LED D6
```

* At the AMS1117 inputs: 10 µF + 100 nF at pin 3 (U1: C2/C6, U2: C1/C5).
* At the AMS1117 outputs: 47 µF tantalum (C3, C4) — it provides the ESR those regulators need for
  stability.
* The LM317 has D3 (output → input) and D4 (ADJ → output), the usual protection against capacitor
  discharge.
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

* They mate through an IDC 2×6 cable with J1 of the **HP-ISO-Channel-v099** board (galvanic
  isolation, followed by 5 V logic on HP-Channel / HP-Power). Logic level on this connector is 3.3 V.
* **CTL and RST** are pulled down (2.2 kΩ at the 74HC14 input). While the FPGA is not configured the
  outputs read "0": switch off, driver in reset.
* **FLT** is pulled down (10 kΩ, R48–R51). "0" means fault; an unplugged cable also reads as a
  fault. This matches the fail-safe-low behaviour of the ISO7720F on HP-ISO-Channel.

### CH channels (J8, J9)

Twelve FPGA outputs through 74HC14 buffers. The buffer inputs are pulled down with 2.2 kΩ, so the
outputs stay "0" while the FPGA is being configured.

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

## Firmware

**Update both devices together for SPI v3.** Keep J10/J11 disconnected during bring-up.
STM32 boots in Off. After an FPGA reset the controller restores parameters and bench Test,
but On requires a new operator command. The FPGA stops after one second without a valid
status poll. See the [recovery test plan](docs/hardware-tests.md).


### STM32 (U4)

The primary path is **SWD, connector J3**:

| J3 | Signal |
| --- | --- |
| 1 | +3V3 |
| 2 | SWDIO (PA13) |
| 3 | SWCLK (PA14) |
| 4 | NRST |
| 5 | GND |

* NRST is brought out to the connector, so connect-under-reset is possible even if the firmware
  disabled SWD.
* If the board is powered from its own supply, do not connect the programmer 3.3 V to J3.1 (on
  ST-Link clones that pin is an output). GND, SWDIO, SWCLK and NRST are enough.

The fallback path is the **system bootloader over UART, connector J4** (1 GND, 2 TX, 3 GND, 4 RX;
lines through 330 Ω):

* BOOT0 is pulled down (R7 10 kΩ); jumper **J2** connects it to VDD. BOOT1 (PB2) has 10 kΩ to GND.
* Jumper J2 removed — boot from flash; installed — boot into the system bootloader.

Build and upload (PlatformIO, project `firmware/STM32F103C8T6/LCD_Menu`):

```text
pio run -t upload
```

Details of the firmware — menu, storage, SPI protocol, fault handling — are in
[`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md).

### FPGA: loading .sof over JTAG (no flash)

Connector **J7**, USB-Blaster pinout: 1 TCK, 2 GND, 3 TDO, 4 VCC (+3V3), 5 TMS, 9 TDI, 10 GND (6–8
not connected). This loads the FPGA itself, the flash is not involved; the configuration is lost
when power is removed.

TCK is pulled down with 4.7 kΩ (R15). Intel recommends 1 kΩ; if JTAG is unreliable on a long cable,
change R15 to 1 kΩ.

### FPGA: configuration from flash

The configuration scheme is **AS ×1, standard POR, 3.3 V**: MSEL[2:0] = 010 (MSEL1 to VCCA, MSEL0 and
MSEL2 to GND), nCE tied to GND, nCONFIG/nSTATUS/CONF_DONE pulled up with 10 kΩ to +3V3_VCCIO. The AS
bus goes directly to U5; flash WP and HOLD are tied high.

**The flash is a Winbond part, not Intel EPCS/EPCQ.** Consequences:

1. **The "Disable EPCS/EPCQ ID check" checkbox is mandatory.** File → Convert Programming Files →
   **Advanced…** → **Disable EPCS/EPCQ ID check**. The checkbox is stored in the programming file
   itself and disables the ID check that the **FPGA performs when booting from flash**. Without it a
   Cyclone may fail to configure from a W25Q even with correct data. Set it when generating **both
   .jic and .rpd**.
   For `quartus_cpf` from the command line the equivalent is `PGMIO_IGNORE_EPCS_ID_CHECK=1` in
   `quartus.ini`.
2. **Match the profile to U5.** The tested board has W25Q32JV (ID 0x16, 4 MiB).
   Use EPCQ32A and ASx1. The schematic lists W25Q128JVS. EPCQ128A is a candidate
   only for that 16 MiB variant and has not been verified here.
3. **Writing .jic over JTAG (J7).** Quartus Programmer still checks the flash ID.

Boot check

1. Generate a new .jic from the matching .sof using the profile above and the option in item 1.
2. Program it over JTAG.
3. Remove and reapply power.
4. Confirm that CONF_DONE goes high.

### FPGA: fallback — flash programmed directly with a clip

If Quartus Programmer refuses the flash, U5 is programmed with an external SPI programmer.

* **SOIC-8 208 mil clip** directly on U5 (5.3 mm body).
* **Keep the FPGA in reset:** hold CL_NCONFIG at "0" for the whole write, then the FPGA does not
  drive the AS bus. There is no dedicated pad yet — only pull-up R22. Add a CL_NCONFIG pad next to
  GND in the next board revision. (Check the AS bus behaviour with nCONFIG = 0 and nCE = GND against
  the Cyclone 10 LP Handbook, AS configuration section.)
* **Power the flash from the board**, do not connect the programmer VCC: otherwise through R26
  (2.2 Ω) it feeds the whole +3V3 rail together with the FPGA.
* **Programmer logic must be 3.3 V.** A cheap CH341A outputs 5 V on SPI out of the box — it needs a
  3.3 V modification, or use another programmer (FT2232H, Raspberry Pi, Bus Pirate).
* **The file is .rpd, not .jic:** Convert Programming Files, matching U5 profile, Active Serial, with the
  "Disable EPCS/EPCQ ID check" checkbox. Write it starting at address 0 (flashrom, ch341prog). In
  .rpd the bits are already in AS order.
* After the write release CL_NCONFIG or cycle power → CONF_DONE must go high.

### FPGA RTL

Quartus project `firmware/fpga/HiPIMS-Generator/Generator.qpf`, device
`10CL006YE144C8G`, pins in `Generator.qsf`, timing constraints in `Generator.sdc`:

```text
quartus_sh --flow compile Generator
```

The result is `output_files/Generator.sof` for JTAG loading through J7. Architecture, register map,
SPI protocol and hardware safety interlocks are described in
[`docs/firmware-fpga.md`](docs/firmware-fpga.md).

## Documentation

* [`docs/firmware-fpga.md`](docs/firmware-fpga.md) — FPGA firmware: clocking and time base, modules,
  SPI register map and protocol, interlocks and fault handling, build and verification.
* [`docs/firmware-stm32-menu.md`](docs/firmware-stm32-menu.md) — STM32 firmware: menu and LCD,
  encoder, settings storage in flash, SPI master, Test mode, fault indication, build.
* [`firmware/fpga/test/README.md`](firmware/fpga/test/README.md) — bring-up and diagnostics
  projects for the FPGA (pin test, probe, monitor).
* [`docs/notes/2026-12-09-v099-fpga.md`](docs/notes/2026-12-09-v099-fpga.md) — working note from the
  v099 FPGA bring-up (half-bridges, SPI v2, Test mode, period on the LCD). It is historical: some
  wording is already outdated, the current state is in `docs/firmware-fpga.md`.
* [`docs/hardware-tests.md`](docs/hardware-tests.md) — results of bench tests on real hardware:
  cold start, programming of U5, SPI and menu checks, protections and Test mode.
* [`README_ru.md`](README_ru.md) — Russian version of this file.

## References

* [Cyclone 10 LP Handbook — MSEL Pin Settings](https://www.intel.com/content/www/us/en/docs/programmable/683777/current/msel-pin-settings.html)
* [AN 1013: Using Generic QSPI Flash — Disable Flash ID Check](https://www.intel.com/content/www/us/en/docs/programmable/855235/current/disable-flash-id-check.html)
* [Intel KB: When should the "Disable EPCS/EPCQ ID check" option be enabled](https://community.altera.com/kb/knowledge-base/when-should-the-%C2%93disable-epcsepcq-id-check%C2%94-option-be-enabled-in-the-convert-pro/340830)
* [Intel forum — W25Q128JVSIQ: which flash for .jic](https://community.altera.com/discussions/fpga-device/w25q128jvsiq-which-flash-for-jic-file/337276)
* [Intel forum — Cyclone 10 LP boot issue with W25Q128JVSIM](https://community.altera.com/discussions/quartus-prime/cyclone-10-lp-boot-up-issue-for-winbond-flash-w25q128jvsim-tr/313210)
