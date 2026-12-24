# Инструменты HiPIMS Controller v099 (scripts)

GUI и библиотека обмена с контроллером через USART. Протокол описан в
`techdocs/handoff/deepseek/2026-12-24-uart-protocol.md`.

## Установка

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -U pip
.venv/Scripts/python -m pip install -e ".[gui]"
```

В Linux/macOS путь к интерпретатору — `.venv/bin/python`.

## Запуск GUI

```sh
.venv/Scripts/python -m gui
# или после установки:
hipims-gui
```

Порт по умолчанию — `AUTO`: при подключении GUI опрашивает USB COM-порты
коротким PING и выбирает тот, где отвечает контроллер. Можно вручную выбрать
COM-порт (J4 USART1, 115200 8N1) или `SIM`, а кнопка «Порты» обновляет список.
Нажми «Подключить». Настройки HP0.A/B,
HP1.A/B и каналов CH0..CH11 редактируются в форме и записываются по кнопке
«Применить»; пуск/стоп и тест/стоп — кнопки с иконками; ошибки — отдельное окно;
нижняя панель — журнал. Конфигурация сохраняется/загружается в TOML (секции
`[port]` и `[registers]`, загрузка только заполняет форму).

## Работа без платы

Эмулятор устройства:

```py
from hipims.sim import SimHipims, LoopbackLink
dev = SimHipims()
link = LoopbackLink(dev)
link.set_register(33, 250)
print(link.status())
```

## Тесты

```sh
.venv/Scripts/python -m unittest discover -s tests -v
```

Тесты протокола не требуют PyQt6; тесты GUI пропускаются, если PyQt6 не установлен.
