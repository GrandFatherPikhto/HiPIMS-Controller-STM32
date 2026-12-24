# Рабочий каталог simulation/

Язык: **Русский** | [English](simulation.md)

`firmware/fpga/HiPIMS-Generator/simulation/` — локальная песочница, в которой по частям
накапливались симуляция ПЛИС, эксперименты с флешем и логи. Это **не часть сборки проекта**:
ничего из `simulation/` не используется `Generator.qpf` или PlatformIO. Хостовые проверки меню
теперь лежат рядом с прошивкой, в `firmware/STM32F103C8T6/LCD_Menu/test/`. Каталог занимает около
1,8 ГБ, поэтому в git попадает только небольшой белый список.

## 1. Что в git, а что нет

* Родительский [`firmware/fpga/HiPIMS-Generator/.gitignore`](../firmware/fpga/HiPIMS-Generator/.gitignore)
  игнорирует файлы в `simulation/*`, но пропускает каталоги (`!simulation/*/`), чтобы git читал
  вложенный `.gitignore`.
* [`simulation/.gitignore`](../firmware/fpga/HiPIMS-Generator/simulation/.gitignore) устроен как
  белый список: `*` (игнорировать всё), `!*/` (заходить в каталоги), затем явные исключения
  тяжёлых/сгенерированных деревьев, затем `!путь/к/файлу` для нужных исходников.
* **Отслеживаются:** `simulation/.gitignore`; `flash-bridge/README.md`,
  рукописные TCL-сценарии, Verilog-обвязка `Programmer.v`/`RawProgrammer.v`, проекты
  `Programmer.qpf/.qsf/.sdc` и `RawProgrammer.qpf/.qsf`, `quartus.ini` в `flash-bridge/`;
  `watchdog/spi.opt`.
* **Не отслеживаются:** скачанный GHDL (`ghdl.tar.zst`, `zlib.tar.zst`, `ucrt64/`), `pio-core/`,
  копия старого проекта (`stm32-hp2/`), всё сгенерированное (`*_bridge/`, `*.qsys`,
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
* `python scripts/check_firmware.py rtl` анализирует весь RTL в порядке QSF и запускает оба
  тестбенча: `tb_generator_v099` и `tb_hp0_interlock` (последний проверяет точные выходы HP0 A/B
  по тактам, приоритет A, границу паузы 50 тактов и Leg A Off).
* Тестбенч рассчитан на VHDL-2008; в нём watchdog сокращён до 20 мс (в железе 1 с).
* `work-obj08.cf` создаётся в каталоге запуска и в git не попадает.
* `spi.vcd` можно открыть в GTKWave; содержимое `spi.opt` — это имена сигналов из
  `tb_generator_v099`, а не файл настроек GHDL.
* Результаты этого прогона не являются стендовыми испытаниями; они перечислены в
  [`hardware-tests_ru.md`](hardware-tests_ru.md), раздел «Симуляция и хостовые тесты».

### 3.2. Хостовые проверки меню (без платы)

Проверки больше не живут в `simulation/`: после перехода на нативное меню они лежат в
[`firmware/STM32F103C8T6/LCD_Menu/test/`](../firmware/STM32F103C8T6/LCD_Menu/test) и собираются из
исходников прошивки, без копий заголовков и обходов MSVC. Из корня репозитория все пять запускает
`python3 scripts/check_firmware.py host` (нужен C-компилятор `cc` или переменная `CC`); вручную
`cl` из Developer Command Prompt:

```bat
cl /std:c11 /W4 /Iinclude src/hipims_sync.c test/sync_host.c /Fe:sync_test.exe
sync_test.exe
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c test/menu_host.c /Fe:menu_test.exe
menu_test.exe test/menu_host.golden
menu_test.exe --fields test/menu_host.fields
cl /std:c11 /W4 /Iinclude src/hipims_menu.c src/hipims_menu_glue.c src/hipims_sync.c test/menu_sync_host.c /Fe:menu_sync_test.exe
menu_sync_test.exe
```

* `test/sync_host.c` — возврат из Off, On и Test, обрыв связи, отказ записи каждого адреса
  2..48, старая прошивка ПЛИС (прежний образ SPI v3 на 46 параметров отклоняется до регистра 48,
  текущая ПЛИС на 47 параметров принимается, старая последовательность STM32 не проходит на
  текущей ПЛИС), разделение watchdog и перезагрузки, порча кэша задержек перед сбросом аварии и
  повторным выбором режима.
* `test/menu_host.c` — меню с подменёнными flash, синхронизацией, авариями, SPI и LCD.
  Транскрипт (обе строки LCD и журнал storage/sync) сверяется с `test/menu_host.golden` (221
  строка), таблица пунктов — с `test/menu_host.fields` (адреса, диапазоны, шаги, выбор). Покрытие
  прежних `lcd-menu-nav`, `lcd-enable-test` и `menucraft-review` перенесено сюда: границы списков,
  крайние шаги `−128/127`, загрузка сохранённого Enable, отказ переключения, смещение периода,
  ограничение задержек с двух сторон, неизменность flash без поворота, строки `!OVER` / `-!OVER`.
* `test/menu_sync_host.c` — меню, связка и автомат синхронизации вместе: появление и снятие `D!`,
  отказ On при одной и двух недопустимых задержках, ручной запуск после исправления, остановка в
  Off без нового ENABLE=1 при сбросе из Errors с испорченным кэшем. Прежняя ПЛИС SPI v3 на 46
  параметров отклоняется до любого запуска. Также проверяются расхождение
  кэша меню с `storage_get` при прямом переходе и на уже открытом экране, подтверждение без поворота
  без записи устаревшего значения, ошибка во время правки (нетронутый черновик обновляется,
  изменённый сохраняется), порча кэша перед первым поворотом без `draw()`/`tick()`, две испорченные
  задержки при уже выставленном `D!` и ручной запуск; заглушка `storage_set` считает реальные
  изменения данных. Отдельный проход сверяет все 47 пунктов-регистров (Period, CH7/CH8, старый
  невалидный Enable, подтверждение без поворота) и пути ширины/CH8 на LCD.
* `test/uart_host.c` — разбор и команды USART: CRC с разбиениями и затиранием стека, битые и
  неполные кадры, длины команд до побочных действий, границы всех 47 регистров, резерв TX-кадра,
  отладочный текст в том же кольце и счётчики потерь.
* `test/uart_sync_host.c` — настоящие USART, меню, связка и sync вместе: RESET с лишним байтом не
  перезапускает On, валидный RESET перезапускает, SET ширины доходит до LCD и переживает
  подтверждение без поворота, CH8 синхронизируется, а прежняя ПЛИС на 46 параметров отклоняется
  до любого запуска.
* Плата не нужна. Строка `PASS: ...` означает успех; подробности — в разделе «Проверка без платы»
  [`firmware-stm32-menu_ru.md`](firmware-stm32-menu_ru.md).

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

* `stm32-hp2/` — снимок отдельного PlatformIO-проекта прошивки HP2 (не собирается из этого
  репозитория; старый сгенерированный слой меню в нём не используется).
* `stm32-boot-failure/`, `jic-v099/`, `firmware-doc-check/` — сохранённые свидетельства отладки
  (логи, дампы, тестовые `.jic`). Для сборки они не нужны.

## 4. Что можно удалять

Каталог целиком можно удалить или пересоздать: сборка проекта и хостовые тесты от него не
зависят. Сохранять имеет смысл отслеживаемый белый список (скрипты и Verilog) — он и хранится в
git. Скачанные GHDL и PlatformIO-кэш восстанавливаются заново.
