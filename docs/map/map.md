# Карта двух прошивок

[Начало](README.md) · [Строки исходников](index.md) · [Форматы](structures.md) · [Правила](contracts.md)

## STM32 · от энкодера к SPI1

1. [main.c](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L43) настраивает тактирование, USART, SPI, LCD, аварии, энкодер и хранилище. После `menu_init` загружает параметры из flash и вызывает `hipims_sync_init`. Каждая итерация завершается задержкой 10 мс.
2. [hipims_encoder.c](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_encoder.c) читает TIM2 и кнопку. В [основном цикле](../../firmware/STM32F103C8T6/LCD_Menu/src/main.c#L60) четыре отсчёта дают один шаг. Короткое нажатие вызывает `menu_enter`, долгое — `menu_back`. В этом месте легко ошибиться из-за похожих, неиспользуемых `menu_click` и `menu_long_click`.
3. [menu_navigate.c](../../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_navigate.c) выбирает соседний пункт, ветку или режим редактирования. [Дерево](../../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_data_tree.c) задаёт переходы и заголовки, [конфигурация](../../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_data_config.c) связывает `tag`, шаги и обработчики. [menu_edit.c](../../firmware/STM32F103C8T6/LCD_Menu/src/menu/menu_edit.c) меняет черновик.
4. [hipims_on_value_changed](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L21) обрабатывает `MENU_EVENT_STOP_EDIT`. Обычный параметр проходит через [storage_set](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_storage.c) → `hipims_sync_update`. Enable вызывает [hipims_sync_select](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L76) и сразу считывает результат. Отдельный путь у [Errors](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L179).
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

[hipims_fault_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_fault.c) каждые 20 итераций вызывает [hipims_sync_poll](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_sync.c#L90). Подтверждённый ответ обновляет живые FLT анода. [hipims_menu_glue_tick](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c#L216) отражает режим и отмечает экран для перерисовки. `hipims_menu_glue_draw` дополняет строки пробелами и вызывает [драйвер LCD](../../firmware/STM32F103C8T6/LCD_Menu/src/hipims_lcd1602.c).

| Симптом | Первая развилка |
| --- | --- |
| Верхний ряд квадратов | Проверь NRST и наличие `HIPIMS boot` по USART. Если STM32 стартовал, проверь I²C, `lcd1602_frame_ok`, `lcd1602_recover` и ответы счётчика адреса. |
| `!` или `S!` | Проверь готовность SPI, ошибки записи и подпись загрузки. Одиночный NACK может исчезнуть после повтора. |
| На экране On, CTL молчит | Проследи режим, FLT_N, защёлки, разрешение канала, ширину и окна. Снятый кабель даёт низкий FLT_N. |
| Внутренний счётчик идёт, на ножке тишина | Сверь назначение QSF, питание банка и контакт вывода. Для отдельной цифровой платы есть [диагностические проекты](../fpga-diagnostics_ru.md). |
