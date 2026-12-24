# FPGA firmware (HiPIMS-Generator)

Language: **English** | [Русский](firmware-fpga_ru.md)

This document describes the digital core of the pulse generator on the Cyclone 10 LP 10CL006YE144
FPGA (IC1): clocking and time base, RTL modules, the SPI register map and protocol, hardware
interlocks and the build/verification procedure.

Sources: [`firmware/fpga/HiPIMS-Generator/`](../firmware/fpga/HiPIMS-Generator). Quartus project —
[`Generator.qpf`](../firmware/fpga/HiPIMS-Generator/Generator.qpf), pin assignments —
[`Generator.qsf`](../firmware/fpga/HiPIMS-Generator/Generator.qsf), constraints —
[`Generator.sdc`](../firmware/fpga/HiPIMS-Generator/Generator.sdc). Top level —
[`rtl/Generator.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/Generator.vhd).

## 1. Purpose and overview

The FPGA generates:

* the cathode pulse (HP0 half-bridge legs A/B, connector J10);
* the anode PWM burst (HP1 half-bridge, connector J11);
* 12 synchronisation channels CH0–CH11 (connectors J8/J9) — triggers for the test probes and the
  Rogowski coil ring that watches the installation;
* driver reset outputs RST and fault inputs FLT for both HP channels.

Configuration comes from the STM32 over SPI1: 32-bit registers whose values are raw 50 MHz clock
cycles (1 cycle = 20 ns). The FPGA does not convert anything to microseconds; that is done on the
STM32 side.

```mermaid
flowchart LR
    subgraph TOP[Generator top level]
        direction TB
        RG[reset_gen 255 CLK50 cycles] --> SLV[spi_slave_regs]
        SLV --> REGS[regs 0..48]
        REGS --> PG[pulse_generator]
        PG --> LEG[legs A and B - pulse_channel x2 + leg_interlock]
        PG --> CH[CH0..CH11 - pulse_channel x12]
        PG --> AN[anode_channel - pulse_channel + driver_fault_guard]
    end
    CLK[CLK50 from Y3 50 MHz] --> TOP
    MST[STM32 SPI1] -->|SCK MOSI CS_N| TOP
    TOP -->|MISO status byte| MST
    FLT[HP0 and HP1 FLT_N in] --> TOP
    TOP --> OUT[HP0 and HP1 CTL and RST_N, CH_OUT 11..0]
```

`SPI_IRQ` is tied low on v099; the STM32 polls the status over SPI.

## 2. Clocking and time base

* Clock: 50 MHz oscillator Y3, `CLK50` is assigned to `PIN_22`.
* All time registers hold **raw 50 MHz cycles**, 1 LSB = 20 ns.
* Time width `TIME_WIDTH = 23` bits (`pulse_gen_pkg.vhd`): maximum 8 388 607 cycles (≈167.77 ms).
* Time base: a shared counter `time_cnt` with an extended window. `MARGIN_PRE_CYCLES = 25 000`
  (500 µs) is reserved before leg A starts and `MARGIN_POST_CYCLES = 25 000` (500 µs) after the
  period ends. The counter runs from 0 to `REG_PERIOD + 50 000 − 1`, so the full period is
  `REG_PERIOD + 50 000` cycles.
* The "conditional zero" (leg A start) is `time_cnt = MARGIN_PRE_CYCLES`.
* Negative delays are not implemented with modulo arithmetic: the absolute start time of a channel
  is computed once by `resolve_start_time(delay)` as `MARGIN_PRE_CYCLES + delay`. The function adds
  25 000 and takes the low 23 bits of the sum, so a delay without wrapping is limited to
  −25 000…8 363 607 cycles (8 388 607 − 25 000); the menu and `hipims_sync.c` hold the same bound.
  A delay beyond the current period but within this limit simply puts the window past the period
  end; moving the start to the last active cycle is not allowed. The FPGA does not validate values
  above the bound (for example 8 380 000 resolves to 16 392); `hipims_sync.c` blocks them.
* Period register limit: `MAX_PERIOD_CYCLES = 2^23 − 1 − 50 000 = 8 338 607` cycles, so that
  "period + both margins" fits into 23 bits. The FPGA does not validate the value — the STM32
  firmware is responsible for the range.

## 3. RTL modules

| File | Purpose |
| --- | --- |
| [`reset_gen.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/reset_gen.vhd) | internal reset after configuration (255 CLK50 cycles ≈ 5.1 µs) |
| [`spi_slave_regs.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/spi_slave_regs.vhd) | SPI slave: register file, CRC-8, status byte, service commands 0xFD–0xFF, received-parameter mask, watchdog, input glitch filters |
| [`spi_regs_pkg.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/spi_regs_pkg.vhd) | register map (`REG_*`, `NUM_REGS`, `probe_reg_base`) |
| [`pulse_gen_pkg.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/pulse_gen_pkg.vhd) | `time_t`/`delay_t` types, `TIME_WIDTH`, channel count, `MARGIN_PRE/POST`, `resolve_start_time` |
| [`pulse_channel.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/pulse_channel.vhd) | channel primitive: start/end comparators on top of the shared counter |
| [`leg_interlock.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/leg_interlock.vhd) | half-bridge leg interlock with a guaranteed dead time |
| [`pulse_generator.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/pulse_generator.vhd) | core: counter, legs A/B, 12 CH channels, anode channel |
| [`driver_fault_guard.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/driver_fault_guard.vhd) | driver fault latch, cool-down and reset pulse |
| [`anode_channel.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/anode_channel.vhd) | anode channel: burst window, PWM, dead time, fault/reset |
| [`Generator.vhd`](../firmware/fpga/HiPIMS-Generator/rtl/Generator.vhd) | top level: board ports, Test mode, `config_valid`/`run_enable`/`drivers_ready`, `WATCHDOG_CYCLES` generic |

### 3.1. Period timing diagram

![Period timing diagram](img/period-timing.svg)

The figure is schematic, not to scale. `REG_ANODE_DELAY` is a signed delay from the leg A start
and the FPGA does not interlock it with the cathode: the order "cathode first, then anode" is set
by the operator. Logic-analyser capture at the 10 ms period (2026-12-24): HP0 leg A 200 µs, the
anode burst starts 20 µs after the cathode pulse ends, duration 120 µs, PWM period 2.02 µs, dead
time between the anode legs 0.32 µs. See [bench results](hardware-tests.md).

## 4. Register map

Addresses are 0-based, `NUM_REGS = 49` (addresses 0..48). Enable registers: `1` means on, anything
else off. All values are raw 50 MHz cycles. `REG_LEGA_ENABLE` (address 48) defaults to 1 in
`storage_init`, so old flash keeps the cathode running; 0 allows runs without the cathode.

| Address | Name | Type | Purpose |
| --- | --- | --- | --- |
| 0 | `REG_ENABLE` | command | 0 stops; 1 starts On; `0x54455354` starts Test |
| 1 | `REG_TEST` | command | Test mode: must equal `TEST_COMMAND = 0x54455354`, otherwise normal mode |
| 2 | `REG_PERIOD` | unsigned | period minus the 500+500 µs margins; full period = value + 50 000 cycles |
| 3 | `REG_LEGA_WIDTH` | unsigned | leg A pulse width |
| 4 | `REG_LEGB_ENABLE` | 0/1 | leg B enable |
| 5 | `REG_LEGB_DELAY` | signed | leg B delay relative to leg A start |
| 6 | `REG_LEGB_WIDTH` | unsigned | leg B pulse width |
| 7 + 3i | `CHi_ENABLE` | 0/1 | channel CHi, i = 0..7 |
| 8 + 3i | `CHi_DELAY` | signed | CHi delay relative to leg A start |
| 9 + 3i | `CHi_WIDTH` | unsigned | CHi pulse width |
| 31 | `REG_ANODE_ENABLE` | 0/1 | anode channel enable |
| 32 | `REG_ANODE_PERIOD` | unsigned | PWM period (top value): real period = value + 1 cycle |
| 33 | `REG_ANODE_DELAY` | signed | burst start delay relative to leg A start |
| 34 | `REG_ANODE_DURATION` | unsigned | burst duration |
| 35 | `REG_ANODE_DEADTIME` | unsigned | addition on top of the hard 300 ns dead-time floor; 0 is valid; sum saturates at 100 µs |
| 36 + 3i | `CH(8+i)_ENABLE` | 0/1 | channels CH8..CH11, i = 0..3 |
| 37 + 3i | `CH(8+i)_DELAY` | signed | delay |
| 38 + 3i | `CH(8+i)_WIDTH` | unsigned | width |
| 48 | `REG_LEGA_ENABLE` | 0/1 | leg A (cathode) enable; 0 = run without cathode |

Notes:

* CH0–CH7 occupy addresses 7..30, the anode channel 31..35, CH8–CH11 36..47, Leg A enable 48. The function
  `probe_reg_base(channel)` in `spi_regs_pkg.vhd` returns the base address of any of the 12
  channels.
* `REG_START` no longer exists: it used to be a separate permit output, and v099 has no dedicated
  START pin. Address 1 now belongs to `REG_TEST`, and Test requires the dedicated command
  `0x54455354` so that old firmware and stored 0/1 values cannot select Test mode by accident.
* `SPI_IRQ` is tied low on v099: the interrupt from the FPGA is not used, the STM32 polls the
  status over SPI.
* Signed delays must stay within −25 000…8 363 607 cycles: outside that range
  `resolve_start_time` wraps the start time. The FPGA does not validate values (ACK/NACK only
  checks transmission integrity, not the meaning of the value); the menu and `hipims_sync.c` hold
  the bound.

## 5. SPI protocol (v3)

STM32 is the master, the FPGA is the slave. SPI mode 0 (CPOL = 0, CPHA = 0), MSB first, full
duplex.

One transaction is **7 bytes** while `CS_N` is low:

| Byte | Direction | Content |
| --- | --- | --- |
| 0 | MOSI | register address 0..48 or a service command 0xFD..0xFF |
| 1..4 | MOSI | 32-bit signed value, big-endian |
| 5 | MOSI | CRC-8 over bytes 0..4: polynomial `0x07`, init `0x00`, no input/output reflection, no final XOR (SMBus PEC variant) |
| 6 | MOSI → MISO | master sends a dummy byte and reads the status byte |

One frame and the periodic poll:

```mermaid
sequenceDiagram
    participant M as STM32 SPI1 master
    participant S as FPGA spi_slave_regs
    loop up to 10 attempts, each under its own CS_N low
        M->>S: CS_N low
        M->>S: byte 0 address 0..48 or command 0xFD..0xFF
        M->>S: bytes 1..4 value, big-endian
        M->>S: byte 5 CRC-8 over bytes 0..4
        M->>S: byte 6 dummy
        S-->>M: status byte on MISO, ACK in bit 0
        M->>S: CS_N high
    end
    Note over M,S: ACK confirms only the CRC, not command acceptance
    loop every 20 main-loop ticks, about 200 ms
        M->>S: 0xFF poll
        S-->>M: status byte, bits 5..7 confirm the mode
        Note over S: the poll restarts the 1 s watchdog
    end
```

Status byte (MISO, updated on the falling edge of SCK so it is stable before the master's rising
edge):

| Bit | Meaning |
| --- | --- |
| 0 | ACK confirms the frame CRC. Command acceptance is checked by the next poll |
| 1 | `fault_a_live` — live fault level of anode leg A |
| 2 | `fault_b_live` — live fault level of anode leg B |
| 3 | `hp0_fault_a_live` — cathode leg A fault |
| 4 | `hp0_fault_b_live` — cathode leg B fault |
| 5 | CONFIG_VALID — all parameters 2..48 have been received after the configuration start |
| 6 | TEST_ACTIVE — bench mode is selected |
| 7 | RUN_ACTIVE — the mode logic allows a run. FLT may still block the pulses |

Bits 1..7 reflect the state **before** the command is executed. The exception is the response to a
correct 0xFD request. ACK (bit 0) only means the CRC matched: it confirms neither command acceptance
nor start of generation. The actual mode is confirmed by a separate poll (bits 5..7): CONFIG_VALID
means all 47 parameters 2..48 are loaded, TEST_ACTIVE means Test is selected, RUN_ACTIVE means the
mode logic has allowed a run. RUN_ACTIVE does not guarantee pulses: an active FLT fault blocks the
channel outputs.

### Service commands

* `0xFD, 0` returns `0xA5` after reset until the first configuration-start command, then `0x5B`.
  Both signatures have bit 0 (ACK) set.
* `0xFE, 0x43464731` (CFG1) stops generation and clears the mode selection and the received-parameter
  mask. Before this command the FPGA ignores parameters. After it, every address 2..48 with a valid
  CRC sets its mask bit. Duplicates do not fill gaps.
* `0xFF, 0` reads the state and restarts the watchdog. After CFG1 there are 50 000 000 CLK50 cycles
  (1 s) until the next such frame. Other parameter writes and frames with a bad CRC do not extend
  the timer. On the timeout boundary the stop wins.
* On timeout the FPGA disables CTL and CH, holds all four RST_N low, clears CONFIG_VALID and
  requires a new configuration. The watchdog uses CLK50 and does not protect against a stopped
  oscillator.
* After CONFIG_VALID the master sets REG_TEST while generation is disabled, checks the mode and
  only then sends the matching REG_ENABLE. An early or inconsistent start is not latched.
  CONFIG_VALID checks completeness, not parameter ranges.

Points important for the STM32 firmware:

* `CS_N` may stay low across several 7-byte units in a row; pulling it high at any time resets the
  byte counter. Therefore a NACKed frame must not be retried under the same `CS_N = 0`: use
  `CS_N high → pause → CS_N low → all 7 bytes again`.
* `SCK`, `MOSI` and `CS_N` pass a double synchroniser (metastability) and a glitch filter: a value
  is accepted only after 4 consecutive CLK50 cycles (80 ns). A short spike will not pass as an edge,
  but the `CS_N high` gap between retries must also be noticeably longer than 80 ns, otherwise the
  gap itself is filtered out.
* A frame with a bad CRC gets NACK. An unknown address with a valid CRC gets ACK without a write.
* CONFIG_VALID is raised only after all 47 parameters 2..48 are received. The previous SPI v3
  image (46 parameters, register 48 ignored with ACK) raises it after 2..47; the STM32 firmware
  distinguishes the two with a separate `STATUS` write before parameter 48 and rejects the old
  image (`ready = 0`, no start). The boot signatures are identical, so the parameter count is the
  compatibility marker.

## 6. Protection and fault signals

### 6.1. Leg interlock (`leg_interlock`)

By construction the module guarantees that `leg_a_out` and `leg_b_out` are never 1 at the same time,
and that a leg turns on only after the other one has been off for at least `DEAD_TIME_CYCLES`
cycles. On a tie leg A has priority.

* Cathode half-bridge (HP0): fixed pause, `DEAD_TIME_CYCLES = 50` cycles = 1 µs.
* Anode half-bridge (HP1): the threshold is set at run time. `MIN_DEAD_TIME_CYCLES = 15` cycles
  (300 ns) is a hard floor that cannot be reduced over SPI; `REG_ANODE_DEADTIME` is added to the
  floor and the sum saturates at `MAX_DEAD_TIME_CYCLES = 5000` cycles (100 µs).
* `pulse_channel` and `leg_interlock` are registered: a request window appears at the output two
  cycles later, and the counter resets while the leg is high. The GUI timing strip calculates the
  effective HP0 outputs from these rules (A priority, two-cycle pipeline, 50-cycle dead time) as a
  model, not a measurement; `tb_hp0_interlock.vhd` checks the exact boundary (a 51-cycle B window
  still misses the counter, 52 cycles produce one output cycle) and the wrapped window.

### 6.2. Driver fault latch (`driver_fault_guard`)

* `FLT_N` lines are active low; fault = `not (fault_a_n and fault_b_n)`, so an unplugged cable
  (input pulled down) also reads as a fault.
* When a fault is detected with `armed = 1`, `blocked` rises and stays until the latch is cleared:
  the channel outputs are inhibited immediately.
* After `COOL_CYCLES = 5000` cycles (100 µs) a driver reset pulse `driver_reset_n = 0` is produced
  for `RESET_CYCLES = 100` cycles (2 µs).
* The latch is cleared only by a **0→1 edge** of `restart` (after the recovery counter has
  expired). In practice this means `REG_ENABLE` must be really cleared and set again (`0 → 1`).
  For HP0 `restart` is `normal_enable` (`run_enable` without Test); for HP1 it is `REG_ENABLE` with
  Test off (`global_enable and not test_mode`). In Test mode the latches of both pairs are not
  cleared; the HP1 fault can be cleared with the anode channel disabled because `restart` does not
  depend on `anode_enable`.
* Live (non-latched) fault levels are continuously reported in the SPI status byte.

### 6.3. Interaction between channels

In `pulse_generator.vhd`:

```text
probe_enable     = global_enable and (test_mode or not (anode_enable and anode_blocked))
effective_enable = probe_enable  and (test_mode or not cathode_blocked)
```

* A fault of the **enabled** anode channel (`anode_enable = 1` and `anode_blocked = 1`) disables the
  cathode and all CH channels.
* A disabled anode channel (or an unplugged HP1 cable, which reads as a fault) does not block the
  cathode and CH channels.
* An HP0 fault (`cathode_blocked`) blocks only HP0 (legs A/B); CH channels keep working unless the
  anode channel is faulted. The anode channel is controlled by its own `enable` and its own latch.
* `leg_a_enable = 0` gates only the Leg A pulse and its interlock request; Leg B, CH and the
  anode channel are unaffected, so a run without the cathode is possible. In the testbench
  Leg A Off is checked in Test mode: HP0 A stays low while CH11 keeps pulsing.
* In Test mode the cross-channel fault interlocks are ignored (the channel is checked with the
  drivers disconnected), but `Enable`, burst settings and the leg interlock still apply.
* There is no hardware interlock between the anode burst and the cathode pulse: `REG_ANODE_DELAY` is
  a signed delay from the leg A start, so the order "cathode first, then anode" is a setting. On the
  bench the anode burst starts 20 µs after the cathode pulse ends — see
  [the capture example](hardware-tests.md#logic-analyzer-capture-2026-12-24).

## 7. Test mode

Intended for checking CTL outputs with the drivers disconnected and FLT low.

* With generation disabled write `0x54455354` to REG_TEST, check TEST_ACTIVE, then write the same
  key to REG_ENABLE. If the requested and selected modes differ, generation is blocked. For a
  normal start select the mode with Enable off.
* In Test all four `RST_N` are held low (drivers in reset); CTL outputs work.
* After an FPGA reset Test mode is off.

## 8. Build and verification

Build from `firmware/fpga/HiPIMS-Generator`:

```text
quartus_sh --flow compile Generator
```

Device: `10CL006YE144C8G`. Result: `output_files/Generator.sof` (generated, not part of the
repository). Building, loading `.sof` over JTAG via J7 and programming flash U5 are described in
[`firmware-build.md`](firmware-build.md).

Project specifics:

* `PIN_101` is used as CH9, so `nCEO` is switched to a regular GPIO after configuration.
* FLT pins keep the board pull-downs, so an unplugged cable reads as a fault.

Verification:

* **Simulation.** Testbenches are run in GHDL in VHDL-2008 mode by
  `python scripts/check_firmware.py rtl`:
  [`tb/tb_generator_v099.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_generator_v099.vhd) checks
  CRC and frame abort on `CS_N`, both legs of each pair, dead time, CH channels (including CH11),
  Leg A Off, fault reset and restart; the watchdog is shortened to 20 ms in the testbench.
  Incomplete parameter sets, boot signatures, timeout in both modes and abort of an active pulse
  are checked as well.
  [`tb/tb_hp0_interlock.vhd`](../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd) checks
  the HP0 A/B outputs cycle by cycle against `pulse_channel` + `leg_interlock`: single leg,
  coincident requests (A priority), partial overlap, B before A, Leg A Off, the 51/52-cycle
  dead-time boundary and a window crossing the period end.
* **Quartus.** Pin placement (fitter) and internal `CLK50` timing (STA) are checked.
* **Bench.** The test and monitor projects (`test.qpf`, `diag.qpf`, `probe.qpf`, monitor) are
  described in [`fpga-diagnostics.md`](fpga-diagnostics.md). Bench results are in
  [`hardware-tests.md`](hardware-tests.md).

## 9. Limitations and open questions

* `SPI_IRQ` is always `0`; event interrupts from the FPGA are not implemented.
* The FPGA does not validate register ranges: period and delay ranges are the STM32 firmware's
  responsibility (and the menu's). Delays outside −25 000…8 363 607 cycles are never started, and
  an Off session uploads a temporary 0 instead of the invalid delay while the stored value stays
  in flash until fixed.
* After reset (255 cycles) the FPGA waits for CFG1: registers, mode and the received-parameter mask
  are cleared. Mode recovery: Off stays Off; Test is restored with all four RST_N low; On drops to
  Off and requires a new operator command. An STM32 reset or a full power cycle always gives Off.
  See the [STM32 algorithm](firmware-stm32-menu.md#7-menu-and-fpga-synchronisation).
* The historical working note from the v099 bring-up is
  [`docs/notes/2026-12-09-v099-fpga.md`](notes/2026-12-09-v099-fpga.md). It is historical:
  some wording (for example about `REG_START`) is outdated, the current state is in this document.
* Bench results on real hardware: [`docs/hardware-tests.md`](hardware-tests.md).
