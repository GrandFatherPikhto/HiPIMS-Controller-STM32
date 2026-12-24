# Сборка и прошивка (STM32 и ПЛИС)

Язык: **Русский** | [English](firmware-build.md)

Единое руководство по сборке и загрузке прошивок HiPIMS-контроллера v099. Команды PowerShell
выполняются из корня репозитория, если не сказано иное.

> **Стендовая безопасность.** Прошивки и диагностические проекты не являются частью контура
> силовой защиты. На время стендовых работ отключите силовые модули и отсоедините кабели J10/J11
> (и при необходимости J8/J9). Режим `Test` и тестовые сборки ПЛИС допустимы только на отдельной
> плате контроллера с отсоединёнными драйверами.

**Прошивки ПЛИС и STM32 должны соответствовать друг другу.** Текущая пара реализует SPI v3
(см. [`firmware-fpga_ru.md`](firmware-fpga_ru.md), раздел 5). Прошивка STM32 старой версии с новой
ПЛИС (и наоборот) работать не будет. Одного «SPI v3» недостаточно: регистр 48 (Leg A enable)
добавил 47-й параметр после первого образа SPI v3.

| Образ ПЛИС | Параметров | Регистр 48 | С текущей прошивкой STM32 |
| --- | --- | --- | --- |
| Текущий `Generator-v099-SPIv3-EPCQ32A.jic`, собранный из этого RTL | 47 (2..48) | Leg A enable | Принят: `CONFIG_VALID` = 0 после 2..47, 1 после 48 |
| Прежний SPI v3 `.jic`, собранный до Leg A enable | 46 (2..47) | ACK, игнорируется | Отклонён: `ready = 0`, On/Test запрещены, `ENABLE = 1` не отправляется |
| Образ до SPI v3 | — | — | Отклонён проверкой сигнатуры BOOT_INFO |

Проверка совместимости использует отдельный опрос `STATUS` после параметров 2..47 до записи
регистра 48; протокол, формат flash, адреса регистров и политика восстановления Test не
меняются. Старая прошивка STM32 с текущей ПЛИС тоже не проходит свою проверку `CONFIG_VALID`
после 2..47 и запуститься не может.

## 1. Что нужно

* PlatformIO, окружение `bluepill_f103c8` (проект `firmware/STM32F103C8T6/LCD_Menu`).
* Quartus Prime Standard 24.1 (ниже путь `C:\altera\24.1std\quartus\bin64`; если установлено в
  другое место, поправьте переменную `$quartusBin`).
* USB-Blaster к J7 (JTAG ПЛИС), CMSIS-DAP или ST-Link к J3 (SWD STM32).
* Сгенерированные файлы (`output_files/Generator.sof`, `.jic`, `db/` и т. п.) в репозиторий не
  входят — их нужно собрать самому, см. раздел 2.

## 2. Сборка из нуля

ПЛИС (из каталога проекта Quartus):

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_sh.exe" --flow compile Generator
} finally {
    Pop-Location
}
```

Результат — `firmware/fpga/HiPIMS-Generator/output_files/Generator.sof`. Устройство
`10CL006YE144C8G`, назначение выводов в `Generator.qsf`, ограничения в `Generator.sdc`.

STM32 (сборка без загрузки):

```powershell
pio run -d firmware/STM32F103C8T6/LCD_Menu -e bluepill_f103c8
```

Если `pio` не в `PATH`, используется полный путь:
`& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe" run -d ... -e bluepill_f103c8`.

## 3. STM32: загрузка через SWD (J3)

Подключите программатор к J3 при снятом питании платы, затем подайте питание +5 В на J1 штатным
способом.

| J3 | Цепь |
| --- | --- |
| 1 | +3V3 |
| 2 | SWDIO (PA13) |
| 3 | SWCLK (PA14) |
| 4 | NRST |
| 5 | GND |

* NRST выведен на разъём, поэтому возможен `connect under reset`, даже если прошивка отключила SWD.
* Если плата питается сама, вывод 3.3 В программатора к J3.1 не подключайте (у клонов ST-Link это
  выход). Достаточно GND, SWDIO, SWCLK, NRST.
* Перемычка BOOT0 (J2) снята — запуск из flash.

Загрузка (в окружении задан `upload_protocol = cmsis-dap`):

```powershell
pio run -d firmware/STM32F103C8T6/LCD_Menu -e bluepill_f103c8 -t upload
```

Для ST-Link/другого щупа поменяйте `upload_protocol`/`upload_port` в `platformio.ini` или
запустите OpenOCD/ST-LINK_CLI напрямую. После записи OpenOCD должен вывести `Verified OK` и
`Resetting Target`. После сброса на LCD появляется меню, работает энкодер.

**Настройки во flash STM32 сохраняются при прошивке через SWD.** Журнал настроек занимает
последнюю 1 КБ страницу (`0x0800FC00`), обычная загрузка её не трогает — это проверено на стенде
v3. Полное стирание чипа (mass erase) настройки удалит. После снятия питания параметры
восстанавливаются из flash, а режим `Enable` всегда сбрасывается в `Off` (см.
[`firmware-stm32-menu_ru.md`](firmware-stm32-menu_ru.md), раздел 7).

Проверка после записи:

1. На LCD — меню, строка `Enable` со значениями `Off / On / Test`; подтверждение выбора — долгое
   нажатие энкодера.
2. Покрутите энкодер: пункты листаются, значения правятся, длинное нажатие подтверждает правку
   или возвращает на уровень вверх.
3. `Test` включайте только с отсоединёнными J10/J11.

Запасной путь — **системный загрузчик по UART, разъём J4** (1 GND, 2 TX, 3 GND, 4 RX; линии через
330 Ω): перемычка J2 установлена (BOOT0 = VDD), BOOT1 (PB2) подтянут к GND, перемычка J2 снята —
старт из flash. USART1: 115200 8N1. Номер COM-порта зависит от ПК (смотрите в Диспетчере устройств).

## 4. ПЛИС: временная загрузка .sof по JTAG (без флеша)

Разъём **J7**, распиновка USB-Blaster: 1 TCK, 2 GND, 3 TDO, 4 VCC (+3V3), 5 TMS, 9 TDI, 10 GND
(6–8 не подключены). Загрузка идёт в SRAM ПЛИС: флеш U5 не участвует, конфигурация теряется при
снятии питания или новой загрузке. **J7 не путать с J3**: туда подключается программатор STM32
(SWD), а не USB-Blaster.

Узнать имя кабеля:

```powershell
& "$quartusBin\jtagconfig.exe"
```

В цепочке ожидается одна ПЛИС; имя кабеля в проверенной конфигурации — `USB-Blaster [USB-0]`.
Загрузка:

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'p;output_files/Generator.sof@1'
} finally {
    Pop-Location
}
```

TCK подтянут к GND 4.7 кОм (R15); Intel рекомендует 1 кОм — если JTAG сбоит на длинном кабеле,
замените R15 на 1 кОм.

После загрузки STM32 заметит перезагрузку ПЛИС: в заголовке пункта `Errors` увеличится счётчик `R`,
режим `On` сбросится в `Off` до новой команды оператора (см.
[`firmware-stm32-menu_ru.md`](firmware-stm32-menu_ru.md), раздел 7).

## 5. ПЛИС: запись U5 для загрузки при включении питания

Схема конфигурации — **AS ×1, стандартный POR, 3.3 В**: MSEL[2:0] = 010 (MSEL1 на VCCA, MSEL0 и
MSEL2 на GND), nCE на GND, nCONFIG/nSTATUS/CONF_DONE подтянуты 10 кОм к +3V3_VCCIO, шина AS
напрямую к U5, WP и HOLD флеша в «1».

**Флеш — Winbond, а не Intel EPCS/EPCQ.** Существенно:

* **Сверьте установленную микросхему.** В схеме указана W25Q128JVS (16 МиБ), но на проверенной
  плате стоит **W25Q32JVSSIQ** (Quartus silicon ID `0x16`, JEDEC `ef4016`, 4 МиБ). Для неё
  используется профиль **EPCQ32A** и
  режим **ASx1**. Профиль EPCQ128A относится только к варианту на 16 МиБ и на этой плате не
  проверен.
* **Отключение проверки ID при загрузке ПЛИС обязательно.** В GUI: File → Convert Programming
  Files → **Advanced…** → **Disable EPCS/EPCQ ID check**. Галка записывается в сам файл и
  отключает проверку ID, которую ПЛИС делает при загрузке с флеша; без неё Cyclone может не
  загрузиться с W25Q даже при верных данных. Для `quartus_cpf` то же самое задаётся строкой
  `PGMIO_IGNORE_EPCS_ID_CHECK=1` в локальном `quartus.ini` (см. команды ниже).
* **Programmer проверяет ID сам.** Отключение проверки при загрузке ПЛИС не отключает проверку ID,
  которую делает Quartus Programmer при записи. Для проверенной платы ожидается `silicon ID is
  0x16`.

Генерация `.jic` (PowerShell, из корня репозитория):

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
        if ($LASTEXITCODE -ne 0) { throw 'Quartus не создал JIC' }
    } finally {
        Pop-Location
    }
} finally {
    Pop-Location
}
```

Актуальный образ SPI v3 — `Generator-v099-SPIv3-EPCQ32A.jic`, собранный из текущего RTL
(`NUM_REGS = 49`, 47 параметров 2..48, включая Leg A enable). `.jic` с прежним именем (без
`SPIv3`) относится к предыдущей версии прошивки, а SPI v3 `.jic`, собранный до регистра 48,
содержит только 46 параметров и отклоняется текущей прошивкой STM32. Одно имя файла не
доказывает совместимость; после изменений RTL `.jic` нужно пересоздать из нового `.sof`.

Запись флеша и проверка CRC:

```powershell
Push-Location firmware/fpga/HiPIMS-Generator
try {
    & "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG `
        -o 'ipv;output_files/Generator-v099-SPIv3-EPCQ32A.jic@1'
} finally {
    Pop-Location
}
```

В логе проверенной записи должны быть строки `silicon ID is 0x16`, `Programming device(s)`,
`Performing CRC verification` и `Successfully performed operation(s)`.

Проверка после снятия питания:

1. Выключите и снова включите питание платы.
2. Убедитесь, что CONF_DONE поднялся, а ПЛИС отвечает по SPI **до** любой новой загрузки по JTAG:
   с прошивкой STM32 v3 в пункте `Errors` не должно быть символа `!` (синхронизация установлена).
3. Счётчик `R` после включения питания не должен расти от каждой загрузки; режим — `Off`.
4. Настройки периода и каналов, сохранённые ранее, должны остаться на месте.

Если ПЛИС не сконфигурировалась после включения: сверьте профиль `.jic` с маркировкой U5, проверьте
+3,3 В на выводе 8 U5 и пайку R26 (2.2 Ом в цепи питания флеша).

### Если Quartus Programmer выдаёт Failed

* **209031, expected 2 device(s) but found 1.** В GUI оставьте один экземпляр ПЛИС с вложенной
  строкой `.jic` (отдельная строка `Generator.sof` добавляет лишнее устройство в цепочку). На
  вложенной строке флеша отметьте **Program/Configure** и **Verify**.
* **209025, Can't recognize silicon ID.** Сверьте маркировку U5 и профиль образа (`EPCQ32A` для
  W25Q32JV). Проверьте +3,3 В на выводе 8 U5 и пайку R26.

## 6. Запасной путь: запись U5 внешним программатором (клипса)

Если Quartus Programmer не берёт флеш, U5 пишется внешним SPI-программатором.

* **Клипса SOIC-8 208 mil** прямо на U5 (корпус 5.3 мм).
* **ПЛИС держите в сбросе:** CL_NCONFIG в «0» на всё время записи, тогда ПЛИС не выходит на шину
  AS. Отдельной площадки сейчас нет — только подтяжка R22; при доработке платы стоит добавить
  площадку CL_NCONFIG рядом с GND. (Поведение шины AS при nCONFIG = 0 и nCE = GND — сверить с
  Cyclone 10 LP Handbook, раздел AS-программирования.)
* **Питание — от платы**, VCC программатора не подключайте: иначе через R26 (2.2 Ом) он кормит
  всю шину +3V3 вместе с ПЛИС.
* **Логика программатора — 3.3 В.** Дешёвый CH341A «из коробки» даёт 5 В на SPI — нужна доработка
  на 3.3 В или другой программатор (FT2232H, Raspberry Pi, Bus Pirate).
* **Файл — `.rpd`**, а не `.jic`: Convert Programming Files, профиль установленной U5 (EPCQ32A),
  Active Serial, с галкой Disable EPCS/EPCQ ID check. Писать с адреса 0 (flashrom, ch341prog).
  В `.rpd` биты уже в порядке AS.
* После записи отпустите CL_NCONFIG или передёрните питание → CONF_DONE должен подняться.

## 7. Диагностика ПЛИС на стенде

Проекты проверки (pin test, diag, probe, monitor) и порядок их запуска описаны в
[`fpga-diagnostics_ru.md`](fpga-diagnostics_ru.md).
