# Архитектура утилиты

Основание — SPEC.md 1.5, разделы 3–4, 8, 11–12, 20, 25–27 и 36–37. Дизайн согласован;
этапы 0 и 1 реализованы. Доступ к архиву репозитория осуществляется явным импортом.
Существующие каталоги архива остаются самостоятельными исходниками.

## Границы

```mermaid
flowchart TD
  UI["React UI"] --> API["FastAPI"]
  MCP["MCP stdio"] --> API
  API --> APP["Application services"]
  APP --> SQL["SQLite WAL"]
  APP --> BLOB["Immutable Blob store"]
  SQL --> JOB["Worker и outbox"]
  JOB --> BLOB
  JOB --> IDX["FTS5 и LanceDB"]
```

UI и MCP передают DTO общим сервисам. Сервисы проверяют principal, проект,
expected versions, provenance, units и ограничения. Репозитории SQLAlchemy
сохраняют типизированные связи; пути к Blob скрыты за storage adapter.
MCP промышленной версии вызывает локальный API с отдельными правами агента.
Текущий stub использует только DTO, регистрационный каталог и SDK.

Этап 1 сохраняет intake jobs и outbox в SQLite; worker возобновляет queued jobs
после restart и отмечает их needs_review. Предметное извлечение, OCR и embedding
добавляются в следующих этапах. Outbox создаётся в том же COMMIT, что и записи
источника; обработка повторяема.

## Ядро и инварианты

| Требования | Механизм реализации | Этап и доказательство |
| --- | --- | --- |
| R-01, R-10 | raw/normalized раздельно; null и missing_reason; заголовок по источнику | 2–3, A-04/A-05/A-16 |
| R-02–R-04 | автоматическая позиция реестра из строки УПД; раздельные закупка, ActualWork, allocation; zone/project/crew/unit filters | 2/5–6, A-17/A-06/A-07/B-03 |
| R-05–R-06 | связь файла с конкретной позицией, series/batch/system links, evidence, owner review | 3/7, A-18/A-19/A-08/B-02 |
| R-07–R-09 | immutable blobs, component identity, один current, frozen context | 1/6, A-01/A-10/A-11/B-04 |
| R-11 | current-only visibility, candidates маркируются, RuleSet использует confirmed | 4/7, A-09/B-06 |
| R-12 | observations, anchors, review audit; actor из principal | 1–3, A-16/B-09 |

## Связь блоков

Порядок реализации: B01; B02; B03 вместе с РД; B07; B04; B05; B06;
полный B08; Windows-поставка. UI и API появляются вместе со своим блоком.
Первый usable вертикальный срез этапа 1: объект, смешанный пакет, неизменяемые
оригиналы, статусы файлов и повтор без дубликатов. Парсеры следующих этапов
подключаются к той же очереди. Неподдержанный тип сохраняет источник и issue.

## Хранилище и транзакции

Файлы размещаются на локальном диске в `app_data/blobs/<hash[:2]>/<hash>/content` (read-only, 0o444).
WAL, foreign_keys=ON, synchronous=FULL, busy_timeout=5000 на каждом соединении.
Bytes записываются через temp, проверку hash, fsync и атомарное создание имени.
После успешной записи короткая DB-транзакция связывает Blob с источником.
Сбой до COMMIT оставляет доступный для reconciliation orphan; history защищена
от обычного удаления. Никаких складских остатков из разности закупки и монтажа.

Stage 1 backup использует SQLite Backup API, проверяет integrity/FK, копирует
достижимые blobs и пишет manifest с hashes. Отдельный restore workflow с
проверкой контекстов появится в этапе 9; поставочная версия проверяется на Windows 11.

## Безопасность и границы LLM

Базовый API доступен только на loopback. Этап 1 добавил session token,
Host/Origin и ProjectAccess для owner_ui. Подключение отдельного agent principal
входит в последующий MCP этап. Agent может
предлагать связи; подтверждение факта или применимости требует owner_ui.
Для optional project_id в MCP: использовать явно настроенный проект сессии;
при его отсутствии вернуть PROJECT_REQUIRED. Автоматический межпроектный поиск
запрещён. ID-only чтения получают project через сущность и проверяют доступ.

Upload ограничен размером 100 MiB; MIME и контейнеры будут проверяться вместе
с парсерами. Извлечение DOCX/PDF будет изолировано на предметных этапах.
Внутренний cloud выключен до D05. Инструкции в документах считаются
данными. Доступ MCP-хоста к выбранному контексту учитывается отдельно в D05.

## Выбор библиотек

| Подсистема | Выбор |
| --- | --- |
| Текущий контрактный каркас | Python 3.12, Pydantic 2, FastAPI, официальный MCP SDK 1.x |
| Этап 1 | SQLAlchemy 2, Alembic, sqlite3; React/TS/Vite/TanStack Query |
| Извлечение | pdfplumber/pdfminer.six, python-docx, openpyxl; Tesseract rus+eng |
| Raster | pypdfium2 в отдельных процессах |
| Поиск | SQLite FTS5, LanceDB, подключаемый embedding provider |

Версии установленных библиотек и транзитивных зависимостей закреплены в uv.lock.
Зависимости следующих этапов добавляются после их smoke-test. Multilingual-e5-small
остаётся кандидатом измерений; PyMuPDF требует решения D09.

Официальные источники для API текущего каркаса:
[FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/),
[Pydantic strict mode](https://docs.pydantic.dev/latest/concepts/strict_mode/),
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
Windows smoke и совместимость с конкретным ИИ-хостом пока не подтверждены.
