# Утилита ИД JailDocs

Этап 0 подготовлен по [ТЗ редакции 1.4](SPEC.md). Доступны технический дизайн,
проверяемые DTO, OpenAPI preview и MCP stdio stub. Операции с документами пока
возвращают `NOT_IMPLEMENTED`. Запись пользовательских файлов и БД отключена.

## Запуск

Нужны Python 3.12 и uv. Из папки `utility`:

```bash
uv sync --locked
uv run python scripts/dev_start.py
```

Открыть `http://127.0.0.1:8000/docs`. `/api/v1/health` показывает `stage: 0`.
Это локальный просмотр контрактов. Авторизация и рабочий интерфейс загрузки
входят в этап 1. Архив родительского репозитория автоматически не импортируется.

```powershell
.\scripts\tests.ps1
.\scripts\dev_start.ps1
```

```bash
uv run python scripts/tests.py
PYTHONPATH=backend uv run python -m app.mcp_server
```

MCP использует stdio. В stdout разрешены только сообщения протокола. Все 14
инструментов и три resource templates доступны для проверки клиентом;
доменные вызовы возвращают MCP `isError=true` с `NOT_IMPLEMENTED`.
Подключение к реальным данным и права агента появятся на последующих этапах.

## Что читать

- [Архитектура и границы](docs/architecture.md).
- [Модель данных и ограничения](docs/erd.md).
- [REST и контракты](docs/api.md), [MCP и права](docs/mcp.md).
- [Состояния и транзакции](docs/states.md).
- [Решения C и вопросы D](docs/decisions/README.md).
- [План миграций](docs/migrations.md), [fixtures и приёмка](docs/acceptance.md).
- [Отчёт этапа 0](docs/stages/00.md).

`contracts/openapi.json` и `contracts/mcp-tools.json` воспроизводятся командой
`uv run python scripts/export_contracts.py`. Проверка снимков входит в tests.
Используется официальный SDK `mcp==1.30.0`, API ветки 1.x, закреплённый smoke-test;
переход на SDK 2.x потребует отдельной проверки контракта.

## Следующий этап

По §2 и §26 ТЗ технический дизайн проходит review перед реализацией B01.
Этап 1 добавит SQLite/Alembic, хранение оригиналов, пакет загрузки, очередь,
происхождение полей, review, backup smoke и React-интерфейс UM-01.
Папки `frontend`, `backend/migrations`, `fixtures/synthetic` содержат задания
для этого этапа. Производственный `app_data` будет расположен вне git.
