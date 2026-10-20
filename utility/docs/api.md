# REST API

База `/api/v1`; UUID, UTC datetime, ISO date, decimal строки и error envelope.
OpenAPI snapshot соответствует этапам 1–2. Intake, project и procurement
routes выполняют реальные операции; предметные операции последующих этапов
закрыты и возвращают 501. Полный маршрутный каталог — SPEC.md §§21–22 и 37.

| Этап | Маршруты и контракты |
| --- | --- |
| 0 | Контрактный каркас и MCP stdio |
| 1 | GET health/session/projects/zones/crews/materials/units/batches/jobs; POST projects/zones/crews/materials/units/batches/uploads/ingest/auto/backups |
| 2 | POST `/procurement-documents/parse`, GET `/procurement-documents/{id}`, staging commit с accepted observations и decisions |
| 3 | quality-documents/quality-links/batch-quality-links, supply-lots, design-documents/revisions/set-current |
| 4 | POST search; lexical и optional vector generation |
| 5 | actual-work CRUD/confirm; обратные сведения материала |
| 6 | working-documents, contexts, current/file, revisions/file, upload-ticket, rollback, templates |
| 7 | completeness/check, exports/quality-package, exports/quality-register, export job/file |
| 9 | maintenance/backup/integrity, offline restore CLI |

У POST idempotency_key приходит через `Idempotency-Key`; MCP mutation содержит
тот же ключ в DTO. Конкретный adapter нормализует его до общего command.
Duplicate key + одинаковое тело возвращает прежний результат; другое тело 409.
Привязка scope включает principal/operation/project. PATCH/PUT требуют expected_version;
revision command явно требует expected_revision_id (null допустим для первой).
UploadBatchItem.client_item_key относится только к позиции внутри пакета.

Пример request UM-01:

```json
{"project_id":"11111111-1111-4111-8111-111111111111","items":[
  {"client_item_key":"upd-1","display_name":"УПД.pdf"},
  {"client_item_key":"quality-1","display_name":"Паспорт.pdf"}
]}
```

POST projects создаёт локальный проект. Справочники zones, crews, materials
читаются и создаются в проектном scope; units являются общими для установки.
POST upload-batches требует проект и зону, создаёт до 100 позиций. POST uploads принимает multipart bytes, batch_id и
client_item_key; project scope вычисляется по пакету и проверяется сервером.
Размер ограничен 100 MiB. Ответ содержит upload_id/blob_id/hash/reused.
GET batch возвращает состояние и отдельную ошибку каждой позиции. Запись файла,
UploadEvent, ImportComponent, Job, OutboxEvent и Staging фиксируются как один
доменный пакет после проверки SHA-256. Worker завершает intake в needs_review.
Табличное извлечение CSV/XLSX закупок доступно на этапе 2 через POST
`/procurement-documents/parse` с `upload_id` и `doc_kind`. GET документа возвращает
каждую строку, raw поля, единицу, ошибки, anchors/provenance и explainable candidates.
POST `/staging/{id}/commit` требует `expected_staging_version`, принятые observation IDs,
решения по строкам и `Idempotency-Key`. Повтор того же тела возвращает прежний результат;
конфликт версии — 409. Сопоставление отдельно от принятия полей; создание карточки и
подтверждение существующей карточки фиксируются с ReviewEvent в одной транзакции.
PDF/OCR и универсальная классификация остаются следующими этапами.

API привязан к loopback, проверяет Host, локальный bearer token,
Origin и ProjectAccess. Первый token создаётся в app_data/config/session.token;
проектный доступ проверяется на каждом чтении и изменении.
Инпуты подтверждения не принимают actor_id/confirmed_by. При проверке DTO extra
fields запрещены. Validation error соответствует тому же envelope и не отражает
введённое содержимое. Неподдержанные бизнес-операции не возвращают пустой success.

При путевом workdoc_id значение в body должно совпадать с path; проверка
AUTH/project/expected versions обязательна перед storage mutations. Эти маршруты
возвращают 501 до реализации соответствующих предметных сервисов.

Ошибка: `{error:{code,message,field_path,entity_id,retryable,details},request_id}`.
Коды SPEC §22 сохраняются; дополнения: PROJECT_REQUIRED, VALIDATION_ERROR,
NOT_IMPLEMENTED. 403 обозначает отсутствие права, 404 скрывает чужую сущность.
Ответы 401/403/404/409 и multipart проверяются тестами этапа 1.

Дополнения hardening этапа 1:
- Содержимое загрузки определяется по байтам, а не по имени: 415 `UNSUPPORTED_FILE`,
  422 `INVALID_FILE`, 413 `FILE_TOO_LARGE`, 503 `STORAGE_UNAVAILABLE`, 500 `BROKEN_BLOB`.
  Пустой файл — 422 `INVALID_FILE`.
- `POST /uploads`: 201 — новые байты, 200 — байты уже известны (`reused: true`) либо
  повтор того же элемента; другие байты для уже загруженного элемента — 409
  `IDEMPOTENCY_CONFLICT`.
- `POST /ingest/auto` принимает заголовок `Idempotency-Key`; повторный вызов для того же
  upload возвращает прежний job, тот же ключ с другим телом — 409 `IDEMPOTENCY_CONFLICT`.
- `POST /backups` (только owner) возвращает `{state, backup_id, manifest}` с относительным
  путём; абсолютные пути в ответах API не выдаются.
- Состояния job: queued/running/needs_review/committed/failed/canceled.
- В `GET /upload-batches/{id}`: `items[].reused`, `reused_count`.
