д# Карта ПК, STM32 и FPGA

[Начало](README.md) · [ПК и USART](gui.md) · [Строки исходников](index.md) · [Форматы](structures.md) · [Правила](contracts.md)

## ПК · GUI и USART

1. [MainWindow](../../scripts/gui/main_window.py#L58) показывает на вкладках «Общие настройки» (Period), HP0 (Leg A enable/width и Leg B), HP1 · подложка (Leg A/B, комплементарная пара), каналы CH0…11 и плашку сигналов за период, а также окно ошибок и журнал; активная вкладка хранится в `QSettings` (`ui/tab_index`). Одна кнопка с выпадающим выбором «Пуск»/«Тест» при запуске становится «Стоп»; кнопка подключения меняет SVG-иконки штекера и индикатор состояния; TOML хранит порт и снимок регистров и автозагружается последним. Обмен и `AUTO`-поиск идут в фоновом [LinkWorker](../../scripts/gui/worker.py#L27). [autodetect_port](../../scripts/hipims/link.py#L184) опрашивает USB COM-порты коротким `PING`.
2. [protocol.py](../../scripts/hipims/protocol.py#L108) собирает и разбирает кадры `[0xAA][type][len][payload][CRC16]`, [link.py](../../scripts/hipims/link.py#L37) ведёт строгий обмен через `pyserial`, [sim.py](../../scripts/hipims/sim.py#L46) заменяет плату для режима `SIM`, а [timing.py](../../scripts/hipims/timing.py#L423) считает геометрию плашки сигналов (включая плечи Анод A/B с паузой и расчётные выходы HP0 через interlock с приоритетом A и паузой 50 тактов), окно масштаба/прокрутки и правую границу «До, мкс».
3. [hipims_uart.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_uart.c#L434) принимает и передаёт байты USART1 прерыванием RXNE/TXE через кольцевые буферы, а кадры разбирает ограниченным шагом в [основном цикле](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L82) после энкодера и опроса FPGA. Длины команд проверяются до побочных действий, `SET` проверяет диапазон всех 47 регистров и идёт через `hipims_sync_precommit_check` → `storage_set` → `hipims_sync_update`; `MODE`/`RESET` — через `hipims_sync_select`/`hipims_sync_reset_fault`; отладка идёт в то же TX-кольцо; авто-старта нет. Подробнее — [ПК и USART](gui.md).

## STM32 · от энкодера к SPI1

1. [main.c](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L41) настраивает тактирование, USART, SPI, LCD, аварии, энкодер и хранилище. После `hipims_menu_init` загружает параметры из flash, вызывает `hipims_sync_init` и инициализирует бинарный USART-протокол. Каждая итерация завершается вызовом `hipims_uart_tick` и задержкой 10 мс.
2. [hipims_encoder.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_encoder.c) читает TIM2 и кнопку. В [основном цикле](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L60) четыре отсчёта дают один шаг. Короткое нажатие вызывает `hipims_menu_enter`, долгое — `hipims_menu_back`.
3. [hipims_menu.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu.c#L101) выбирает соседний пункт, ветку или режим правки. Таблица `s_menu_items[]` задаёт переходы, заголовки, теги регистров, границы и шаги; [заголовок](../../firmware/STM32F103C8T6/LCD_Menu/include/hipims_menu.h) перечисляет пункты и хуки. 12 каналов строит макрос `HIPIMS_CH_ITEMS()`.
4. [hipims_menu_on_commit](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L95) вызывается при завершении правки. Обычный параметр проходит через [storage_set](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_storage.c) → `hipims_sync_update`; подтверждение без изменения не пишет устаревший кэш и нормализует старый невалидный Enable. Enable вызывает [hipims_sync_select](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L161) и сразу считывает результат. Отдельный путь у Errors — [hipims_menu_on_action](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L213). В [отрисовке](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L311) и [тике](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L271) [reconcile_menu_values](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L254) сверяет все пункты-регистры с `storage_get`, не затирая изменённый черновик; [hipims_menu_on_read_value](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L80) даёт актуальное значение при входе в правку и перед первым поворотом.
5. [hipims_spi.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_spi.c) формирует кадр, управляет CS_N, проверяет ACK и считает ошибки. Решение о повторной конфигурации принимает [hipims_sync.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c).

## FPGA · от SPI до J8–J11

| Изменение | Где реализовано | Что проверить вместе |
| --- | --- | --- |
| CRC, статусы, приём параметров, сессия, watchdog | [spi_slave_regs](../../firmware/fpga/HiPIMS-Generator/rtl/spi_slave_regs.vhd#L247) | `hipims_spi.c`, `configure`, `check_state` и тест прерванного кадра |
| Условия запуска, Test, сбросы драйверов, разводка портов | [Generator](../../firmware/fpga/HiPIMS-Generator/rtl/Generator.vhd#L94) | `run_enable`, `drivers_ready`, [QSF](../../firmware/fpga/HiPIMS-Generator/Generator.qsf) и [SDC](../../firmware/fpga/HiPIMS-Generator/Generator.sdc) |
| Общий период, знак задержки | [pulse_gen_pkg](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_gen_pkg.vhd), [pulse_generator](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_generator.vhd#L75) | Пересчёт Period в обе стороны в STM32, повторный старт счётчика |
| Катод HP0 и 12 CH | [pulse_channel](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_channel.vhd), [экземпляры каналов](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_generator.vhd#L95) | `effective_enable` для HP0, `probe_enable` для CH, границы окна |
| Окно, ШИМ и добавка к паузе HP1 | [anode_channel](../../firmware/fpga/HiPIMS-Generator/rtl/anode_channel.vhd#L73) | Первое и последнее переключения пачки, пауза на обоих плечах |
| Запрет перекрытия A/B и реакция на FLT_N | [leg_interlock](../../firmware/fpga/HiPIMS-Generator/rtl/leg_interlock.vhd), [driver_fault_guard](../../firmware/fpga/HiPIMS-Generator/rtl/driver_fault_guard.vhd) | Оба полумоста, повторный фронт запуска и реакция CH; для HP0 точные выходы и границу паузы 50 тактов проверяет [tb_hp0_interlock](../../firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd) |

## Обратный путь и диагностика

[hipims_fault_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_fault.c) каждые 20 итераций вызывает [hipims_sync_poll](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L187). Подтверждённый ответ обновляет живые FLT анода. [hipims_menu_glue_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L271) отражает режим и диагностику, сверяя все пункты-регистры с `storage_get`. [hipims_menu_glue_draw](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L311) сверяет их, дополняет строки пробелами и вызывает [драйвер LCD](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_lcd1602.c).

| Симптом | Первая развилка |
| --- | --- |
| Верхний ряд квадратов | Проверь NRST и наличие `HIPIMS boot` по USART. Если STM32 стартовал, проверь I²C, `lcd1602_frame_ok`, `lcd1602_recover` и ответы счётчика адреса. |
| `!`, `S!` или `D!` | `!` и `S!` — проверь готовность SPI, ошибки записи и подпись загрузки; одиночный NACK может исчезнуть после повтора. `D!` — сохранённая задержка вне −25 000…8 363 607: On/Test не запустятся, работающий режим останавливается в Off (в том числе при сбросе из Errors с испорченным кэшем). Меню показывает значение из `storage_get`; подтверждение без поворота устаревшее значение не пишет. Исправь `Delay` в меню: любой ненулевой поворот ограничивает значение с двух сторон, без поворота flash не меняется. |
| GUI не находит порт или молчит | `AUTO` шлёт `PING` только в USB COM-порты; проверь J4/115200, что на плату залита прошивка с `hipims_uart.c`, и выбери порт вручную. Без платы выбери `SIM`. |
| На экране On, CTL молчит | Проследи режим, FLT_N, защёлки, разрешение канала, ширину и окна. Снятый кабель даёт низкий FLT_N. |
| Внутренний счётчик идёт, на ножке тишина | Сверь назначение QSF, питание банка и контакт вывода. Для отдельной цифровой платы есть [диагностические проекты](../fpga-diagnostics_ru.md). |
