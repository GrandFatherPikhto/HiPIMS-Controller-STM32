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
* **Отслеживаются:** `simulation/.gitignore`; `update-host-headers.cmd`; `flash-bridge/README.md`,
  рукописные TCL-сценарии, Verilog-обвязка `Programmer.v`/`RawProgrammer.v`, проекты
  `Programmer.qpf/.qsf/.sdc` и `RawProgrammer.qpf/.qsf`, `quartus.ini` в `flash-bridge/`;
  `watchdog/spi.opt`; исходники хостовых проверок `check.c`/`check.cmd` в `lcd-enable-test/`,
  `lcd-menu-nav/`, `menucraft-review/`.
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
| `lcd-enable-test/`, `lcd-menu-nav/`, `menucraft-review/` | хостовые проверки меню на ПК: `check.c`, `check.cmd`, обновляемые снимки заголовков (генерирует `update-host-headers.cmd`), собранные `check.exe` |
| `quartus-build.log`, `lcd-menu-build.log` | логи сборки ПЛИС и STM32 (оба скопированы из других рабочих мест) |

## 3. Как работать

### 3.1. Симуляция ПЛИС в GHDL

Отслеживаемый `watchdog/spi.opt` — список сигналов для волновой диаграммы (sck, mosi, miso, cs_n,
hp0_a, hp0_reset_n). Скачанный GHDL лежит в `ucrt64/bin/ghdl.exe`; если GHDL уже установлен
системно, можно использовать его (если скачанная копия не стартует, например из-за отсутствующей
DLL, берите системный GHDL).

Файлы VHDL нужно анализировать **в порядке из `Generator.qsf`**: сначала пакеты
(`pulse_gen_pkg`, `spi_regs_pkg`), затем их пользователи. Команда вида `rtl\*.vhd` на чистой
библиотеке падает: по алфавиту первым идёт `anode_channel.vhd`, а `pulse_gen_pkg` ещё не собран.

Из каталога `firmware/fpga/HiPIMS-Generator`:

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

* Список повторяет `set_global_assignment -name VHDL_FILE` из `Generator.qsf`; тестбенч идёт
  последним.
* Тестбенч рассчитан на VHDL-2008; в нём watchdog сокращён до 20 мс (в железе 1 с).
* `work-obj08.cf` создаётся в каталоге запуска и в git не попадает.
* `spi.vcd` можно открыть в GTKWave; содержимое `spi.opt` — это имена сигналов из
  `tb_generator_v099`, а не файл настроек GHDL.
* Результаты этого прогона не являются стендовыми испытаниями; они перечислены в
  [`hardware-tests_ru.md`](hardware-tests_ru.md), раздел «Симуляция и хостовые тесты».

### 3.2. Хостовые проверки меню (без платы)

`lcd-menu-nav/check.cmd`, `lcd-enable-test/check.cmd` и `menucraft-review/check.cmd` собирают
`check.c` компилятором MSVC (`cl`) из Visual Studio и запускают `check.exe`. Путь к
`vcvars64.bat` в `check.cmd` жёстко задан
(`C:\Program Files\Microsoft Visual Studio\18\Community\...`) — при другой установке поправьте.

В сгенерированных заголовках меню есть пустые структуры-заглушки (`typedef struct ... {}`),
которые MSVC в режиме C не принимает (C2016). Поэтому `update-host-headers.cmd` копирует
актуальные заголовки из `firmware/STM32F103C8T6/LCD_Menu/src/menu/include` в
`lcd-menu-nav/include`, `lcd-enable-test/menu-include` и `menucraft-review/include` и добавляет
`char unused;` в две такие структуры; каждый `check.cmd` вызывает его перед сборкой, так что
никакие локальные копии заголовков и исходников в git не нужны — в чистом клоне достаточно
отслеживаемых `check.c`, `check.cmd` и `update-host-headers.cmd`.

* `lcd-menu-nav/` — навигация, возврат по долгому нажатию из веток и направление энкодера
  (`Off → On → Test`, `Period → Leg A → Leg B`). Собирает актуальные
  `LCD_Menu/src/menu/menu_navigate.c`, `menu_data_tree.c`, `menu_edit.c`; пути в скриптах ведут на
  `..\..\..\..\STM32F103C8T6\LCD_Menu`.
* `lcd-enable-test/` — связка SPI v3 (`hipims_menu_glue.c`): Enable делегируется в
  `hipims_sync_select()`, а выбранный режим отражается обратно; при отказе переключения меню
  возвращается в Off; смещение периода применяется при записи и загрузке; теги вне диапазона
  игнорируются; старое сохранённое Enable при загрузке отбрасывается.
* `menucraft-review/` — поведение сгенерированного C-кода меню: направление обхода, границы
  списков, INT8_MIN/MAX и циклическое переключение Enable. Тоже собирает актуальные исходники
  `LCD_Menu/src/menu` с обновлёнными заголовками.
* Успешная проверка печатает строку `... passed.`. После правок меню достаточно перезапустить
  `check.cmd`: снимок заголовков обновится сам. Плата не нужна.

### 3.3. Эксперимент flash-bridge (доступ к U5 через JTAG ПЛИС)

Идея: временно загрузить в ПЛИС мост `altera_jtag_avalon_master` + `intel_generic_serial_flash_interface_top`
и через JTAG читать/писать конфигурационный флеш U5 TCL-скриптами. Рукописная часть —
`create.tcl`/`raw-create.tcl` (создание Qsys-систем), `Programmer.v`/`RawProgrammer.v` (верхний
уровень, все CTL и RST_N принудительно в нуле), проекты Quartus и сценарии
`read-id.tcl`, `raw-spi.tcl`, `program-rpd.tcl`, `raw-program.tcl`, `write-byte.tcl`,
`protection.tcl` и т. д.

Подробности, карта скриптов и две реализации моста — в
[`flash-bridge/README.md`](../firmware/fpga/HiPIMS-Generator/simulation/flash-bridge/README.md).

Порядок работы (из `simulation/flash-bridge`, Quartus 24.1):

1. Сгенерировать Qsys: `qsys-script --script=create.tcl` (или `raw-create.tcl`), затем
   `qsys-generate` — каталоги `flash_bridge/` и `raw_bridge/`, `*.qsys`, `*.sopcinfo` появятся
   заново.
2. Собрать `Programmer.qpf` (или `RawProgrammer.qpf`) и загрузить `.sof` в ПЛИС по JTAG через J7.
3. Запускать сценарии через `quartus_stp`/System Console; они работают с мастером JTAG и
   обращаются к U5 по шине AS. Оба скрипта записи делают резервную копию изменяемого региона в
   `flash-before.bin`: `program-rpd.tcl` всегда создаёт новый файл (`CREAT EXCL`, поэтому старую
   копию нужно убрать или переименовать), а `raw-program.tcl` создаёт копию сам вместе с
   файлом-меткой `flash-before.bin.meta` (JEDEC ID `ef4016`, уникальный ID микросхемы по 0x4Bh
   и размер региона). Готовая копия используется повторно только при совпадении метки с текущей
   микросхемой; иначе скрипт останавливается, так что дамп другой платы того же размера не
   подхватится.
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
