# Карта двух прошивок

[Начало](README.md) · [Строки исходников](index.md) · [Форматы](structures.md) · [Правила](contracts.md)

## STM32 · от энкодера к SPI1

1. [main.c](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L43) настраивает тактирование, USART, SPI, LCD, аварии, энкодер и хранилище. После `hipims_menu_init` загружает параметры из flash и вызывает `hipims_sync_init`. Каждая итерация завершается задержкой 10 мс.
2. [hipims_encoder.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_encoder.c) читает TIM2 и кнопку. В [основном цикле](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L60) четыре отсчёта дают один шаг. Короткое нажатие вызывает `hipims_menu_enter`, долгое — `hipims_menu_back`.
3. [hipims_menu.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu.c#L101) выбирает соседний пункт, ветку или режим правки. Таблица `s_menu_items[]` задаёт переходы, заголовки, теги регистров, границы и шаги; [заголовок](../../firmware/STM32F103C8T6/LCD_Menu/include/hipims_menu.h) перечисляет пункты и хуки. 12 каналов строит макрос `HIPIMS_CH_ITEMS()`.
4. [hipims_menu_on_commit](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L47) вызывается при завершении правки. Обычный параметр проходит через [storage_set](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_storage.c) → `hipims_sync_update`; подтверждение задержки без изменения не пишет устаревший кэш. Enable вызывает [hipims_sync_select](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L150) и сразу считывает результат. Отдельный путь у Errors — [hipims_menu_on_action](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L146). В [отрисовке](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L244) и [тике](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L204) [reconcile_delay_values](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L187) сверяет задержки с `storage_get`, не затирая изменённый черновик; [hipims_menu_on_read_value](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L36) даёт актуальное значение при входе в правку и перед первым поворотом.
5. [hipims_spi.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_spi.c) формирует кадр, управляет CS_N, проверяет ACK и считает ошибки. Решение о повторной конфигурации принимает [hipims_sync.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c).

## FPGA · от SPI до J8–J11

| Изменение | Где реализовано | Что проверить вместе |
| --- | --- | --- |
| CRC, статусы, приём параметров, сессия, watchdog | [spi_slave_regs](../../firmware/fpga/HiPIMS-Generator/rtl/spi_slave_regs.vhd#L247) | `hipims_spi.c`, `configure`, `check_state` и тест прерванного кадра |
| Условия запуска, Test, сбросы драйверов, разводка портов | [Generator](../../firmware/fpga/HiPIMS-Generator/rtl/Generator.vhd#L93) | `run_enable`, `drivers_ready`, [QSF](../../firmware/fpga/HiPIMS-Generator/Generator.qsf) и [SDC](../../firmware/fpga/HiPIMS-Generator/Generator.sdc) |
| Общий период, знак задержки | [pulse_gen_pkg](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_gen_pkg.vhd), [pulse_generator](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_generator.vhd#L74) | Пересчёт Period в обе стороны в STM32, повторный старт счётчика |
| Катод HP0 и 12 CH | [pulse_channel](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_channel.vhd), [экземпляры каналов](../../firmware/fpga/HiPIMS-Generator/rtl/pulse_generator.vhd#L94) | `effective_enable` для HP0, `probe_enable` для CH, границы окна |
| Окно, ШИМ и добавка к паузе HP1 | [anode_channel](../../firmware/fpga/HiPIMS-Generator/rtl/anode_channel.vhd#L73) | Первое и последнее переключения пачки, пауза на обоих плечах |
| Запрет перекрытия A/B и реакция на FLT_N | [leg_interlock](../../firmware/fpga/HiPIMS-Generator/rtl/leg_interlock.vhd), [driver_fault_guard](../../firmware/fpga/HiPIMS-Generator/rtl/driver_fault_guard.vhd) | Оба полумоста, повторный фронт запуска и реакция CH |

## Обратный путь и диагностика

[hipims_fault_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_fault.c) каждые 20 итераций вызывает [hipims_sync_poll](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L176). Подтверждённый ответ обновляет живые FLT анода. [hipims_menu_glue_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L204) отражает режим и диагностику, сверяя задержки с `storage_get`. [hipims_menu_glue_draw](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L244) сверяет задержки, дополняет строки пробелами и вызывает [драйвер LCD](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_lcd1602.c).

| Симптом | Первая развилка |
| --- | --- |
| Верхний ряд квадратов | Проверь NRST и наличие `HIPIMS boot` по USART. Если STM32 стартовал, проверь I²C, `lcd1602_frame_ok`, `lcd1602_recover` и ответы счётчика адреса. |
| `!`, `S!` или `D!` | `!` и `S!` — проверь готовность SPI, ошибки записи и подпись загрузки; одиночный NACK может исчезнуть после повтора. `D!` — сохранённая задержка вне −25 000…8 363 607: On/Test не запустятся, работающий режим останавливается в Off (в том числе при сбросе из Errors с испорченным кэшем). Меню показывает значение из `storage_get`; подтверждение без поворота устаревшее значение не пишет. Исправь `Delay` в меню: любой ненулевой поворот ограничивает значение с двух сторон, без поворота flash не меняется. |
| На экране On, CTL молчит | Проследи режим, FLT_N, защёлки, разрешение канала, ширину и окна. Снятый кабель даёт низкий FLT_N. |
| Внутренний счётчик идёт, на ножке тишина | Сверь назначение QSF, питание банка и контакт вывода. Для отдельной цифровой платы есть [диагностические проекты](../fpga-diagnostics_ru.md). |
