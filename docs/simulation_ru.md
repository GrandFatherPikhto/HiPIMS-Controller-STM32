# Рабочий каталог simulation/

Язык: **Русский** | [English](simulation.md)

`firmware/fpga/HiPIMS-Generator/simulation/` — локальная песочница, в которой по частям
накапливались симуляция ПЛИС, хостовые проверки меню, эксперименты с флешем и логи. Это **не
часть сборки проекта**: ничего из `simulation/` не используется `Generator.qpf` или PlatformIO.
Каталог занимает около 1,8 ГБ, поэтому в git попадает только небольшой белый список.

## 1. Что в git, а что нет

* Родительский [`firmware/fpga/HiPIMS-Generator/.gitignore`](../firmware/fpga/HiPIMS-Generator/.gitignore)
  игнорирует файлы в `simulation/*`, но пропускает каталоги (`!simulation/*/`), чтобы git читал
  вложенный `.gitignore`.
* [`simulation/.gitignore`](../firmware/fpga/HiPIMS-Generator/simulation/.gitignore) устроен как
  белый список: `*` (игнорировать всё), `!*/` (заходить в каталоги), затем явные исключения
  тяжёлых/сгенерированных деревьев, затем `!путь/к/файлу` для нужных исходников.
* **Отслеживаются:** `simulation/.gitignore`; рукописные TCL-сценарии, Verilog-обвязка
  `Programmer.v`/`RawProgrammer.v`, проекты `Programmer.qpf/.qsf/.sdc` и `RawProgrammer.qpf/.qsf`,
  `quartus.ini` в `flash-bridge/`; `watchdog/spi.opt`; исходники хостовых проверок
  `check.c`/`check.cmd` в `lcd-enable-test/`, `lcd-menu-nav/`, `menucraft-review/`.
* **Не отслеживаются:** скачанный GHDL (`ghdl.tar.zst`, `zlib.tar.zst`, `ucrt64/`), `pio-core/`,
  копии проектов (`menucraft-hp2/`, `stm32-hp2/`), всё сгенерированное (`*_bridge/`, `*.qsys`,
  `*.sopcinfo`, `*.pof`, `*.rpd`, `*.jic`, `*.bin`, `*.exe`, `*.obj`, `work-obj08.cf`, `*.vcd`),
  логи `*.log` и дампы `stm32-boot-failure/`, `jic-v099/`, `jic-epcs16/`, `firmware-doc-check/`.
* Чтобы добавить файл в git: допишите `!путь/к/файлу` в `simulation/.gitignore` и убедитесь, что
  его каталог не исключён (строки без `!`). Проверить можно так:
  `git check-ignore -v -n firmware/fpga/HiPIMS-Generator/simulation/flash-bridge/create.tcl`.

## 2. Состав каталога

| Путь | Что это |
| --- | --- |
| `ucrt64/`, `ghdl.tar.zst`, `zlib.tar.zst` | распакованный и исходный GHDL (`ucrt64/bin/ghdl.exe`) для симуляции VHDL |
| `work-obj08.cf`, `watchdog/` | следы прогона тестбенча в GHDL: рабочая библиотека, `spi.opt` (список сигналов), `spi.vcd` (волны) |
| `pio-core/` | кэш и пакеты PlatformIO (скачаны автоматически) |
| `flash-bridge/` | эксперимент «доступ к U5 через JTAG ПЛИС»: рукописные TCL и Verilog, сгенерированные Qsys-системы, проекты Quartus, логи и дампы |
| `jic-v099/` | результаты конвертации `.jic`/`.pof` для EPCQ16A и EPCQ32A и логи записи/проверки U5 |
| `firmware-doc-check/` | проверка команды из документации: `check-EPCQ32A.jic` + `quartus.ini` |
| `jic-epcs16/` | пустой каталог (след пробной конвертации) |
| `stm32-boot-failure/` | логи OpenOCD/CMSIS-DAP и снимки (`registers.log`, `samples.log`, `spi-counters.log`, `flash-app.bin`) |
| `stm32-hp2/` | копия отдельного PlatformIO-проекта прошивки HP2 и её `build.log` |
| `menucraft-hp2/` | копия генератора MenuCraft, старое описание меню (`hipims.yaml`) и его вывод в `output/` |
| `lcd-enable-test/`, `lcd-menu-nav/`, `menucraft-review/` | хостовые проверки меню на ПК: `check.c`, `check.cmd`, копии заголовков/исходников, собранные `check.exe` |
| `quartus-build.log`, `lcd-menu-build.log` | логи сборки ПЛИС и STM32 (оба скопированы из других рабочих мест) |

## 3. Как работать

### 3.1. Симуляция ПЛИС в GHDL

Отслеживаемый `watchdog/spi.opt` — список сигналов для волновой диаграммы (sck, mosi, miso, cs_n,
hp0_a, hp0_reset_n). Скачанный GHDL лежит в `ucrt64/bin/ghdl.exe`; если GHDL уже установлен
системно, можно использовать его.

Из каталога `firmware/fpga/HiPIMS-Generator`:

```powershell
$ghdl = 'simulation\ucrt64\bin\ghdl.exe'
& $ghdl -a --std=08 rtl\*.vhd tb\tb_generator_v099.vhd
& $ghdl -e --std=08 tb_generator_v099
& $ghdl -r --std=08 tb_generator_v099 --vcd=simulation\watchdog\spi.vcd `
    --read-wave-opt=simulation\watchdog\spi.opt
```

* Тестбенч рассчитан на VHDL-2008; в нём watchdog сокращён до 20 мс (в железе 1 с).
* `work-obj08.cf` создаётся в каталоге запуска и в git не попадает.
* `spi.vcd` можно открыть в GTKWave; содержимое `spi.opt` — это имена сигналов из
  `tb_generator_v099`, а не файл настроек GHDL.
* Результаты этого прогона не являются стендовыми испытаниями; они перечислены в
  [`hardware-tests_ru.md`](hardware-tests_ru.md), раздел «Симуляция и хостовые тесты».

### 3.2. Хостовые проверки меню (без платы)

`lcd-menu-nav/check.cmd` и `lcd-enable-test/check.cmd` собирают `check.c` компилятором MSVC
(`cl`) из Visual Studio и запускают `check.exe`. Путь к `vcvars64.bat` в `check.cmd` жёстко задан
(`C:\Program Files\Microsoft Visual Studio\18\Community\...`) — при другой установке поправьте.

* `menucraft-review/` компилирует локальные копии `menu_navigate.c`, `menu_data_tree.c`,
  `menu_edit.c` и `include/`; это снимок сгенерированного слоя для проверки навигации.
* `lcd-menu-nav/` берёт исходники из репозитория по пути `..\..\LCD_Menu\...`, `lcd-enable-test/`
  — по `..\..\LCD_Menu\include` и `..\..\LCD_Menu\src\hipims_menu_glue.c`. Это пути времён, когда
  `LCD_Menu` лежал рядом с проектом ПЛИС; в текущем дереве их нужно заменить на
  `..\..\..\..\STM32F103C8T6\LCD_Menu\...` (от `simulation/<проверка>/` до корня четыре уровня
  вверх).
* Проверки полезны при правках навигации, возврата по долгому нажатию и генерации значений; после
  изменения `LCD_Menu/src/menu` копии заголовков/исходников в каталогах проверок нужно обновить.

### 3.3. Эксперимент flash-bridge (доступ к U5 через JTAG ПЛИС)

Идея: временно загрузить в ПЛИС мост `altera_jtag_avalon_master` + `intel_generic_serial_flash_interface_top`
и через JTAG читать/писать конфигурационный флеш U5 TCL-скриптами. Рукописная часть —
`create.tcl`/`raw-create.tcl` (создание Qsys-систем), `Programmer.v`/`RawProgrammer.v` (верхний
уровень, все CTL и RST_N принудительно в нуле), проекты Quartus и сценарии
`read-id.tcl`, `raw-spi.tcl`, `program-rpd.tcl`, `raw-program.tcl`, `write-byte.tcl`,
`protection.tcl` и т. д.

Порядок работы (из `simulation/flash-bridge`, Quartus 24.1):

1. Сгенерировать Qsys: `qsys-script --script=create.tcl` (или `raw-create.tcl`), затем
   `qsys-generate` — каталоги `flash_bridge/` и `raw_bridge/`, `*.qsys`, `*.sopcinfo` появятся
   заново.
2. Собрать `Programmer.qpf` (или `RawProgrammer.qpf`) и загрузить `.sof` в ПЛИС по JTAG через J7.
3. Запускать сценарии через `quartus_stp`/System Console; они работают с мастером JTAG и
   обращаются к U5 по шине AS. Перед записью `program-rpd.tcl`/`raw-program.tcl` читают текущее
   содержимое (`flash-before.bin`) и проверяют защиту от записи.
4. Результаты экспериментов — в `*.log` и `*.bin` рядом (в git не входят).

Важно: это исследовательский путь. **Проверенная процедура записи U5** (`.jic` под EPCQ32A,
`PGMIO_IGNORE_EPCS_ID_CHECK=1`, `quartus_pgm ... ipv`) описана в
[`firmware-build_ru.md`](firmware-build_ru.md), раздел 5. Работать с flash-bridge можно только на
отдельной плате с отсоединёнными J10/J11 и без силовых модулей.

### 3.4. Копии смежных проектов

* `menucraft-hp2/` — копия генератора MenuCraft (`generate_menu.py`, `generate_menu/`,
  `templates/`, `config/`) и устаревшее описание меню `hipims.yaml` (эпоха SPI v2) с выводом в
  `output/`. Текущий сгенерированный слой лежит в
  `firmware/STM32F103C8T6/LCD_Menu/src/menu/`, а требования к меню — в
  [`firmware-stm32-menu_ru.md`](firmware-stm32-menu_ru.md), раздел 11.
* `stm32-hp2/` — снимок отдельного PlatformIO-проекта прошивки HP2 (не собирается из этого
  репозитория).
* `stm32-boot-failure/`, `jic-v099/`, `firmware-doc-check/` — сохранённые свидетельства отладки
  (логи, дампы, тестовые `.jic`). Для сборки они не нужны.

## 4. Что можно удалять

Каталог целиком можно удалить или пересоздать: сборка проекта от него не зависит. Сохранять
имеет смысл отслеживаемый белый список (скрипты, Verilog и исходники проверок) — он и хранится в
git. Скачанные GHDL и PlatformIO-кэш восстанавливаются заново.
