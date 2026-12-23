# flash-bridge — доступ к флешу U5 через JTAG ПЛИС

Исследовательский стенд: временно загрузить в ПЛИС мост JTAG → SPI и читать/писать
конфигурационный флеш U5 (Winbond W25Q32JV, JEDEC `ef4016`, 4 МиБ) скриптами через
Quartus System Console / `quartus_stp`. Использовался, когда штатный Quartus Programmer
не брал Winbond под профиль EPCQ; сейчас штатный путь — [`docs/firmware-build_ru.md`](../../../../../docs/firmware-build_ru.md),
раздел 5 (`.jic` под EPCQ32A, `PGMIO_IGNORE_EPCS_ID_CHECK=1`, `quartus_pgm ... ipv`).

> **Только для отдельной платы контроллера.** Отсоедините J10/J11, обесточьте силовую часть
> и не подключайте драйверы. Верхние уровни `Programmer.v` и `RawProgrammer.v` принудительно
> держат все CTL и RST_N в нуле, но это не защита, а просто безопасное состояние выходов.

## Две реализации

| | `Programmer` / `RawProgrammer` |
| --- | --- |
| Qsys-система | `flash_bridge` (`create.tcl`): `altera_jtag_avalon_master` + `intel_generic_serial_flash_interface_top` |
| | `raw_bridge` (`raw-create.tcl`): только `altera_jtag_avalon_master` с экспортированным Avalon-мастером `avm` |
| Верхний уровень | `Programmer.v` — мост без своей логики; команды SPI идут в CSR generic-IP |
| | `RawProgrammer.v` — собственный бит-бэнг SPI (FSM) + буфер 512 байт на Avalon-мастере |
| Проект Quartus | `Programmer.qpf`, `RawProgrammer.qpf` (устройство `10CL006YE144C8G`, `CLK50` = PIN_22) |
| Скрипты | `program-rpd.tcl`, `run-program.tcl`, `read-id.tcl`, `raw-debug.tcl`, `raw-test.tcl`, `raw-spi.tcl` (библиотека) |
| | `raw-program.tcl`, `raw-spi.tcl`, `raw-test.tcl`, `raw-debug.tcl`, `diagnose.tcl`, `write-test.tcl`, `write-byte.tcl`, `write-retry.tcl`, `protection.tcl`, `burst-test.tcl` |

Общее для обоих: адресация через `get_service_paths master` → `claim_service master ... flash`
(или `raw_spi`), `close_service master $m` в `finally`.

## Порядок работы

Из этого каталога, Quartus 24.1:

1. Сгенерировать Qsys и собрать проект (каталоги `flash_bridge/`, `raw_bridge/`, `*.qsys`,
   `*.sopcinfo` и `.sof` — генерируются заново, в git не входят):

   ```text
   qsys-script --script=create.tcl
   qsys-generate flash_bridge.qsys
   quartus_sh --flow compile Programmer

   qsys-script --script=raw-create.tcl
   qsys-generate raw_bridge.qsys
   quartus_sh --flow compile RawProgrammer
   ```

2. Загрузить `.sof` соответствующего проекта в ПЛИС по JTAG через J7 (`quartus_pgm`).
3. Запускать сценарии через System Console или `quartus_stp -t <script>.tcl`.

Проверки перед записью: `read-id.tcl` (JEDEC через generic-IP), `raw-debug.tcl` /
`raw-test.tcl` (raw SPI: ID и пробная запись 8 байт), `protection.tcl` (SR1/SR2/SR3/LOCK —
убедиться, что защита от записи выключена), `diagnose.tcl`, `burst-test.tcl` (стабильность
чтения), `write-test.tcl`, `write-byte.tcl`, `write-retry.tcl` (поведение WEL/записи).

Идентификаторы Winbond: **W25Q32 = `ef4016` (4 МиБ)**, W25Q16 = `ef4015` (2 МиБ). `identify`
в `raw-spi.tcl` проверяет `ef4016` и отвергает чужую микросхему; `program-rpd.tcl` сравнивает
ID с переданным аргументом (`1640ef` в виде, который отдаёт generic-IP, — это те же байты
`ef 40 16` в обратном порядке).

## Запись образа

* **Через generic-IP:** `program-rpd.tcl` (или `run-program.tcl` с параметрами по умолчанию
  `v099-generic.rpd 1640ef 4194304`). Требуется файл `.rpd` (генерируется `quartus_cpf`,
  см. `docs/firmware-build_ru.md`). Перед записью скрипт **всегда создаёт** `flash-before.bin`
  в текущем каталоге (`CREAT EXCL`): если файл уже есть, запуск остановится — уберите или
  переименуйте старую резервную копию. После записи проверяет обратно каждый сектор и печатает
  `FLASH_VERIFY_OK`.
* **Через raw-SPI:** `raw-program.tcl` берёт `v099-generic.rpd` из текущего каталога. Если
  `flash-before.bin` нет, скрипт **сам читает регион и создаёт резервную копию** вместе с
  файлом-меткой `flash-before.bin.meta` (`jedec=… uid=… size=…`: JEDEC ID, уникальный ID
  микросхемы по команде `4Bh`, размер региона). Повторно копия используется только если метка
  совпадает с текущей микросхемой: так после прерванной записи можно продолжить, но дамп другой
  платы того же размера не будет подхвачен — скрипт остановится с ошибкой, и старую копию нужно
  убрать вручную. Дальше стирает только те сектора, где нужно, пишет по страницам с проверкой
  каждой страницы и сектора, в конце печатает `FLASH_VERIFY_OK`.

После записи выключите и включите питание и проверьте, что ПЛИС отвечает по SPI (см.
`docs/firmware-build_ru.md`, раздел 5).

## Логи и результаты

Рядом лежат `*.log`, `*.bin`, `v099-generic.pof/.rpd`, `*.qsys`, `*.sopcinfo` — результаты
экспериментов и сгенерированные файлы; в git они не входят (см. `simulation/.gitignore`).
Отслеживаются только рукописные скрипты, `*.v`, проекты `*.qpf/.qsf/.sdc`, `quartus.ini` и
этот файл.
