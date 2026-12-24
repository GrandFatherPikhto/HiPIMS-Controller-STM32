# ПК · GUI и USART-протокол

[Начало](README.md) · [Карта](map.md) · [Данные](structures.md) · [Правила](contracts.md)

ПК-часть живёт в [`scripts/`](../../scripts/README.md): библиотека обмена
[`scripts/hipims/`](../../scripts/hipims) и PyQt6-окно
[`scripts/gui/`](../../scripts/gui). Она управляет тем же STM32 по USART1
(PA9/PA10, 115200 8N1), что и LCD-меню, через бинарный протокол поверх
[`hipims_uart.c`](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c).
Руководство по GUI — в [`gui_ru.md`](../gui_ru.md) ([English](../gui.md)),
полное описание протокола — в
[`uart-protocol_ru.md`](../uart-protocol_ru.md)
([English](../uart-protocol.md)). Протокол не обходит правила запуска: запись
задержки идёт через
[`hipims_sync_precommit_check()`](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L226),
затем `storage_set` и `hipims_sync_update`; `On`/`Test` — только явной командой.

## Как запустить

```sh
cd scripts
python -m venv .venv
.venv/Scripts/python -m pip install -U pip
.venv/Scripts/python -m pip install -e ".[gui]"
.venv/Scripts/python -m gui
```

В Linux/macOS путь к интерпретатору `.venv/bin/python`. Зависимости —
[`scripts/pyproject.toml`](../../scripts/pyproject.toml): `pyserial`, `tomlkit`,
опционально группа `gui` с `PyQt6`. Виртуальное окружение и кэш Python
игнорируются [`scripts/.gitignore`](../../scripts/.gitignore).

Для обычного запуска не задавай `QT_QPA_PLATFORM`: Qt сама выберет `windows`
или `xcb`. Если переменная осталась от тестов, задавай её в cmd в кавычках
(`set "QT_QPA_PLATFORM=offscreen"`): без кавычек в значение попадает пробел, и
Qt падает с «no Qt platform plugin could be initialized». `python -m gui`
нормализует пробелы и сбрасывает недоступную в Windows платформу
([`sanitize_qt_platform()`](../../scripts/gui/__main__.py#L11)).

## Путь ПК → STM32 → FPGA

1. [`MainWindow`](../../scripts/gui/main_window.py#L58) выбирает порт (`AUTO`,
   `SIM` или COM-порт); по «Подключить» фоновый
   [`LinkWorker`](../../scripts/gui/worker.py#L27) создаёт
   [`HipimsLink`](../../scripts/hipims/link.py#L37) либо
   [`LoopbackLink`](../../scripts/hipims/sim.py#L153) с
   [`SimHipims`](../../scripts/hipims/sim.py#L46). Окно считается
   подключённым только после успешного `GET`.
2. [`autodetect_port()`](../../scripts/hipims/link.py#L184) перебирает USB
   COM-порты (`vid` задан), шлёт `PING` и ждёт CRC-валидный `OK(PING)`; старые
   виртуальные/Bluetooth-порты не открываются. Кнопка «Порты» обновляет список.
3. Кадры собирает [`build_frame()`](../../scripts/hipims/protocol.py#L108) и
   разбирает [`FrameParser`](../../scripts/hipims/protocol.py#115); `SET`
   упаковывает [`pack_set()`](../../scripts/hipims/protocol.py#164).
4. На STM32 [`main.c`](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L41)
   вызывает [`hipims_uart_init()`](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L418),
   а в каждой итерации после энкодера/меню/опроса FPGA —
   [`hipims_uart_tick()`](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L434).
   Байты принимает и отдаёт прерывание [`USART1_IRQHandler`](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L383)
   (RXNE/TXE, ORE/FE/NE сбрасываются и учитываются) через кольцевые буферы
   RX/TX, поэтому 10-мс пауза цикла и SPI-серии их не теряют; в основном цикле
   остаётся разбор ограниченного числа байт из RX-кольца, чтобы не задерживать
   энкодер и SPI-опрос FPGA. Кадр и отладочный текст резервируют место в
   TX-кольце целиком; отладка больше не пишет в `DR` напрямую.
5. `GET`/`SET`/`MODE`/`RESET` вызывают существующие `storage_*` и `hipims_sync_*`;
   новую логику запуска/остановки протокол не вводит. `MODE 1/2` при
   недопустимых задержках или потере связи возвращает фактический `Off`.

## Кадр и команды

```
[0xAA][type][payload length][payload ...][CRC16 lo][CRC16 hi]
```

CRC16-CCITT (poly `0x1021`, init `0xFFFF`, отражённый) по `type`, `length`,
`payload`. Кадр с неверной CRC отбрасывается, парсер синхронизируется по
следующему `0xAA`; CRC хранится в состоянии парсера, обрывок кадра
сбрасывается после двух холостых тиков. Длины команд проверяются до побочных
эффектов: PING/GET/RESET/STATUS — 0 байт, MODE — 1, SET — 5; иначе `ERR FORMAT`.

| Тип | Код | Payload | Ответ |
| --- | ---: | --- | --- |
| PING | 0x01 | пусто | OK |
| GET | 0x02 | пусто | DATA |
| SET | 0x03 | `addr u8`, `value s32 LE` | OK / ERR |
| MODE | 0x04 | `mode u8` (0 Off, 1 On, 2 Test) | STATE |
| RESET | 0x05 | пусто | STATE |
| STATUS | 0x06 | пусто | STATE |

Ответы: OK 0x80 (`type`), ERR 0x81 (`type`, код: 1 FORMAT, 2 RANGE,
3 UNKNOWN), DATA 0x82 (статус-заголовок + 47 значений регистров 2..48 по
`s32 LE`), STATE 0x83 (статус-заголовок).

Статус-заголовок (13 байт): `mode`, `ready`, `settings_ok`, `fault_a`,
`fault_b` (по байту), затем `u16 LE`: `tx_failures`, `nack_count`, `reboots`,
`losses`. Его разбирает
[`parse_state()`](../../scripts/hipims/protocol.py#L173), снимок регистров —
[`parse_data()`](../../scripts/hipims/protocol.py#L192).

`SET` принимает только адреса 2..48 и проверяет диапазон всех 47 регистров
общей [`hipims_spi_value_valid()`](../../firmware/STM32F103C8T6/LCD_Menu/include/hipims_spi.h#L70)
(на ПК — [`value_valid()`](../../scripts/hipims/protocol.py#L75)):
Enable 0/1, задержки −25 000…8 363 607, ширины/период/длительность
0…8 388 607, HP0 Period raw 0…8 338 607, Deadtime 0…100; иначе `ERR RANGE` без
записи. Адреса 0/1 (режим) меняются только через `MODE`.

На ПК [`HipimsLink`](../../scripts/hipims/link.py#L37) сбрасывает парсер и
входной буфер перед каждым запросом, сверяет тип ответа и повтор типа команды
для `OK`/`ERR`, игнорирует чужие/устаревшие кадры, не повторяет `MODE`/`RESET`
автоматически, а при тайм-ауте или ошибке порта помечает связь как
десинхронизированную.

## Окно GUI

- Окно разбито на вкладки (`QTabWidget`): «Общие настройки» (Period (общий) для
  всех каналов), «HP0 · катод (J10)» (Leg A enable/width и Leg B
  enable/delay/width), «HP1 · подложка (J11)» (Leg A/B — комплементарная пара
  с общими enable/period/delay/duration/deadtime), «Каналы CH0…CH11» (таблица
  с вертикальными заголовками, enable/delay/width) и «Сигналы за период». У
  подложки (HP1) две половины моста A и B, но ПЛИС формирует их
  комплементарно из одного набора регистров, поэтому в HP1 общие поля пары и
  подпись «Leg A / Leg B — комплементарная пара, общие параметры». Leg A
  включается полем «Leg A enable» (регистр 48, по умолчанию On); Off разрешает
  прогоны без катода и снимает запрос Leg A в interlock (Leg B работает), а
  расчётный выход `HP0 A` остаётся в нуле. Кнопка «Применить», строка статуса и
  журнал остаются под вкладками, активная вкладка хранится в `QSettings`
  (`ui/tab_index`) и
  восстанавливается при старте. Время вводится в микросекундах с привязкой к
  такту 50 МГц (0,02 мкс), Deadtime — в наносекундах с шагом 20 нс и суффиксом
  « нс»; Period показывается полным и при записи вычитает 50 000. Каталог
  полей — [`fields.py`](../../scripts/gui/fields.py), виджеты —
  [`widgets.py`](../../scripts/gui/widgets.py).
- Плашка «Сигналы за период» в стиле логического анализатора (Kingst):
  [`TimingStrip`](../../scripts/gui/timing_strip.py#L68) рисует видимый участок
  периода слева направо со знаковой линейкой в микросекундах и только включёнными
  сигналами из строк `HP0 A`, `HP0 B`, `Подложка A`, `Подложка B`, `CH0…CH11` (если не
  включён ни один — сообщение «Нет включённых сигналов»). Цвета по умолчанию —
  палитра Kingst по порядку строк; цвет и толщина линии задаются для всех 16
  сигналов в диалоге «Вид сигналов…»
  ([`SignalStyleDialog`](../../scripts/gui/signal_style_dialog.py#L29)) и
  сохраняются в `QSettings` (`ui/signal_styles`, геометрия диалога —
  `ui/style_dialog_geometry`). Плашка растягивается по
  вертикали вместе с окном: строки и размах логических уровней
  пересчитываются по доступной высоте
  ([`_row_metrics()`](../../scripts/gui/timing_strip.py#L85)). Каждый сигнал —
  непрерывная логическая линия:
  низкий уровень по всей ширине окна, высокий — импульсами с фронтами, как в
  Kingst. Нуль шкалы времени — старт плеча A (катода) на `MARGIN_PRE` = 25 000
  тактов (500 мкс) внутри полного периода; влево время отрицательное, поэтому
  полный период 10 мс показывает −500…+9500 мкс (1 мс → −500…+500 мкс). Это
  аппаратный запас ПЛИС, а не поле формы: задержки Leg B, анода и каналов
  отсчитываются от старта плеча A (например, Leg B Delay 200 мкс начинается в
  +200 мкс, абсолютный такт 35 000).
  Геометрия без Qt —
  [`build_timeline()`](../../scripts/hipims/timing.py#L474): полный период =
  raw + 50 000, старт плеча A = 25 000, отрицательные задержки и выход за
  период обрезаются, выключенные каналы остаются в геометрии, но скрыты на
  плашке (Leg A Off скрывает `HP0 A`),
  плотная ШИМ показывается
  полосой, недопустимый период показывает сообщение. Плечи подложки A/B считаются
  в [`_anode_legs()`](../../scripts/hipims/timing.py#L319): комплементарная
  ШИМ-пачка, пауза 15 тактов + `REG_ANODE_DEADTIME`, приоритет A. HP0 A/B
  считаются в [`_hp0_legs()`](../../scripts/hipims/timing.py#L386) как расчётная
  модель `pulse_channel` + `leg_interlock`: конвейер два такта, приоритет A при
  перекрытии и пауза 50 тактов (1 мкс); это модель RTL, а не измерение, и она
  проверена потактово в GHDL
  ([`tb_hp0_interlock.vhd`](../../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd)).
  Плашка идёт за черновиком формы в реальном времени, включая загруженный TOML.
  Вертикальный курсор ходит за мышкой внутри графика и показывает знаковое
  время относительно старта плеча A в плашке у верхнего края (`-250 мкс`,
  `0 мкс`, `200.02 мкс`); линия нуля рисуется на старте плеча A. При выходе мыши
  за пределы графика он исчезает
  ([`cycles_at_pixel()`](../../scripts/hipims/timing.py#L585)).
  [`TimingPanel`](../../scripts/gui/timing_strip.py#L403) добавляет бегунок
  масштаба 1–64×, две знаковые строки «От, мкс» и «До, мкс» (бегунки и точные
  поля), горизонтальную прокрутку и ряд кнопок отображения под бегунками:
  «По периоду», «По границам сигнала» (окно по границам включённых сигналов с
  запасом 5 %, не уже 1/64 периода,
  [`window_for_signals()`](../../scripts/hipims/timing.py#L645) и
  [`signal_bounds()`](../../scripts/hipims/timing.py#L615)), «Центр по запуску»
  (центр окна по старту плеча A; при масштабе > 1× ширина сохраняется, при 1×
  берётся 1000 мкс, [`window_for_center()`](../../scripts/hipims/timing.py#L602))
  и «Вид сигналов…»; видимое окно и тики
  считаются в [`visible_window()`](../../scripts/hipims/timing.py#L125),
  [`window_for_end()`](../../scripts/hipims/timing.py#L139),
  [`window_for_start()`](../../scripts/hipims/timing.py#L159) и
  [`window_ticks()`](../../scripts/hipims/timing.py#L227), при смене масштаба
  центр окна сохраняется. «От» сохраняет правую границу, «До» сохраняет левую и
  подтягивает «От», чтобы окно не стало уже 1/64 периода; обе границы
  обрезаются периодом. Фактический
  масштаб показывается дробным (например ×8.33).
  Масштаб, прокрутка, вид сигналов и геометрия диалога запоминаются в `QSettings`
  (`ui/timing_zoom`, `ui/timing_scroll`, `ui/signal_styles`,
  `ui/style_dialog_geometry`) и
  восстанавливаются при старте
  ([`_restore_timing_view()`](../../scripts/gui/main_window.py#L974),
  [`_save_timing_view()`](../../scripts/gui/main_window.py#L1005)).
- Фоновый поток [`LinkWorker`](../../scripts/gui/worker.py#L27): очередь
  приоритетов, один запрос в работе, объединение `STATUS` (раз в 500 мс) и
  фонового `GET` (раз в 2 с), приоритет «Стоп» над оставшимися `SET`; Стоп
  увеличивает эпоху и инвалидирует отложенные запуски `On`/`Test` и `RESET`.
- Снимок устройства отделён от черновика: «Применить» отправляет только
  изменённые поля, перед этим делает свежий `GET` и спрашивает подтверждение
  при конфликте, после — контрольный `GET`; более поздняя правка во время Apply
  сохраняется. Строка статуса показывает расхождение черновика; локальная
  кнопка «Вернуть значения устройства» не шлёт `SET`, а запуск/Тест запрещены
  при расхождении, во время Apply и без готовности, при этом «Стоп» доступен.
  Потеря связи снимает старые `OK`, показывает неизвестное состояние и
  блокирует Apply/Run до успешного `GET`.
- Кнопка подключения — SVG-иконки штекера
  [`connect.svg`](../../scripts/gui/icons/connect.svg) /
  [`disconnect.svg`](../../scripts/gui/icons/disconnect.svg), подпись
  «Подключить»/«Отключить» и отдельный индикатор состояния (не подключено,
  подключение, подключено с портом, связь потеряна, ошибка).
- Одна кнопка запуска: выпадающий выбор «Пуск»/«Тест»; при работающем режиме,
  ожидании запуска или ожидании «Стоп» она становится общей «Стоп». Иконки —
  [`scripts/gui/icons/`](../../scripts/gui/icons).
- Отдельное окно ошибок [`ErrorsDialog`](../../scripts/gui/errors_dialog.py#L8):
  режим, связь, `D!`, FLT A/B, ошибки SPI, NACK, перезагрузки, потери связи;
  при потере связи показывает «?»/«нет данных»/«—» вместо старых значений.
- Журнал внизу окна; TOML хранит `[port]` и `[registers]` (адрес → сырые
  такты), проверяется целиком до изменения формы, загрузка только заполняет
  черновик и не применяет настройки. «Сохранить TOML» пишет в текущий файл без
  диалога (диалог только если файла нет или он пропал), «Сохранить как…»
  выбирает новый файл, «Выбрать TOML…» открывает и загружает другой. Последний
  файл запоминается в `QSettings` и загружается при старте.

## Проверка без платы

- [`scripts/tests/test_protocol.py`](../../scripts/tests/test_protocol.py) —
  кадры, CRC, досинхронизация в одном feed, длины, границы всех 47 регистров,
  разбор STATE/DATA.
- [`scripts/tests/test_link.py`](../../scripts/tests/test_link.py) — `SIM`,
  игнор устаревших/чужих ответов, десинхронизация при тайм-ауте и ошибке порта.
- [`scripts/tests/test_sim.py`](../../scripts/tests/test_sim.py) — строгие
  длины, диапазоны, отказ `MODE` при недопустимых задержках/связи.
- [`scripts/tests/test_timing.py`](../../scripts/tests/test_timing.py) —
  геометрия плашки без Qt, палитра Kingst, Leg A enable, Подложка A/B с паузой,
  расчётная модель HP0 (`_hp0_legs`: совпадение, частичное перекрытие, B до A,
  Leg A Off, граница 51/52 такта, перенос окна, длинный период), окно
  масштаба/прокрутки, знаковые тики видимого диапазона и полного периода,
  знаковые границы «От»/«До» (`window_for_start`, `relative_*`), границы
  включённых сигналов (`signal_bounds`, `window_for_signals`), перевод пикселя
  в такт для курсора и центрирование по запуску.
- [`scripts/tests/test_gui.py`](../../scripts/tests/test_gui.py) — Qt offscreen:
  подключение и иконки, TOML, прямое сохранение без диалога, выбор другого
  файла и автозагрузка, единицы/CH0…CH11/шаг, Leg A enable, черновик и конфликты, частичное
  применение, Stop и инвалидация очереди запусков/сбросов, блокировка запуска
  во время Apply и при расхождении черновика, локальный возврат, сохранение
  более поздних правок во время Apply, потеря связи, плашка и её вертикальное
  растягивание, только включённые сигналы, диалог цветов/толщины для всех
  каналов (геометрия и `ui/signal_styles`), знаковый курсор мыши, кнопка «Центр
  по запуску», кнопка «По границам сигнала», масштаб, знаковые границы
  «От»/«До» и их сохранение в `QSettings`, вкладки и активная вкладка,
  нормализация `QT_QPA_PLATFORM`.
- [`firmware/.../test/uart_host.c`](../../firmware/STM32F103C8T6/LCD_Menu/test/uart_host.c) —
  хостовый тест прошивочной стороны (CRC с разбиениями и затиранием стека,
  длины команд, границы всех 47 регистров, TX/RX-кольца, порядок
  `precommit_check` → `storage_set` → `sync_update`).
- [`firmware/.../test/uart_sync_host.c`](../../firmware/STM32F103C8T6/LCD_Menu/test/uart_sync_host.c) —
  связка USART + меню + связка + sync: RESET с лишним байтом не перезапускает
  On, валидный RESET перезапускает, SET ширины доходит до LCD и переживает
  подтверждение без поворота. Все пять C-тестов (включая отказ старой
  46-параметровой ПЛИС в `sync_host`, `menu_sync_host` и `uart_sync_host`)
  запускаются `python scripts/check_firmware.py host`; `all` также запускает
  два тестбенча GHDL — `tb_generator_v099` и `tb_hp0_interlock`.
- Тесты ПК-стороны из `scripts/` (75 тестов):
  `.venv/Scripts/python -m unittest discover -s tests -v`.

## Что менять вместе

- Изменение типа/формата кадра: `hipims_uart.h`/`hipims_uart.c`,
  `scripts/hipims/protocol.py`, `scripts/hipims/sim.py`, `test/uart_host.c`,
  `test/uart_sync_host.c`, `scripts/tests/test_protocol.py` и эта страница.
- Новый регистр или команда: карта в `hipims_spi.h` и `scripts/hipims/protocol.py`
  (константы и helpers `ch_enable/delay/width`), обработчик в `hipims_uart.c`,
  форма `scripts/gui/main_window.py`, эмулятор и тесты.
- Изменение GUI: `scripts/gui/`, `scripts/tests/test_gui.py`,
  [`scripts/README.md`](../../scripts/README.md) и
  [`docs/uart-protocol_ru.md`](../uart-protocol_ru.md).
- `index.md` собирается скриптом только по исходникам прошивки; Python-часть
  описана здесь и в [`scripts/README.md`](../../scripts/README.md).
