# Прошивка HiPIMS Controller v099

Контроллер состоит из STM32F103C8T6 и FPGA Cyclone 10 LP 10CL006YE144C8G. STM32 прошивается через **J3 (SWD)**, FPGA и её конфигурационная флешка U5 — через **J7 (JTAG)**. На проверенной плате U5 — Winbond W25Q32JVSSIQ, 4 МиБ. Команды ниже запускай из корня этого репозитория в PowerShell.

## STM32 через CMSIS-DAP

Подключи DAP к J3 при снятом питании платы. Контакты J3: **2 — SWDIO, 3 — SWCLK, 4 — NRST, 5 — GND**. Контакт 1 (+3,3 В) нужен только для подтверждённого входа VTref отладчика. Питай плату штатными 5 В через J1. Для загрузки приложения из flash оставь перемычку BOOT0 (J2) снятой.

Открой [LCD_Menu](../LCD_Menu) в PlatformIO и выполни **Build & Upload** для окружения **bluepill_f103c8**. Либо запусти:

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe" run -d LCD_Menu -e bluepill_f103c8 -t upload
```

OpenOCD должен вывести `Verified OK` и `Resetting Target`. После сброса проверь, что появилось меню и работает энкодер. У пункта `Enable` три значения: `Off`, `On`, `Test`. Подтверди выбор долгим нажатием энкодера. Режим `Test` предназначен для проверки сигналов с отсоединёнными драйверами.

## FPGA через USB-Blaster

Подключи USB-Blaster к J7 и включи питание платы. Дальше команды используют Quartus Prime Standard 24.1. Если он установлен в другое место, поменяй путь. Узнать имя кабеля можно через `jtagconfig`.

```powershell
$quartusBin = 'C:\altera\24.1std\quartus\bin64'
& "$quartusBin\jtagconfig.exe"
```

В цепочке ожидается одна FPGA. Имя кабеля в проверенной конфигурации — `USB-Blaster [USB-0]`.

### Временно загрузить FPGA из .sof

После изменений RTL сначала собери проект:

```powershell
& "$quartusBin\quartus_sh.exe" --flow compile Generator
```

Загрузи [Generator.sof](../output_files/Generator.sof) напрямую по JTAG. Образ в SRAM FPGA сохраняется до отключения питания или новой конфигурации.

```powershell
& "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG -o 'p;output_files/Generator.sof@1'
```

### Записать U5 для запуска при включении питания

Для установленной **W25Q32JVSSIQ** используй [Generator-v099-EPCQ32A.jic](../output_files/Generator-v099-EPCQ32A.jic). После сборки нового `.sof` пересоздай `.jic`. Настройка в локальном `quartus.ini` отключает проверку ID, которую FPGA делает при загрузке с флеша.

```powershell
$sof = (Resolve-Path 'output_files/Generator.sof').Path
$jic = Join-Path (Resolve-Path 'output_files').Path 'Generator-v099-EPCQ32A.jic'
$convertDir = (New-Item -ItemType Directory -Force 'output_files/jic-convert').FullName
Set-Content (Join-Path $convertDir 'quartus.ini') 'PGMIO_IGNORE_EPCS_ID_CHECK=1' -Encoding ascii

Push-Location $convertDir
try {
    & "$quartusBin\quartus_cpf.exe" -c -d EPCQ32A -s 10CL006YE144 -m ASx1 $sof $jic
    if ($LASTEXITCODE -ne 0) { throw 'Quartus не создал JIC' }
} finally {
    Pop-Location
}
```

Запиши флеш и проверь CRC:

```powershell
& "$quartusBin\quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m JTAG -o 'ipv;output_files/Generator-v099-EPCQ32A.jic@1'
```

Проверенный лог содержит `silicon ID is 0x16`, `Programming device(s)`, `Performing CRC verification` и `Successfully performed operation(s)`. Затем выключи и снова включи питание. Проверь ответ FPGA по SPI до любой новой загрузки по JTAG. Если ответ есть, FPGA стартовала из U5.

### Если Quartus выдаёт Failed

- **209031, expected 2 device(s) but found 1.** В GUI оставь один экземпляр FPGA с вложенной строкой `.jic`. Отдельная строка `Generator.sof` добавляет лишнее устройство в цепочку. На вложенной строке флеша отметь **Program/Configure** и **Verify**.
- **209025, Can't recognize silicon ID.** Сверь маркировку U5 и профиль образа. Проверь **+3,3 В на выводе 8 U5** и пайку **R26** в фильтре её питания. Отключение проверки ID при конфигурации FPGA само по себе не отключает проверку в Quartus Programmer.
