"""Refresh the HiPIMS firmware source index, or check it without writing files."""

import argparse
import hashlib
from pathlib import Path
import re

from check_firmware import FPGA, MCU, ROOT, TBS, rtl_files

INDEX = ROOT / "docs/map/index.md"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def link(path, title=None, line=None):
    anchor = f"#L{line}" if line else ""
    return f"[`{title or path.name}`](../../{path.relative_to(ROOT).as_posix()}{anchor})"


def symbols(path, pattern):
    source = read(path)
    return ", ".join(link(path, match[1], 1 + source.count("\n", 0, match.start()))
                     for match in re.finditer(pattern, source, re.MULTILINE)) or "—"


def digest(files):
    # Checkout line endings and unrelated commits must not invalidate the map.
    h = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.as_posix()):
        h.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        h.update(read(path).encode() + b"\0")
    return h.hexdigest()


def menu_table(fields, source, header):
    """Rows for the register-backed fields.

    The readable item baseline test/menu_host.fields carries every address,
    range, choice and step; links point at the item table in
    src/hipims_menu.c (per-channel rows share the HIPIMS_CH_ITEMS() macro
    invocation of their channel)."""
    text = read(source)
    names = dict(re.findall(r"(HIPIMS_MENU_ITEM_\w+)\s*=\s*(\d+)", read(header)))
    enum = {int(number): name for name, number in names.items()}
    rows = {}
    for line in read(fields).splitlines():
        m = re.match(r"^ *(\d+) ([bctda]) (.{15}) (.*)$", line)
        if not m:
            raise ValueError(f"Unexpected fields line: {line!r}")
        item, kind, title, detail = int(m[1]), m[2], m[3].strip(), m[4]
        if kind == "c":
            d = re.match(r"choice (.*) tag (\d+)$", detail)
            limits, step, tag = " / ".join(d[1].split()), "по кругу", int(d[2])
        elif kind == "t":
            d = re.match(r"(\S+) factor (.*) tag (\d+)$", detail)
            limits, step, tag = d[1].replace("..", "…"), d[2].replace(" ", ", "), int(d[3])
        elif kind == "d":
            d = re.match(r"(\S+) step (\S+) tag (\d+)$", detail)
            limits, step, tag = d[1].replace("..", "…"), d[2], int(d[3])
        else:
            continue  # branches and the action leaf are not register-backed
        if tag in rows:
            raise ValueError(f"Duplicate menu tag {tag}")
        name = enum[item]
        at = text.find(f"[{name}] = {{")
        if at < 0:
            channel = re.fullmatch(r"HIPIMS_MENU_ITEM_CH(\d+)(?:_ENABLE|_DELAY|_WIDTH)?", name)
            if channel is None:
                raise ValueError(f"Cannot locate {name} in {source.name}")
            at = text.find(f"HIPIMS_CH_ITEMS({channel[1]},")
            if at < 0:
                raise ValueError(f"Cannot locate channel {channel[1]} in {source.name}")
        label = name.removeprefix("HIPIMS_MENU_ITEM_")
        item_link = link(source, label, text.count("\n", 0, at) + 1)
        rows[tag] = f"| {tag} | {item_link} | {limits} | {step} |"
    if set(rows) != {0, *range(2, 49)} or "ENABLE" not in rows[0]:
        raise ValueError("Unexpected v3 menu coverage. Check the UI and update menu_table().")
    return [rows[i] for i in sorted(rows)]


def generate():
    rtl = rtl_files()
    qsf = FPGA / "Generator.qsf"
    c_files = list((MCU / "src").rglob("*.c")) + list((MCU / "test").rglob("*.c"))
    c_files += list((FPGA / "simulation").glob("*/check.c"))
    headers = [p for folder in (MCU / "include", MCU / "src") for p in folder.rglob("*.h")]
    inputs = [*c_files, *headers, *rtl, *TBS, qsf, FPGA / "Generator.sdc",
              FPGA / "Generator.qpf", MCU / "platformio.ini"]
    lines = [
        "# Индекс прошивок v099", "",
        "Собран [скриптом](../../scripts/firmware_map.py). Для обновления из корня "
        "выполни `python3 scripts/firmware_map.py`. [Карта](README.md).", "",
        f"SHA-256 по {len(inputs)} файлам (пути, UTF-8, LF) — `{digest(inputs)}`.", "",
        "## STM32 и проверки на ПК", "",
        "Определения функций C по форме записи в проекте. Ссылки ведут к строкам исходников.", "",
        "| Файл | Строк | Функции |", "| --- | ---: | --- |",
    ]
    fn = r"^(?:static[ \t]+)?(?:inline[ \t]+)?(?:const[ \t]+)?\w+[ \t]+\**(\w+)\s*\([^;{}]*\)\s*\{"
    for path in sorted(c_files, key=lambda p: p.as_posix()):
        base = MCU if MCU in path.parents else FPGA
        name = path.relative_to(base).as_posix()
        lines.append(f"| {link(path, name)} | {len(read(path).splitlines())} | {symbols(path, fn)} |")
    lines += ["", "## Меню и регистры", "",
              "Поля таблицы меню с тегом регистра, по эталону "
              f"{link(MCU / 'test/menu_host.fields')}. Числа даны в тактах CLK50. "
              "Period здесь полный. Адрес 1 обслуживает автомат синхронизации.", "",
              "| tag | Пункт | Диапазон или выбор | Шаги |", "| ---: | --- | --- | --- |",
              *menu_table(MCU / "test/menu_host.fields", MCU / "src/hipims_menu.c",
                          MCU / "include/hipims_menu.h"),
              "", "## FPGA в порядке анализа", "",
              f"Источники {link(qsf)} и отдельные тестбенчи. Для generate указан один экземпляр шаблона.",
              "", "| Файл | Строк | Прямые инстанцирования work |", "| --- | ---: | --- |"]
    for path in [*rtl, *TBS]:
        instances = symbols(path, r"(?i)^[ \t]*\w+\s*:\s*entity\s+work\.(\w+)")
        lines.append(f"| {link(path)} | {len(read(path).splitlines())} | {instances} |")
    lines += ["", "## Имена SPI", ""]
    for path, pattern in [
        (MCU / "include/hipims_spi.h", r"^#define (HIPIMS_(?:REG_\w+|NUM_REGS|STATUS_\w+|TEST_COMMAND|BEGIN_CONFIG_KEY))\b"),
        (FPGA / "rtl/spi_regs_pkg.vhd", r"^[ \t]*constant (\w+)"),
    ]:
        lines += [f"{link(path)} — {symbols(path, pattern)}.", ""]
    lines += ["## Назначения IC1", "", "| Сигнал | Ножка |", "| --- | ---: |"]
    for i, s in enumerate(read(qsf).splitlines(), 1):
        pin = re.match(r"set_location_assignment PIN_(\d+) -to (\S+)", s)
        if pin:
            lines.append(f"| {link(qsf, pin[2], i)} | {pin[1]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on a missing or stale index")
    args = parser.parse_args()
    data = generate()
    if args.check:
        if not INDEX.is_file() or read(INDEX) != data:
            parser.exit(1, "Stale index. Run python3 scripts/firmware_map.py\n")
        print("OK docs/map/index.md")
    else:
        INDEX.parent.mkdir(parents=True, exist_ok=True)
        INDEX.write_bytes(data.encode())
