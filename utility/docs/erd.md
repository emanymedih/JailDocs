# Модель данных

Полный каталог полей — SPEC.md §§9–15, 19–20, 33 и 37. Этот документ уточняет
ограничения, принадлежность и порядок реализации. UUID задают identity;
изменяемые строки имеют row_version, UTC timestamps и project scope.

## Источники

```mermaid
erDiagram
  Project ||--o{ UploadBatch : contains
  UploadBatch ||--o{ UploadBatchItem : contains
  UploadBatchItem |o--o| UploadEvent : uploads
  Blob ||--o{ UploadEvent : reused
  Blob ||--o{ ImportComponent : partitions
  ImportComponent ||--o{ ExtractionRun : extracts
  ExtractionRun ||--o{ FieldObservation : observes
  ImportComponent ||--o{ StagingRecord : stages
```

UploadBatchItem.upload_event_id nullable до получения bytes. Job IDs возвращаются
через представление; в БД связываются с item/component типизированными FK.
UNIQUE(batch_id, client_item_key), UNIQUE(sha256),
UNIQUE(project_id, blob_id, kind, component_key).
Один физический blob разрешает несколько логических компонентов и проектов.
Права доступа всегда выводятся через логические проектные сущности.
При reclassification исходный source component и observations сохраняются;
принятый domain component получает собственный стабильный component_key.

ReviewEvent ссылается на actor/principal и accepted observations. Audit subject
полиморфен и проверяется сервисом; business FK остаются типизированными.
Integrity checker проверяет также JSON provenance_map и source_versions.

## Материалы и качество

Project имеет Zone/ZoneAlias, Crew, Material; Discipline и Unit общие.
ProjectDiscipline задаёт разрешённые разделы. Crew.allowed_zone_id проверяется
составным FK вместе с project_id. MaterialAlias привязан к Material.
ProcurementDocument имеет один ImportComponent и много ProcurementItem.
ProcurementItem имеет много MaterialMatchCandidate, одну ProjectMaterialPosition
с устойчивым ID и при проверенном сопоставлении общий material_id. Позиция
создаётся при разборе строки и сохраняет её источник; миграция прежних строк
создаёт записи с теми же project/source связями и без потери подтверждённого match.
SupplyLot может ссылаться на исходную строку закупки; номер партии не уникален.

QualityDocument ссылается на ImportComponent. blob_id в нём и ProcurementDocument
вычисляется по component. PositionQualityLink связывает конкретную позицию реестра
с документом качества и evidence. MaterialQualityLink связывает материал и документ
качества со scope series/batch/system/other. BatchQualityLink связывает партию
и документ качества. Confirmed требует ReviewEvent/evidence; статус validity
вычисляется для выбранной даты и не меняет статус связи.

## Рабочие документы

```mermaid
erDiagram
  WorkingDocument ||--o{ WorkRevision : versions
  WorkContext ||--o{ WorkRevision : frozen_basis
  WorkContext ||--o{ WorkActualAllocation : allocates
  ActualWork ||--o{ WorkActualAllocation : referenced
  WorkActualAllocation ||--o{ WorkMaterialUse : details
  ActualWork ||--o{ ActualWorkLotUse : lots
  SupplyLot ||--o{ ActualWorkLotUse : supplied
  ActualWorkLotUse |o--o{ WorkMaterialUse : selected
```

Один current_revision_id у active документа; draft допускает null. Составной FK
проверяет принадлежность current своему документу. Для цикла Document/Revision
нужен DEFERRABLE INITIALLY DEFERRED FK; active CHECK проверяется в финальном
UPDATE того же transaction. Frozen context и строки allocations/links защищаются
от UPDATE/DELETE сервисами и SQLite triggers. Draft имеет base_revision_id.
WorkRevision.context_id обязан ссылаться на frozen context того же workdoc.

WorkContext содержит source_versions, facts_snapshot и act_content_snapshot
с ActContentSchema v1. При новом DOCX content snapshot требует соответствующего
blob hash или статуса stale/partial. Current переключается только вместе с
проверенным контекстом. История остаётся доступной, суммы считают active current.

Каждое количество хранится signed64 scaled integer (scale=6). Транспорт передаёт
decimal строкой; overflow, лишняя точность и неразрешённые единицы дают error.
Поддерживающая ссылка quantity не увеличивает. Перед current swap сумма
quantity_basis и lot uses по всем другим currents плюс новый context сверяется
с confirmed ActualWork; старый current этого документа исключается.

Количество материала сравнивается только с allocation того же материала и
совместимой единицы. №8 даёт отдельные факты 800 м кабеля, 700 м гофры и 300 шт.
скоб. №7 даёт результат 97 гильз; расход трубы unknown. №9 даёт 4 и 5 упаковок
материалов; количество проходок unknown. Это техническое уточнение C10.

## РД и связи

DesignDocument содержит DesignRevision; WorkDesignLink закрепляет revision
или pending_reason, вместе с sheet_refs. Шифр, печатный лист и physical page
хранятся раздельно. Template версии immutable после использования;
profile_id/version и hash находятся в rules_json.

WorkMaterialLink, WorkQualitySelection, WorkSupportingBlob и WorkDocumentRelation
принадлежат context. QualitySelection имеет ровно один из двух quality link FK;
проверяется совпадение project/material/batch. Example relation закрепляет revision.
Issue хранит конфликт, ссылку на affected entity и basis_version.

## Индексы и отчёты

ExtractedChunk принадлежит ExtractionRun. SourceBinding связывает chunk с
разрешённой проектной сущностью; visibility сверяется перед выдачей каждого hit.
RuleSet/Rule версионируются; CompletenessReport фиксирует source_versions,
reference interval и stale. ExportJob содержит frozen context и selection mode.
IdempotencyRecord будет добавлен в этап 1: principal, operation, key, request_hash,
state и response/entity refs; UNIQUE(principal, operation, key). Outbox и ImportJob
имеют persisted lease, attempt, retryable error и ключ идемпотентного применения.

FK ON/RESTRICT, composed project FKs и UNIQUE входят в миграции. Семантические
условия и суммы проверяются транзакционно сервисами; отдельные concurrency,
FK bypass и immutable-trigger тесты обязательны при реализации этапов 1/6.
