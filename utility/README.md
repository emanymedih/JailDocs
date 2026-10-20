# JailDocs — утилита исполнительной документации

Реализована основа этапа 1 по [ТЗ 1.4](SPEC.md): локальная SQLite-база с Alembic,
проектный доступ, пакетная загрузка смешанных файлов, неизменяемое hash-хранилище,
очередь intake, статусы пакета и локальный интерфейс. Предметное извлечение,
закупки, качество и подтверждение сведений появятся в следующих этапах.
Архив репозитория не импортируется автоматически.

## Запуск

Нужны Python 3.12, uv, Node.js и npm. В `utility` выполните:

```bash
uv sync --locked
cd frontend
npm ci
npm run build
cd ..
uv run python scripts/dev_start.py
```

Откройте `http://127.0.0.1:8000`. При первом старте приложение создаёт
`app_data/config/session.token`; вставьте его в поле локальной сессии. База,
оригиналы, backup и token находятся в `app_data` вне git. Путь можно изменить
переменной `JAILDOCS_DATA_DIR`. API слушает только loopback и проверяет Host,
Origin, session token и доступ к проекту.

Репозиторий содержит большие исходные документы; для работы с утилитой клонируйте
только её: `git clone --filter=blob:none --sparse <url> && git sparse-checkout set utility`.

Для разработки UI запустите backend, затем в `frontend` выполните `npm run dev`.
Проверки запускаются командами `uv run python scripts/tests.py` и
`npm run typecheck && npm run build`. В PowerShell доступны `scripts/tests.ps1`
и `scripts/dev_start.ps1`.

Смешанные пакеты содержат до 100 позиций; размер файла ограничен 100 МиБ.
Оригинал сохраняется без изменения байтов, SHA-256 используется для дедупликации.
Ошибки отдельных файлов не отменяют сохранённые позиции; ошибочную позицию можно
повторить. На этапе 1 очередь фиксирует источник и ставит документ на проверку.
Парсинг содержимого пока не заявлен.

## Контракты и ограничения

`contracts/openapi.json` и `contracts/mcp-tools.json` обновляются командой
`uv run python scripts/export_contracts.py`. MCP stdio-каркас пока не имеет
предметных операций. Поиск, закупки, качество, OCR, рабочие документы и экспорт
реализуются на следующих этапах.

- [Архитектура](docs/architecture.md), [модель данных](docs/erd.md).
- [REST API](docs/api.md), [MCP-контракты](docs/mcp.md).
- [Состояния](docs/states.md), [миграции](docs/migrations.md).
- [Приёмка](docs/acceptance.md), [отчёт этапа 1](docs/stages/01.md).
