# REST API

База `/api/v1`; UUID, UTC datetime, ISO date, decimal строки и error envelope.
OpenAPI snapshot соответствует этапам 1–2. Intake, project и procurement
routes выполняют реальные операции; предметные операции последующих этапов
закрыты и возвращают 501. Полный маршрутный каталог — SPEC.md §§21–22 и 37.

| Этап | Маршруты и контракты |
| --- | --- |
| 0 | Контрактный каркас и MCP stdio |
| 1 | GET health/session/projects/zones/crews/materials/units/batches/jobs; POST projects/zones/crews/materials/units/batches/uploads/ingest/auto/backups |
| 2 | POST `/procurement-documents/parse` и `/manual-rows`; GET `/procurement-documents/{id}` и `/{id}/file`; GET/PATCH `/project-material-positions`; staging commit с accepted observations и decisions |
| 3 | Первый срез: quality-documents/position-quality-links, файлы и экспорт позиции. Следом: batch-quality-links, supply-lots, RuleSet, design-documents/revisions/set-current |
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
Разбор CSV/XLSX и текстовых PDF доступен на этапе 2 через POST
`/procurement-documents/parse` с `upload_id` и `doc_kind`. GET документа возвращает
каждую строку, `registry_position_id`, raw поля, единицу, ошибки, anchors/provenance
и explainable candidates. Реестр позиций проекта виден до review через GET
`/project-material-positions`; PATCH классифицирует выбранную позицию с
`expected_version`. GET `/{id}` показывает источник и статус документов
`rules_not_configured` до этапа 3. Исходный УПД доступен отдельно через
GET `/procurement-documents/{id}/file` после проверки project ACL и hash.
Загруженный PDF до успешного разбора можно открыть через
GET `/uploads/{upload_id}/file` с теми же ограничениями.
POST `/staging/{id}/commit` требует `expected_staging_version`, принятые observation IDs,
решения по строкам и `Idempotency-Key`. Повтор того же тела возвращает прежний результат;
конфликт версии — 409. Сопоставление отдельно от принятия полей; создание карточки и
подтверждение существующей карточки фиксируются с ReviewEvent в одной транзакции.
Скан без текстового слоя даёт `OCR_REQUIRED`. Через POST
`/procurement-documents/manual-rows` владелец вводит строки с номером страницы,
а приложение сохраняет actor/manual observations; несуществующую страницу
отклоняет. Автоматический OCR остаётся следующим блоком; правила и индикатор
позиции реализованы в 0006, см. ниже.

Первый срез B03 добавил `POST /project-material-positions/{id}/documents`
для привязки upload как candidate, `POST /position-quality-links/{id}/review`
с буквальным заголовком, категорией, evidence и expected_version. Реестр
отдаёт документы по позиции; `GET /quality-documents/{id}/file` открывает
оригинал с project ACL. `POST /project-material-positions/{id}/documents/export`
принимает include_candidates и Idempotency-Key; `GET /exports/{id}` и `/file`
отдают manifest и ZIP. Исходный УПД в ZIP позиции не включается. Индикатор
показывает отсутствие файлов, candidate либо отсутствие проектных правил;
второй блок B03 добавляет самостоятельный completeness по RuleSet (ниже).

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

## B03: правила и оценки позиции (0006)

`GET /position-rule-sets?project_id=` возвращает версии и active_id;
`POST /position-rule-sets` сохраняет новый immutable черновик или учебную версию.
Правила имеют rule_id, описание, селекторы вида/группы/изготовителя,
accepted_categories, relation_scope, date_policy, required_fields,
required_attachment_count, missing/unknown severity и enabled.
`POST /position-rule-sets/{id}/approve` требует expected_version и approval_basis;
доступен owner_ui. Учебный набор не утверждается как рабочий, старая версия
не может заменить более новую действующую. Редактирование — через новую версию.

`POST /project-material-positions/{id}/assess` принимает необязательные
reference_interval {start,end} и demo_rule_set_id. Без них использует текущую дату
и действующие рабочие правила проекта. `GET /position-assessments/{id}` возвращает
сохранённую оценку, source_versions, findings, даты, mode и вычисляемый stale.
Реестр позиции возвращает completeness текущей рабочей проверки; исторические
и учебные оценки не подменяют его. Создание правил/оценок поддерживает
Idempotency-Key. В этих операциях результат и ключ фиксируются атомарно.

`PATCH /quality-documents/{id}/metadata`: expected_version, fields (полный набор
метаданных, пропущенные значения становятся null), evidence_basis. Возвращает
версию и provenance. Связи confirmed этого документа возвращаются в candidate.
`POST /position-quality-links/{id}/status`: expected_version, candidate/rejected,
reason; сохраняет ReviewEvent. Attach дополнен relation_scope series/system/other.
Серийное подтверждение при известном material_id сохраняет MaterialQualityLink.

Индикатор sufficient требует проверенной идентичности, утверждённой рабочей
версии и отсутствия findings. Demo даёт demo_ok/demo_incomplete; draft рабочей
версии не участвует. batch или обязательные приложения пока дают BLOCKER
REQUIREMENT_NOT_SUPPORTED. Пустое покрытие правил даёт NO_APPLICABLE_RULES.
Изменение данных/даты/правил возвращает state=stale и сохраняет assessed_state.
