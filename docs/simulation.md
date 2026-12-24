# The simulation/ scratch directory

Language: **English** | [Русский](simulation_ru.md)

`firmware/fpga/HiPIMS-Generator/simulation/` is a local scratch area where, over several sessions,
FPGA simulation, flash experiments and logs accumulated. It is **not part of the build**: nothing in
`simulation/` is used by `Generator.qpf` or PlatformIO. The host-side menu checks now live next to
the firmware, in `firmware/STM32F103C8T6/LCD_Menu/test/`. The directory grows to about 1.8 GB, so
only a small whitelist is tracked by git.

## 1. What is in git and what is not

* The parent [`firmware/fpga/HiPIMS-Generator/.gitignore`](../firmware/fpga/HiPIMS-Generator/.gitignore)
  ignores files under `simulation/*` but lets git descend into directories (`!simulation/*/`) so
  that the nested `.gitignore` is read.
* [`simulation/.gitignore`](../firmware/fpga/HiPIMS-Generator/simulation/.gitignore) is a
  whitelist: `*` (ignore everything), `!*/` (descend into directories), then explicit exclusions of
  heavy/generated trees, then `!path/to/file` for the wanted sources.
* **Tracked:** `simulation/.gitignore`; `flash-bridge/README.md`,
  hand-written TCL scripts, the Verilog wrappers `Programmer.v`/`RawProgrammer.v`, projects
  `Programmer.qpf/.qsf/.sdc` and `RawProgrammer.qpf/.qsf`, `quartus.ini` in `flash-bridge/`;
  `watchdog/spi.opt`.
* **Not tracked:** the downloaded GHDL (`ghdl.tar.zst`, `zlib.tar.zst`, `ucrt64/`), `pio-core/`,
  a copy of the old project (`stm32-hp2/`), generated output (`*_bridge/`, `*.qsys`, `*.sopcinfo`,
  `*.pof`, `*.rpd`, `*.jic`, `*.bin`, `*.exe`, `*.obj`, `work-obj08.cf`, `*.vcd`), logs `*.log` and
  captures in `stm32-boot-failure/`, `jic-v099/`, `jic-epcs16/`, `firmware-doc-check/`.
* To track a new file: add `!path/to/file` to `simulation/.gitignore` and make sure its directory is
  not excluded (lines without `!`). Check with
  `git check-ignore -v -n firmware/fpga/HiPIMS-Generator/simulation/flash-bridge/create.tcl`.

## 2. Contents

| Path | What it is |
| --- | --- |
| `ucrt64/`, `ghdl.tar.zst`, `zlib.tar.zst` | unpacked and original GHDL (`ucrt64/bin/ghdl.exe`) for VHDL simulation |
| `work-obj08.cf`, `watchdog/` | traces of the GHDL testbench run: work library, `spi.opt` (signal list), `spi.vcd` (waves) |
| `pio-core/` | PlatformIO core and packages (auto-downloaded) |
| `flash-bridge/` | "access U5 through the FPGA JTAG" experiment: hand-written TCL and Verilog, generated Qsys systems, Quartus projects, logs and dumps |
| `jic-v099/` | results of `.jic`/`.pof` conversion for EPCQ16A and EPCQ32A and logs of U5 program/verify runs |
| `firmware-doc-check/` | check of the documented command: `check-EPCQ32A.jic` + `quartus.ini` |
| `jic-epcs16/` | empty directory (left over from a trial conversion) |
| `stm32-boot-failure/` | OpenOCD/CMSIS-DAP logs and captures (`registers.log`, `samples.log`, `spi-counters.log`, `flash-app.bin`) |
| `stm32-hp2/` | copy of a separate PlatformIO project (HP2 firmware) and its `build.log` |
| `quartus-build.log`, `lcd-menu-build.log` | build logs of the FPGA and STM32 (both copied from other working copies) |

## 3. How to work with it

### 3.1. FPGA simulation in GHDL

The tracked `watchdog/spi.opt` is a wave signal list (sck, mosi, miso, cs_n, hp0_a, hp0_reset_n).
The downloaded GHDL is `ucrt64/bin/ghdl.exe`; a system GHDL works as well (if the downloaded copy
fails to start, for example because of a missing DLL, use a system GHDL installation).

VHDL files must be analysed **in the order from `Generator.qsf`**: packages first
(`pulse_gen_pkg`, `spi_regs_pkg`), then their users. A plain `rtl\*.vhd` glob fails on a clean
library because alphabetical order starts with `anode_channel.vhd`.

From `firmware/fpga/HiPIMS-Generator`:

```powershell
$ghdl = 'simulation\ucrt64\bin\ghdl.exe'
$files = @(
    'rtl\reset_gen.vhd',
    'rtl\pulse_gen_pkg.vhd',
    'rtl\pulse_channel.vhd',
    'rtl\leg_interlock.vhd',
    'rtl\driver_fault_guard.vhd',
    'rtl\anode_channel.vhd',
    'rtl\pulse_generator.vhd',
    'rtl\spi_regs_pkg.vhd',
    'rtl\spi_slave_regs.vhd',
    'rtl\Generator.vhd',
    'tb\tb_generator_v099.vhd'
)
& $ghdl -a --std=08 @files
& $ghdl -e --std=08 tb_generator_v099
& $ghdl -r --std=08 tb_generator_v099 --vcd=simulation\watchdog\spi.vcd `
    --read-wave-opt=simulation\watchdog\spi.opt
```

* The list repeats `set_global_assignment -name VHDL_FILE` from `Generator.qsf`; the testbench is
  analysed last.
* `python scripts/check_firmware.py rtl` analyses all RTL in QSF order and runs both testbenches:
  `tb_generator_v099` and `tb_hp0_interlock` (the latter checks exact HP0 A/B output cycles,
  A priority, the 50-cycle dead time boundary and Leg A Off).
* The testbench requires VHDL-2008; its watchdog is shortened to 20 ms (1 s in hardware).
* `work-obj08.cf` is created in the run directory and is not tracked.
* `spi.vcd` opens in GTKWave; `spi.opt` is a list of signal names from `tb_generator_v099`, not a
  GHDL settings file.
* These runs are not bench tests; they are listed separately in
  [`hardware-tests.md`](hardware-tests.md), "Simulation and host tests".

### 3.2. Host-side menu checks (no board)

The checks no longer live in `simulation/`: after the native menu switch they are in
[`firmware/STM32F103C8T6/LCD_Menu/test/`](../firmware/STM32F103C8T6/LCD_Menu/test) and build from
the firmware sources, with no header copies and no MSVC workarounds. From the repository root all
five are run by `python3 scripts/check_firmware.py host` (requires a C compiler `cc` or `CC`);
manually with `cl` from a Developer Command Prompt:

```bat
cl /std:c11 /W4 /Iinclude src/hipims_sync.c test/sync_host.c /Fe:sync_test.exe
sync_test.exe
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c test/menu_host.c /Fe:menu_test.exe
menu_test.exe test/menu_host.golden
menu_test.exe --fields test/menu_host.fields
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c src/hipims_sync.c test/menu_sync_host.c /Fe:menu_sync_test.exe
menu_sync_test.exe
```

* `test/sync_host.c` — recovery from Off, On and Test, link loss, a failed write of each address
  2..48, old FPGA firmware (46-parameter SPI v3 rejected before register 48, current 47-parameter
  FPGA accepted, old STM32 sequence fails on the current FPGA), watchdog versus reboot, a corrupted
  delay cache before a fault reset and before a repeated mode selection.
* `test/menu_host.c` — the menu with substituted flash, synchronisation, faults, SPI and LCD. The
  transcript (both LCD rows and the storage/sync journal) is compared with `test/menu_host.golden`
  (221 steps), the item table with `test/menu_host.fields` (addresses, ranges, steps, choices). The
  coverage of the old `lcd-menu-nav`, `lcd-enable-test` and `menucraft-review` moved here: list
  edges, extreme steps `−128/127`, loading a stored Enable, a refused switch, the period offset,
  two-sided delay clamping, flash untouched without rotation and the `!OVER` / `-!OVER` rows.
* `test/menu_sync_host.c` — the menu, the glue and the sync state machine together: `D!` appears and
  clears, On is refused with one and with two invalid delays, a manual start is needed after the
  fix, and a reset from Errors with a corrupted cache stops to Off without a new ENABLE=1. The old
  46-parameter SPI v3 FPGA is rejected before any start. It also
  covers a menu cache mismatch against `storage_get` on direct navigation and on an already-open
  screen, confirm without rotation not writing a stale value, an error appearing during editing
  (untouched draft refreshed, changed draft preserved), cache corruption right before the first
  rotation without `draw()`/`tick()`, two bad delays while `D!` is already set and a manual start;
  the `storage_set` stub counts only real data changes. A separate pass covers all 47
  register-backed items (Period, CH7/CH8, old invalid Enable, view-and-confirm) and the width/CH8
  LCD paths.
* `test/uart_host.c` — USART parser and commands: CRC across splits with a clobbered stack, bad and
  incomplete frames, payload lengths before side effects, boundaries of all 47 registers, whole-frame
  TX reservation, debug text in the same ring and loss counters.
* `test/uart_sync_host.c` — real USART + menu + glue + sync together: a RESET with an extra byte does
  not restart On, a valid RESET does, a width SET reaches the LCD and survives view-and-confirm,
  CH8 synchronises, and the old 46-parameter FPGA is rejected before any start.
* No board is needed. A `PASS: ...` line means success; details are in "Verification without a
  board" of [`firmware-stm32-menu.md`](firmware-stm32-menu.md).

### 3.3. flash-bridge experiment (access to U5 through FPGA JTAG)

Idea: temporarily load an `altera_jtag_avalon_master` + `intel_generic_serial_flash_interface_top`
bridge into the FPGA and read/write the configuration flash U5 from TCL scripts over JTAG. The
hand-written part is `create.tcl`/`raw-create.tcl` (Qsys systems), `Programmer.v`/`RawProgrammer.v`
(top level forcing all CTL and RST_N low), the Quartus projects and the scenarios `read-id.tcl`,
`raw-spi.tcl`, `program-rpd.tcl`, `raw-program.tcl`, `write-byte.tcl`, `protection.tcl` etc.

Details, the script map and the two bridge variants are described in
[`flash-bridge/README.md`](../firmware/fpga/HiPIMS-Generator/simulation/flash-bridge/README.md).

Procedure (from `simulation/flash-bridge`, Quartus 24.1):

1. Generate Qsys: `qsys-script --script=create.tcl` (or `raw-create.tcl`), then `qsys-generate`;
   `flash_bridge/`, `raw_bridge/`, `*.qsys` and `*.sopcinfo` appear again.
2. Build `Programmer.qpf` (or `RawProgrammer.qpf`) and load the `.sof` into the FPGA over JTAG
   via J7.
3. Run the scenarios through `quartus_stp`/System Console; they use the JTAG master and talk to U5
   over the AS bus. Both programming scripts back up the affected region to `flash-before.bin`:
   `program-rpd.tcl` always creates a new file (`CREAT EXCL`, so remove or rename an old backup
   first), while `raw-program.tcl` creates the backup automatically together with a
   `flash-before.bin.meta` sidecar (JEDEC ID `ef4016`, Winbond unique ID via command 0x4Bh and
   region size). An existing backup is reused only if that metadata matches the current flash;
   otherwise the script stops, so a dump from another board of the same size is never picked up.
4. Results are in the adjacent `*.log` and `*.bin` files (not tracked).

Note: this is an investigatory path. The **verified U5 programming procedure** (`.jic` for EPCQ32A,
`PGMIO_IGNORE_EPCS_ID_CHECK=1`, `quartus_pgm ... ipv`) is described in
[`firmware-build.md`](firmware-build.md), section 5. Only use flash-bridge on a standalone
board with J10/J11 unplugged and the power modules disconnected.

### 3.4. Copies of related projects

* `stm32-hp2/` — a snapshot of a separate PlatformIO project (HP2 firmware; not built from this
  repository, its old generated menu layer is unused).
* `stm32-boot-failure/`, `jic-v099/`, `firmware-doc-check/` — saved debugging evidence (logs,
  dumps, test `.jic` files). Not needed for a build.

## 4. What can be deleted

The whole directory can be removed or recreated: neither the project build nor the host tests
depend on it. Only the tracked whitelist (scripts and Verilog) is worth keeping, and it is in git.
The downloaded GHDL and PlatformIO cache can be restored later.
