# FPGA diagnostics on the bench

Language: **English** | [Русский](fpga-diagnostics.md)

Test and monitor projects for the FPGA live in `firmware/fpga/test/`. All of them are intended only
for a standalone controller board: **power down the power stage and unplug J10 and J11** before
loading. Test builds ignore FLT and implement no protections; the U5 configuration image is not used
(loading goes into SRAM over JTAG via J7). Do not program flash U5.

The commands below are run from the repository root; `quartus_sh`, `quartus_pgm` and `quartus_stp`
come from the installed Quartus (in the examples `$quartusBin` is the `bin64` directory, see
[`firmware-build_en.md`](firmware-build_en.md)).

## 1. `test.qpf` — square wave on pins 42 and 46 (HP0)

Build and load:

```powershell
Push-Location firmware/fpga/test
try {
    & "$quartusBin\quartus_sh.exe" --flow compile test
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'p;output_files/test.sof@1'
} finally {
    Pop-Location
}
```

Both HP0 legs switch synchronously; all four HP.RST and the remaining HP.CTL stay low.

* With Y3 = 50 MHz (IC1.22) expect a 1 kHz square wave, 0–3.3 V, 500 µs per level. The output
  frequency equals the Y3 frequency / 50 000.
* Measure at J10.8 (B) and J10.2 (A) relative to J10.7.
* If there are no pulses, check IC1.42 (B) and IC1.46 (A) before the 74HC14 buffers. If they are
  silent too, check the IC1.22 clock and the configuration result.

## 2. `diag.qpf` — check independent of Y3 on pin 46

```powershell
Push-Location firmware/fpga/test
try {
    & "$quartusBin\quartus_sh.exe" --flow compile diag
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'p;output_files/diag.sof@1'
} finally {
    Pop-Location
}
```

After loading `output_files/diag.sof`, IC1.46 and J10.2 show a steady high even with Y3 stopped.
IC1.42 and J10.8 still give 1 kHz when clocked at 50 MHz. The clock can be checked on R27 from both
sides (Y3.3 and IC1.22).

## 3. `probe.qpf` — two-bank diagnostics over JTAG

Only on a controller disconnected from the power boards.

```powershell
Push-Location firmware/fpga/test
try {
    & "$quartusBin\quartus_sh.exe" --flow compile probe
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'p;output_files/probe.sof@1'
    & "$quartusBin\quartus_stp.exe" -t probe.tcl
} finally {
    Pop-Location
}
```

All CTL are low by default. With one board and one programmer, `probe.tcl` walks through `0000`,
`0101`, `1010` and leaves a square wave on all four outputs. The `drive` order from left to right is
IC1.70, 67, 46, 42 (internal signals before the output buffers). `ticks` counts half-periods (2000
per second at 50 MHz). All HP.RST are held low.

## 4. Monitoring `HiPIMS-Generator`

With the drivers disconnected, prepare a copy of the project with the monitor and build it:

```powershell
Push-Location firmware/fpga/test
try {
    python prepare_monitor.py
    Push-Location generator_monitor
    try {
        & "$quartusBin\quartus_sh.exe" --flow compile monitor
        & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
            -o 'p;output_files/monitor.sof@1'
    } finally {
        Pop-Location
    }
    & "$quartusBin\quartus_stp.exe" -t read_monitor.tcl
} finally {
    Pop-Location
}
```

The project uses the RTL of the neighbouring `firmware/fpga/HiPIMS-Generator` and adds signal
observation to a copy of `Generator.vhd`. Repeat the preparation after changes in the source project.

`read_monitor.tcl` reads the counters: `CS` counts SPI chip-select falls, `A` and `B` count edges of
the internal HP0_A_CTL and HP0_B_CTL modulo 65536. `request` shows whether REG_TEST equals
TEST_COMMAND, `test` is the selected mode, `running` is the run permission. Period is
(period + 50000) / 50 µs, widths are widthA / 50 and widthB / 50 µs at 50 MHz. To resend the
command, confirm Off and then Test with a long press of the encoder.
