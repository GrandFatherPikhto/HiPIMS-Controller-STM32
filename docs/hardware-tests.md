# Bench tests on real hardware (v099)

Language: **English** | [Русский](hardware-tests_ru.md)

Confirmed bench results for the v099 board and the recovery test plan. GHDL simulation and the host
`sync_host.c` test are listed separately at the end and are not bench results.

## Linux migration check (2026-12-24)

The owner confirmed that the power stage was disconnected. Quartus Standard 25.1std.0
Build 1129 compiled the current RTL for 10CL006YE144C8G. USB-Blaster `09fb:6001` was
accessible as the normal user; `jtagconfig --debug` read ID `020F10DD`, IR and the bypass
chain at 6 MHz TCK. Existing udev rules were sufficient.

The first SOF load failed with JTAG chain access and CONF_DONE errors. After a successful
diagnostic JTAG read, loading the same SOF again reported
`Configuration succeeded -- 1 device(s) configured` and `Successfully performed operation(s)`.
The cause of the initial failure is unknown. Only FPGA SRAM was programmed; U5 was unchanged.
An EPCQ32A/ASx1 JIC was generated, but flash programming and verification were not performed
in this session. Cold boot, On/Test recovery and output waveforms were not checked in this run.

Separately from hardware, all five C host checks and both GHDL 5.0.1 (mcode) testbenches
passed. GHDL ran from Ubuntu packages extracted into a temporary directory.

## Bench setup

* Controller board v099, SPI v3 firmware pair (STM32 + FPGA), flash U5.
* Power modules disconnected and J10/J11 cables unplugged during the tests. The results cover only
  the digital part (STM32, FPGA, flash) and do not confirm the power stage.
* Drivers and loads were not connected during `Test` and test-build checks.

## Confirmed on the bench (2026-12-24, SPI v3 firmware pair)

* STM32 and U5 were programmed (U5 image `Generator-v099-SPIv3-EPCQ32A.jic`, EPCQ32A profile,
  ID `0x16`). Readback confirmed the STM32
  image, the intact last settings page and that all 4 MiB of U5 match the JIC image.
* In `Off`, after two FPGA loads over JTAG, the STM32 re-established the link and stayed in `Off`.
  Status `0x3F` was read (`ACK`, FLT flags of all legs and `CONFIG_VALID`; with unplugged cables
  FLT reads as a fault as expected). Through JTAG, a diagnostic build confirmed period 450 000,
  widths 5000 and 10 000 cycles, and both HP0 pulse counters stayed zero.
* Between the FPGA loads the STM32 core was halted over SWD for 1.4 s. After resuming, the link
  loss counter grew from 1 to 2 while the reboot counter `R` stayed at 1. After loading the normal
  SRAM configuration `R` grew to 2.
* After an STM32 software reset, USART printed `LCD AC 45 0A OK`.
* An unpowered SWD probe left connected to J3 keeps the STM32 in reset: NRST reads 0.8 V instead
  of 3.3 V, which is the V_IL maximum of the STM32F1 NRST pin (datasheet, table 39); the most
  likely clamp is the protection diode of the unpowered probe. The menu does not start and the LCD
  shows a block row with the backlight on. With the probe unplugged or powered NRST is 3.3 V and
  the board starts.
* Programming the STM32 over SWD keeps the settings page; after removing and applying power the
  settings are restored from flash.
* Cold start after the power had been off for 5 minutes: the LCD initialises with no block row,
  the menu starts and the control of the pulse parameters works.
* Logic-analyser capture at the 10 ms period (export `signal/2026-12-24_02-07-50.csv`, kept
  locally — `*.csv` is git-ignored): HP0 leg A 200 µs; the anode HP1 burst starts 20 µs after the
  cathode pulse ends, duration 120 µs, PWM period 2.02 µs (`REG_ANODE_PERIOD` = 100), leg pulses
  0.68–0.70 µs, dead time between the anode legs 0.32 µs. Confirms the intended order "cathode
  first, then anode"; the FPGA does not interlock it — `REG_ANODE_DELAY` is an independent signed
  delay from the leg A start.

## Logic analyzer capture (2026-12-24)

One period at 10 ms, the analyzer on the `CTL` pins of both half-bridges and on the first three
synchronisation outputs. Source recording:
[`signal/2026-12-24_02-08-06.kvdat`](../signal/2026-12-24_02-08-06.kvdat) (KingstVIS LA5016, kept
in git); the CSV export `signal/2026-12-24_02-07-50.csv` is kept locally, `*.csv` is git-ignored.
Time is measured from the leg A start; sample resolution 5 ns (200 MHz).

![Logic analyzer capture, 10 ms period](img/capture-2026-12-24.svg)

| Channel | Signal | Time, µs | Pulse |
| --- | --- | --- | --- |
| ch0 | `HP0_A_CTL` — cathode leg A | 0 .. 200 | 200 µs |
| ch1 | `HP0_B_CTL` — cathode leg B | −200 .. −100 | 100 µs |
| ch2 | `HP1_A_CTL` — anode leg A | 220 .. 340 | PWM burst, 60 pulses |
| ch3 | `HP1_B_CTL` — anode leg B | 221 .. 339 | PWM burst, 59 pulses |
| ch4 | `CH0` | −80 .. −40 | 40 µs |
| ch5 | `CH1` | 200 .. 205 | 5 µs |
| ch6 | `CH2` | −250 .. −240 | 10 µs |

Measured over all 48 periods of the recording:

| Parameter | Measured |
| --- | --- |
| Sampling rate | 200 MHz |
| Periods | 48 |
| Cathode leg A pulse | 200 µs |
| Gap from the cathode end to the first anode edge | 20.330–20.335 µs |
| PWM period | ≈2.02 µs (`REG_ANODE_PERIOD` = 100 — the register holds the top value, the period is value + 1) |
| `HP1_A_CTL` leg pulses | 675–685 ns |
| `HP1_B_CTL` leg pulses | 695–700 ns |
| Last `HP1_A_CTL` pulse in a burst | 475–480 ns |

* **The anode substrate signal starts with a delay after the cathode has finished.** The cathode
  pulse ends at 200 µs (leg A), the anode burst begins at 220 µs — a 20 µs gap, stable across the 48
  periods (20.330–20.335 µs). The FPGA does not interlock this order: `REG_ANODE_DELAY` is a signed
  delay from the leg A start, so the gap is a menu setting (`HP2 - Anode → Delay`) that has to be
  kept positive relative to the cathode width.
* **The last pulse of a burst is cut by the end of the generation window.** In every one of the 48
  periods the last `HP1_A_CTL` pulse is only 475–480 ns instead of 675–685 ns: the window ends while
  the leg is still high, `anode_channel` drops `burst_active` and the pulse ends with the window.
  This matches the RTL and is not a capture artefact.
* **Inside the burst** the PWM period is 2.02 µs, the leg pulses are 675–685 ns (`HP1_A_CTL`) and
  695–700 ns (`HP1_B_CTL`), and the dead time between the legs is 0.32 µs. The pulses are shorter
  than half a period because the leg interlock (300 ns floor) is subtracted from the 50 % square
  wave.
* **CH0–CH11 are the synchronisation outputs for the bench equipment.** It is a set of channels for
  firing the test probes and the Rogowski coil ring that watches the installation during a
  discharge; every channel has its own signed delay and width, so a probe, an oscilloscope or the
  current integrator can be started before, during or after the pulse. In this capture CH2 (delay
  −250 µs, width 10 µs), CH0 (−80 µs, 40 µs) and CH1 (+200 µs, 5 µs) are placed around the cathode
  and anode events.

## Not yet confirmed on the v3 hardware

* Restoring `Test` after reloading the FPGA without resetting the STM32.
* The `On` auto-start lock-out: after an FPGA reset the mode must drop to `Off` until a new operator
  command.

## SPI v3 bench test plan

On a standalone board without power modules and with J10/J11 unplugged, connect an analyser to CS_N,
SCK, MOSI and MISO. Compare against the [frame format](firmware-fpga.md), section 5. Make sure
both sides run v3. For the initial check load the FPGA into SRAM.

1. On a cold start check `Off`, R0, the CFG1 write, all addresses 2..48 and the mode selection.
2. In `Test` reload the `.sof` without resetting the STM32. Check that `R` grows by one, CTL return
   low and no RST_N goes high.
3. In `On` repeat the reload. Check `Off` and that no new start command appears. With cables
   unplugged FLT may additionally block pulses — watch bit 7.
4. Halt the STM32 core over SWD for more than a second in `Test`. Check that CTL, CH and RST_N are
   all low. After resuming check that `Test` returns without growing `R`. Repeat in `On` and make
   sure `Off` remains.
5. Reset the STM32 itself in `Test` and in `On`. Both times `Off` must be set.

## Simulation and host tests (separate from the bench)

These checks need no board and do not replace bench results:

* **GHDL.** Testbenches run by `python scripts/check_firmware.py rtl`:
  [`tb_generator_v099.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_generator_v099.vhd) (VHDL-2008,
  watchdog shortened to 20 ms in the testbench) checks CRC and frame abort on `CS_N`, both legs,
  dead time, CH11, Leg A Off, fault reset and restart, incomplete parameter sets, boot signatures,
  timeout in both modes and abort of an active pulse;
  [`tb_hp0_interlock.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd) checks the
  HP0 A/B outputs cycle by cycle (coincident requests with A priority, partial overlap, B before A,
  Leg A Off, the 51/52-cycle dead-time boundary and a window crossing the period end).
* **Host synchronisation test.** `src/hipims_sync.c` + `test/sync_host.c` with substituted SPI and
  storage (build instructions in
  [`firmware-stm32-menu.md`](firmware-stm32-menu.md), section 9). It checks recovery from
  `Off`, `On` and `Test`, link loss, a single failure of each address 2..48, detection of old
  firmware, the current 47-parameter FPGA versus the previous 46-parameter SPI v3 image
  (CONFIG_VALID = 0 before register 48 and 1 after it; the old image is rejected with
  `ready = 0`, no `ENABLE = 1`), the old STM32 sequence against the current FPGA, and separation
  of the watchdog from an FPGA reboot. `menu_sync_host.c` and `uart_sync_host.c` repeat the old
  FPGA rejection through the menu/glue and USART stacks.
