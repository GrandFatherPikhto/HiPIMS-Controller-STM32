"""Run the v099 host checks and the VHDL testbench without touching hardware."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MCU = ROOT / "firmware/STM32F103C8T6/LCD_Menu"
FPGA = ROOT / "firmware/fpga/HiPIMS-Generator"
TB = FPGA / "tb/tb_generator_v099.vhd"
HP0_TB = FPGA / "tb/tb_hp0_interlock.vhd"
TBS = (TB, HP0_TB)


def rtl_files():
    qsf = (FPGA / "Generator.qsf").read_text(encoding="utf-8")
    files = re.findall(r'(?m)^set_global_assignment\s+-name VHDL_FILE\s+(.+)$', qsf)
    if not files:
        raise ValueError("No VHDL sources found in Generator.qsf")
    return [FPGA / name.strip().strip('"') for name in files]


def host_checks(work):
    menu_sources = [MCU / "src/hipims_menu.c", MCU / "src/hipims_menu_glue.c"]
    tests = {
        "sync_host": ([MCU / "test/sync_host.c", MCU / "src/hipims_sync.c"], [[]], []),
        "menu_host": ([MCU / "test/menu_host.c", *menu_sources],
                      [[MCU / "test/menu_host.golden"],
                       ["--fields", MCU / "test/menu_host.fields"]], []),
        "menu_sync_host": ([MCU / "test/menu_sync_host.c", *menu_sources,
                            MCU / "src/hipims_sync.c"], [[]], []),
        "uart_host": ([MCU / "test/uart_host.c", MCU / "src/hipims_uart.c"],
                      [[]], ["-DHIPIMS_UART_HOST"]),
        "uart_sync_host": ([MCU / "test/uart_sync_host.c", MCU / "src/hipims_uart.c",
                            *menu_sources, MCU / "src/hipims_sync.c"],
                           [[]], ["-DHIPIMS_UART_HOST"]),
    }
    for name, (sources, runs, defines) in tests.items():
        print("Host", name, flush=True)
        exe = work / (name + (".exe" if os.name == "nt" else ""))
        subprocess.run([os.getenv("CC", "cc"), "-std=gnu11", "-I", MCU / "include",
                        *defines, *sources, "-o", exe], cwd=work, check=True)
        for extra in runs:
            subprocess.run([exe, *extra], cwd=work, check=True, timeout=30)


def simulate(work):
    ghdl = os.getenv("GHDL", "ghdl")
    subprocess.run([ghdl, "-a", "--std=08", *rtl_files()],
                   cwd=work, check=True, timeout=180)
    for tb in TBS:
        print("GHDL", tb.stem, flush=True)
        subprocess.run([ghdl, "-a", "--std=08", tb],
                       cwd=work, check=True, timeout=180)
        subprocess.run([ghdl, "-e", "--std=08", tb.stem],
                       cwd=work, check=True, timeout=180)
        subprocess.run([ghdl, "-r", "--std=08", tb.stem,
                        "--assert-level=error"],
                       cwd=work, check=True, timeout=180)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["all", "host", "rtl"], nargs="?", default="all")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="hipims-") as directory:
            if args.suite != "rtl":
                host_checks(Path(directory))
            if args.suite != "host":
                simulate(Path(directory))
    except (OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print("PASS", args.suite)


if __name__ == "__main__":
    main()
