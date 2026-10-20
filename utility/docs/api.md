# REST API

База `/api/v1`; UUID, UTC datetime, ISO date, decimal строки и error envelope.
Снимок `contracts/openapi.json` описывает запускаемый stage-0 preview, где
доменные операции возвращают 501. Производственные success responses вводятся
в этапе каждого блока. Полный маршрутный каталог — SPEC.md §§21–22 и 37.

| Этап | Маршруты и контракты |
| --- | --- |
| 0 | GET health; preview upload-batches, ingest/auto, staging/commit, search, completeness, upload-ticket/revisions |
| 1 | GET/POST projects/zones/crews/disciplines/materials; POST uploads, upload-batches, ingest/auto; GET batch/jobs/staging/blob/source preview |
| 2 | procurement/rows/match/material CRUD и review; staging commit с accepted observations |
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

Production 201 вернёт batch_id и item IDs. POST uploads принимает bytes multipart,
project_id, batch_id, client_item_key, purpose и optional target_id. Ответ содержит
upload_id/blob_id/hash/reused; POST ingest/auto возвращает 202 job_id.
GET batch возвращает состояния, jobs, review status и ошибки каждой позиции.
Domain import успех возвращает реальные IDs; unsupported сохраняет source/staging.

Agent credentials и Owner UI credentials различаются. Stage 1 добавит middleware
token/Host/Origin и ACL; stage-0 preview предназначен для loopback и не имеет данных.
Инпуты подтверждения не принимают actor_id/confirmed_by. При проверке DTO extra
fields запрещены. Validation error соответствует тому же envelope и не отражает
введённое содержимое. Неподдержанные бизнес-операции не возвращают пустой success.

При путевом workdoc_id значение в body должно совпадать с path; проверка
AUTH/project/expected versions обязательна перед storage mutations. Stage 0
только валидирует форму входа и возвращает 501, поэтому ничего не коммитит.

Ошибка: `{error:{code,message,field_path,entity_id,retryable,details},request_id}`.
Коды SPEC §22 сохраняются; дополнения: PROJECT_REQUIRED, VALIDATION_ERROR,
NOT_IMPLEMENTED. 403 обозначает отсутствие права, 404 скрывает чужую сущность.
Production ответы 401/403/409 и транспорт multipart проверяются на этапе 1.
