# Диагностика ПЛИС на стенде

Язык: **Русский** | [English](fpga-diagnostics.md)

Проекты проверки и наблюдения за ПЛИС лежат в `firmware/fpga/test/`. Все они предназначены только
для отдельной платы контроллера: **обесточьте силовую часть и отсоедините кабели J10 и J11** до
загрузки. Тестовые сборки игнорируют FLT и не реализуют защит, режим конфигурации из U5 не
используется (загрузка идёт в SRAM по JTAG через J7). Флеш U5 не записывайте.

Команды ниже выполняются из корня репозитория; `quartus_sh`, `quartus_pgm` и `quartus_stp` берутся
из установленного Quartus (в примерах `$quartusBin` — каталог `bin64`, см.
[`firmware-build_ru.md`](firmware-build_ru.md)).

## 1. `test.qpf` — меандр на выводах 42 и 46 (HP0)

Сборка и загрузка:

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

Оба плеча HP0 переключаются синхронно, все четыре HP.RST и остальные HP.CTL в это время равны нулю.

* При Y3 = 50 МГц (IC1.22) ожидается меандр 1 кГц, 0–3,3 В, по 500 мкс на уровень. Частота выхода
  равна частоте Y3 / 50 000.
* Измерять на J10.8 (B) и J10.2 (A) относительно J10.7.
* Если импульсов нет, проверить IC1.42 (B) и IC1.46 (A) до буферов 74HC14. Если нет и там —
  проверить тактирование IC1.22 и успешность конфигурации.

## 2. `diag.qpf` — проверка без зависимости от Y3 на выводе 46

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

После загрузки `output_files/diag.sof` на IC1.46 и J10.2 ожидается постоянная единица даже при
остановленном Y3. IC1.42 и J10.8 по-прежнему дают 1 кГц при тактировании 50 МГц. Тактирование
можно проверить на R27 с обеих сторон (Y3.3 и IC1.22).

## 3. `probe.qpf` — диагностика двух банков через JTAG

Только на отключённом от силовых плат контроллере.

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

По умолчанию все CTL низкие. С одной платой и одним программатором скрипт `probe.tcl` перебирает
`0000`, `0101`, `1010` и оставляет меандр на всех четырёх выходах. Порядок `drive` слева направо —
IC1.70, 67, 46, 42 (внутренние сигналы до выходных буферов). `ticks` считает полупериоды (2000 в
секунду при 50 МГц). Все HP.RST удерживаются в нуле.

## 4. Наблюдение за `HiPIMS-Generator`

С отсоединёнными драйверами подготовьте копию проекта с монитором и соберите её:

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

Проект использует RTL соседнего `firmware/fpga/HiPIMS-Generator` и добавляет наблюдение за
сигналами в копии `Generator.vhd`. После изменений исходного проекта подготовку нужно повторить.

`read_monitor.tcl` читает счётчики: `CS` считает спады выбора SPI, `A` и `B` — фронты внутренних
HP0_A_CTL и HP0_B_CTL по модулю 65536. `request` показывает совпадение REG_TEST с TEST_COMMAND,
`test` — выбранный режим, `running` — разрешение запуска. Период равен
(period + 50000) / 50 мкс, ширины равны widthA / 50 и widthB / 50 мкс при 50 МГц. Для повторной
отправки команды подтвердите Off, затем Test долгим нажатием энкодера.
