# Building and programming (STM32 and FPGA)

Language: **English** | [Русский](firmware-build_ru.md)

Single guide for building and programming the HiPIMS Controller v099 firmware. PowerShell commands
are run from the repository root unless stated otherwise.

> **Bench safety.** The firmware and the test projects are not part of the power-stage protection
> loop. Disconnect the power modules and unplug J10/J11 (and J8/J9 if needed) for bench work.
> `Test` mode and FPGA test builds are allowed only on a standalone controller board with the
> drivers disconnected.

**The FPGA and STM32 firmwares must match.** The current pair implements SPI v3 (see
[`firmware-fpga.md`](firmware-fpga.md), section 5). Old STM32 firmware with new FPGA firmware
(and vice versa) will not work. SPI v3 alone is not enough: register 48 (Leg A enable) added a
47th parameter after the first SPI v3 image.

| FPGA image | Parameters | Register 48 | With current STM32 firmware |
| --- | --- | --- | --- |
| Current `Generator-v099-SPIv3-EPCQ32A.jic` built from this RTL | 47 (2..48) | Leg A enable | Accepted: `CONFIG_VALID` = 0 after 2..47, 1 after 48 |
| Previous SPI v3 `.jic` built before Leg A enable | 46 (2..47) | ACK, ignored | Rejected: `ready = 0`, On/Test refused, no `ENABLE = 1` is sent |
| Pre-SPI-v3 `.jic` | — | — | Rejected by the BOOT_INFO signature check |

The compatibility check uses a separate `STATUS` poll after parameters 2..47 before register 48
is written; the wire protocol, flash format, register addresses and Test recovery policy are
unchanged. Old STM32 firmware on the current FPGA also fails its `CONFIG_VALID` check after
2..47, so it cannot start either.

## 1. Prerequisites

* PlatformIO, environment `bluepill_f103c8` (project `firmware/STM32F103C8T6/LCD_Menu`).
* Quartus Prime Standard 24.1 (the path below is `C:\altera\24.1std\quartus\bin64`; adjust
  `$quartusBin` if installed elsewhere).
* USB-Blaster on J7 (FPGA JTAG), CMSIS-DAP or ST-Link on J3 (STM32 SWD).
* Generated files (`output_files/Generator.sof`, `.jic`, `db/` etc.) are not part of the repository
  — build them as shown in section 2.

## 2. Building from scratch

FPGA (from the Quartus project directory):

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_sh.exe" --flow compile Generator
} finally {
    Pop-Location
}
```

Result: `firmware/fpga/HiPIMS-Generator/output_files/Generator.sof`. Device `10CL006YE144C8G`, pin
assignments in `Generator.qsf`, constraints in `Generator.sdc`.

STM32 (build only):

```powershell
pio run -d firmware/STM32F103C8T6/LCD_Menu -e bluepill_f103c8
```

If `pio` is not in `PATH`, use the full path:
`& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe" run -d ... -e bluepill_f103c8`.

## 3. STM32: programming over SWD (J3)

Connect the programmer to J3 with the board unpowered, then apply +5 V to J1 as usual.

| J3 | Signal |
| --- | --- |
| 1 | +3V3 |
| 2 | SWDIO (PA13) |
| 3 | SWCLK (PA14) |
| 4 | NRST |
| 5 | GND |

* NRST is brought out, so connect-under-reset works even if the firmware disabled SWD.
* If the board is self-powered, do not connect the programmer 3.3 V to J3.1 (on ST-Link clones it is
  an output). GND, SWDIO, SWCLK and NRST are enough.
* BOOT0 jumper (J2) removed — boot from flash.

Upload (the environment sets `upload_protocol = cmsis-dap`):

```powershell
pio run -d firmware/STM32F103C8T6/LCD_Menu -e bluepill_f103c8 -t upload
```

For ST-Link or another probe change `upload_protocol`/`upload_port` in `platformio.ini`, or run
OpenOCD/ST-LINK_CLI directly. After programming OpenOCD should print `Verified OK` and
`Resetting Target`. After reset the menu appears on the LCD and the encoder works.

**Settings in the STM32 flash survive programming over SWD.** The settings log occupies the last
1 KB page (`0x0800FC00`) and a normal download does not touch it — verified on the v3 board. A full
chip erase removes the settings. After a power cycle the parameters are restored from flash, while
the `Enable` mode always resets to `Off` (see
[`firmware-stm32-menu.md`](firmware-stm32-menu.md), section 7).

Post-programming check:

1. The LCD shows the menu with the `Enable` item (`Off / On / Test`); a long press confirms the
   selection.
2. Rotating the encoder scrolls the items and edits values; a long press confirms an edit or goes
   back one level.
3. Enable `Test` only with J10/J11 unplugged.

Fallback: the **system bootloader over UART, connector J4** (1 GND, 2 TX, 3 GND, 4 RX; lines through
330 Ω). Jumper J2 installed (BOOT0 = VDD), BOOT1 (PB2) pulled to GND; J2 removed — boot from flash.
USART1: 115200 8N1. The COM port number depends on the PC (check Device Manager).

## 4. FPGA: temporary .sof load over JTAG (no flash)

Connector **J7**, USB-Blaster pinout: 1 TCK, 2 GND, 3 TDO, 4 VCC (+3V3), 5 TMS, 9 TDI, 10 GND
(6–8 not connected). The load goes into FPGA SRAM: flash U5 is not involved, and the configuration
is lost at power-off or on the next load. **Do not confuse J7 with J3**: J3 is the STM32 SWD
connector, not USB-Blaster.

Find the cable name:

```powershell
& "$quartusBin\jtagconfig.exe"
```

One FPGA is expected in the chain; the tested cable name is `USB-Blaster [USB-0]`. Load:

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'p;output_files/Generator.sof@1'
} finally {
    Pop-Location
}
```

TCK has a 4.7 kΩ pull-down (R15); Intel recommends 1 kΩ — if JTAG is unreliable on a long cable,
replace R15 with 1 kΩ.

After the load the STM32 notices an FPGA reboot: the `R` counter in the `Errors` title increments and
`On` drops to `Off` until the operator issues a new command (see
[`firmware-stm32-menu.md`](firmware-stm32-menu.md), section 7).

## 5. FPGA: programming U5 for power-on configuration

The configuration scheme is **AS ×1, standard POR, 3.3 V**: MSEL[2:0] = 010 (MSEL1 to VCCA, MSEL0
and MSEL2 to GND), nCE tied to GND, nCONFIG/nSTATUS/CONF_DONE pulled up with 10 kΩ to +3V3_VCCIO,
the AS bus goes directly to U5, flash WP and HOLD are tied high.

**The flash is a Winbond part, not Intel EPCS/EPCQ.** Key points:

* **Check the fitted device.** The schematic lists W25Q128JVS (16 MiB), but the tested board
  carries **W25Q32JVSSIQ** (Quartus silicon ID `0x16`, JEDEC `ef4016`, 4 MiB). Use the **EPCQ32A**
  profile and **ASx1** for it. The
  EPCQ128A profile applies only to the 16 MiB variant and has not been verified on this board.
* **Disabling the ID check for FPGA boot is mandatory.** In the GUI: File → Convert Programming
  Files → **Advanced…** → **Disable EPCS/EPCQ ID check**. The checkbox is stored in the image and
  disables the ID check the FPGA performs when booting from flash; without it a Cyclone may fail to
  configure from a W25Q even with correct data. For `quartus_cpf` the equivalent is
  `PGMIO_IGNORE_EPCS_ID_CHECK=1` in a local `quartus.ini` (see the commands below).
* **The Programmer checks the ID itself.** Disabling the boot-time check does not disable the ID
  check performed by Quartus Programmer when writing. The tested board reports `silicon ID is
  0x16`.

Generating the `.jic` (PowerShell, from the repository root):

```powershell
$quartusBin = 'C:\altera\24.1std\quartus\bin64'
Push-Location firmware/fpga/HiPIMS-Generator
try {
    $sof = (Resolve-Path 'output_files/Generator.sof').Path
    $jic = Join-Path (Resolve-Path 'output_files').Path 'Generator-v099-SPIv3-EPCQ32A.jic'
    $convertDir = (New-Item -ItemType Directory -Force 'output_files/jic-convert').FullName
    Set-Content (Join-Path $convertDir 'quartus.ini') 'PGMIO_IGNORE_EPCS_ID_CHECK=1' -Encoding ascii

    Push-Location $convertDir
    try {
        & "$quartusBin\quartus_cpf.exe" -c -d EPCQ32A -s 10CL006YE144 -m ASx1 $sof $jic
        if ($LASTEXITCODE -ne 0) { throw 'Quartus did not create the JIC' }
    } finally {
        Pop-Location
    }
} finally {
    Pop-Location
}
```

The current SPI v3 image is `Generator-v099-SPIv3-EPCQ32A.jic` built from the current RTL
(`NUM_REGS = 49`, 47 parameters 2..48 including Leg A enable). A `.jic` with the older name
(without `SPIv3`) belongs to the previous firmware revision, and an SPI v3 `.jic` built before
register 48 has only 46 parameters and is rejected by the current STM32 firmware. The file name
alone is not proof of compatibility; recreate the `.jic` from the new `.sof` after every RTL
change.

Programming the flash and verifying the CRC:

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'ipv;output_files/Generator-v099-SPIv3-EPCQ32A.jic@1'
} finally {
    Pop-Location
}
```

The log of a successful write contains `silicon ID is 0x16`, `Programming device(s)`,
`Performing CRC verification` and `Successfully performed operation(s)`.

Checks after a power cycle:

1. Power the board off and on again.
2. Make sure CONF_DONE rises and the FPGA answers over SPI **before** any new JTAG load: with STM32
   v3 firmware the `Errors` item must not show `!` (synchronisation is established).
3. The `R` counter must not grow on every power-up; the mode is `Off`.
4. Previously saved period and channel settings must remain in place.

If the FPGA does not configure at power-up: match the `.jic` profile to the U5 marking, check
+3.3 V on U5 pin 8 and the R26 solder joint (2.2 Ω in the flash supply).

### If Quartus Programmer reports Failed

* **209031, expected 2 device(s) but found 1.** In the GUI keep a single FPGA instance with the
  `.jic` as a nested row (a separate `Generator.sof` row adds an extra device to the chain). On the
  nested flash row enable **Program/Configure** and **Verify**.
* **209025, Can't recognize silicon ID.** Match the U5 marking and image profile (`EPCQ32A` for
  W25Q32JV). Check +3.3 V on U5 pin 8 and the R26 solder joint.

## 6. Fallback: programming U5 with an external programmer (clip)

If Quartus Programmer refuses the flash, program U5 with an external SPI programmer.

* **SOIC-8 208 mil clip** directly on U5 (5.3 mm body).
* **Hold the FPGA in reset:** keep CL_NCONFIG at "0" during the whole write so the FPGA does not
  drive the AS bus. There is no dedicated pad yet — only pull-up R22; add a CL_NCONFIG pad next to
  GND in the next board revision. (Check the AS bus behaviour with nCONFIG = 0 and nCE = GND
  against the Cyclone 10 LP Handbook, AS configuration section.)
* **Power the flash from the board**, do not connect the programmer VCC: through R26 (2.2 Ω) it
  would feed the whole +3V3 rail together with the FPGA.
* **Programmer logic must be 3.3 V.** A cheap CH341A outputs 5 V on SPI out of the box — it needs a
  3.3 V modification or another programmer (FT2232H, Raspberry Pi, Bus Pirate).
* **The file is `.rpd`, not `.jic`:** Convert Programming Files, the profile of the fitted U5
  (EPCQ32A), Active Serial, with "Disable EPCS/EPCQ ID check". Write it from address 0 (flashrom,
  ch341prog). In `.rpd` the bits are already in AS order.
* After the write release CL_NCONFIG or cycle power → CONF_DONE must rise.

## 7. FPGA diagnostics on the bench

Test projects (pin test, diag, probe, monitor) and how to run them are described in
[`fpga-diagnostics.md`](fpga-diagnostics.md).
