# The simulation/ scratch directory

Language: **English** | [Русский](simulation_ru.md)

`firmware/fpga/HiPIMS-Generator/simulation/` is a local scratch area where, over several sessions,
FPGA simulation, host-side menu checks, flash experiments and logs accumulated. It is **not part of
the build**: nothing in `simulation/` is used by `Generator.qpf` or PlatformIO. The directory grows
to about 1.8 GB, so only a small whitelist is tracked by git.

## 1. What is in git and what is not

* The parent [`firmware/fpga/HiPIMS-Generator/.gitignore`](../firmware/fpga/HiPIMS-Generator/.gitignore)
  ignores files under `simulation/*` but lets git descend into directories (`!simulation/*/`) so
  that the nested `.gitignore` is read.
* [`simulation/.gitignore`](../firmware/fpga/HiPIMS-Generator/simulation/.gitignore) is a
  whitelist: `*` (ignore everything), `!*/` (descend into directories), then explicit exclusions of
  heavy/generated trees, then `!path/to/file` for the wanted sources.
* **Tracked:** `simulation/.gitignore`; `update-host-headers.cmd`; `flash-bridge/README.md`,
  hand-written TCL scripts, the Verilog wrappers `Programmer.v`/`RawProgrammer.v`, projects
  `Programmer.qpf/.qsf/.sdc` and `RawProgrammer.qpf/.qsf`, `quartus.ini` in `flash-bridge/`;
  `watchdog/spi.opt`; the sources of the host checks `check.c`/`check.cmd` in `lcd-enable-test/`,
  `lcd-menu-nav/`, `menucraft-review/`.
* **Not tracked:** the downloaded GHDL (`ghdl.tar.zst`, `zlib.tar.zst`, `ucrt64/`), `pio-core/`,
  copies of related projects (`menucraft-hp2/`, `stm32-hp2/`), generated output (`*_bridge/`,
  `*.qsys`, `*.sopcinfo`, `*.pof`, `*.rpd`, `*.jic`, `*.bin`, `*.exe`, `*.obj`, `work-obj08.cf`,
  `*.vcd`), logs `*.log` and captures in `stm32-boot-failure/`, `jic-v099/`, `jic-epcs16/`,
  `firmware-doc-check/`.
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
| `menucraft-hp2/` | copy of the MenuCraft generator, an old menu description (`hipims.yaml`) and its `output/` |
| `lcd-enable-test/`, `lcd-menu-nav/`, `menucraft-review/` | host-side menu checks on a PC: `check.c`, `check.cmd`, copies of headers/sources, built `check.exe` |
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
* The testbench requires VHDL-2008; its watchdog is shortened to 20 ms (1 s in hardware).
* `work-obj08.cf` is created in the run directory and is not tracked.
* `spi.vcd` opens in GTKWave; `spi.opt` is a list of signal names from `tb_generator_v099`, not a
  GHDL settings file.
* These runs are not bench tests; they are listed separately in
  [`hardware-tests.md`](hardware-tests.md), "Simulation and host tests".

### 3.2. Host-side menu checks (no board)

`lcd-menu-nav/check.cmd` and `lcd-enable-test/check.cmd` compile `check.c` with MSVC `cl` from
Visual Studio and run `check.exe`; `menucraft-review/check.cmd` does the same on its local
snapshot. The `vcvars64.bat` path in `check.cmd` is hard-coded
(`C:\Program Files\Microsoft Visual Studio\18\Community\...`) — adjust it for another
installation.

The generated menu headers contain empty stub structs (`typedef struct ... {}`), which MSVC
rejects in C mode (C2016). `update-host-headers.cmd` therefore copies the current headers from
`firmware/STM32F103C8T6/LCD_Menu/src/menu/include` into `lcd-menu-nav/include` and
`lcd-enable-test/menu-include` and adds `char unused;` to the two stub structs; `check.cmd` calls
it before compiling, so the snapshots stay in sync with the firmware tree.

* `lcd-menu-nav/` — navigation, long-press back from branches, and the encoder direction
  (`Off → On → Test`, `Period → Leg A → Leg B`). Compiles the current
  `LCD_Menu/src/menu/menu_navigate.c`, `menu_data_tree.c`, `menu_edit.c`; the scripts point to
  `..\..\..\..\STM32F103C8T6\LCD_Menu`.
* `lcd-enable-test/` — SPI v3 glue (`hipims_menu_glue.c`): Enable is delegated to
  `hipims_sync_select()` and the resulting mode is mirrored; a refused switch falls back to Off;
  the period offset is applied on write and on load; out-of-range tags are ignored; a stale
  stored Enable is dropped on load.
* `menucraft-review/` — self-contained snapshot (local copies of `menu_navigate.c`,
  `menu_data_tree.c`, `menu_edit.c` and `include/`) checking the MenuCraft generator result.
* Each check prints a `... passed.` line on success. After changing the menu sources just rerun
  `check.cmd`: the header snapshot is refreshed automatically. No board is needed.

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
   first), while `raw-program.tcl` creates the backup automatically if it is missing or has the
   wrong size and reuses an existing complete backup.
4. Results are in the adjacent `*.log` and `*.bin` files (not tracked).

Note: this is an investigatory path. The **verified U5 programming procedure** (`.jic` for EPCQ32A,
`PGMIO_IGNORE_EPCS_ID_CHECK=1`, `quartus_pgm ... ipv`) is described in
[`firmware-build.md`](firmware-build.md), section 5. Only use flash-bridge on a standalone
board with J10/J11 unplugged and the power modules disconnected.

### 3.4. Copies of related projects

* `menucraft-hp2/` — a copy of the MenuCraft generator (`generate_menu.py`, `generate_menu/`,
  `templates/`, `config/`) and an outdated menu description `hipims.yaml` (SPI v2 era) with its
  output in `output/`. The current generated layer is
  `firmware/STM32F103C8T6/LCD_Menu/src/menu/`, and menu requirements are in
  [`firmware-stm32-menu.md`](firmware-stm32-menu.md), section 11.
* `stm32-hp2/` — a snapshot of a separate PlatformIO project (HP2 firmware; not built from this
  repository).
* `stm32-boot-failure/`, `jic-v099/`, `firmware-doc-check/` — saved debugging evidence (logs,
  dumps, test `.jic` files). Not needed for a build.

## 4. What can be deleted

The whole directory can be removed or recreated: the project build does not depend on it. Only the
tracked whitelist (scripts, Verilog and check sources) is worth keeping, and it is in git. The
downloaded GHDL and PlatformIO cache can be restored later.
