"""Refresh the HiPIMS firmware source index, or check it without writing files."""

import argparse
import hashlib
from pathlib import Path
import re

from check_firmware import FPGA, MCU, ROOT, TB, rtl_files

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


def menu_table(path):
    text = read(path)
    arrays = dict(re.findall(r"(s_(?:factors|values_str)_\w+)\[\]\s*=\s*\{([^}]+)\}", text))
    rows = {}
    for m in re.finditer(r"(?ms)^    \[MENU_ID_(\w+)\] = \{(.*?)^    \},", text):
        name, body = m.groups()
        if not re.search(r"\.event_cb\s*=\s*hipims_on_value_changed\b", body):
            continue
        fields = dict(re.findall(r"\.(\w+)\s*=\s*(-?\d+)", body))
        tag = int(fields["tag"])
        if tag in rows:
            raise ValueError(f"Duplicate menu tag {tag}")
        if "min" in fields:
            limits = f"{fields['min']}…{fields['max']}"
            factors = re.search(r"\.factors\s*=\s*(\w+)", body)
            step = arrays[factors[1]].strip() if factors else fields["step"]
        else:
            choices = re.search(r"\.values\s*=\s*(\w+)", body)
            limits = " / ".join(re.findall(r'"([^"]+)"', arrays[choices[1]]))
            step = "по кругу"
        item = link(path, name, text.count("\n", 0, m.start()) + 1)
        rows[tag] = f"| {tag} | {item} | {limits} | {step} |"
    if set(rows) != {0, *range(2, 48)} or "ENABLE" not in rows[0]:
        raise ValueError("Unexpected v3 menu coverage. Check the UI and update menu_table().")
    return [rows[i] for i in sorted(rows)]


def generate():
    rtl = rtl_files()
    qsf = FPGA / "Generator.qsf"
    c_files = list((MCU / "src").rglob("*.c")) + list((MCU / "test").rglob("*.c"))
    c_files += list((FPGA / "simulation").glob("*/check.c"))
    headers = [p for folder in (MCU / "include", MCU / "src") for p in folder.rglob("*.h")]
    inputs = [*c_files, *headers, *rtl, TB, qsf, FPGA / "Generator.sdc",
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
              "Поля с обработчиком `hipims_on_value_changed`. Числа даны в тактах CLK50. "
              "Period здесь полный. Адрес 1 обслуживает автомат синхронизации.", "",
              "| tag | ID | Диапазон или выбор | Шаги |", "| ---: | --- | --- | --- |",
              *menu_table(MCU / "src/menu/menu_data_config.c"),
              "", "## FPGA в порядке анализа", "",
              f"Источники {link(qsf)} и отдельный тестбенч. Для generate указан один экземпляр шаблона.",
              "", "| Файл | Строк | Прямые инстанцирования work |", "| --- | ---: | --- |"]
    for path in [*rtl, TB]:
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
