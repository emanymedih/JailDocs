# Миграции и план схемы

Alembic revision `5d8006aba9f9` реализует основу B01: Project/Zone/Alias,
Discipline/ProjectDiscipline, Crew, Unit, Material/Alias, Actor/ProjectAccess,
Blob, UploadEvent, Batch/Item, ImportComponent, Job, ExtractionRun,
FieldObservation, Staging, ReviewEvent, IdempotencyRecord и OutboxEvent.
Миграция запускается при старте приложения и проверена на пустой БД и повторном
старте. SQLite WAL, foreign_keys, synchronous=FULL и busy_timeout задаются на
соединениях. Структуры, не требуемые для intake, добавляются по плану ниже.

| Revision | Этап | Содержимое |
| --- | --- | --- |
| 0001 foundation and intake (`5d8006aba9f9`) | 1 | Реализовано: базовые каталоги, ProjectAccess, Blob, загрузки, provenance, очередь, staging, review audit, idempotency и outbox. SQLite triggers запрещают UPDATE/DELETE Blob и UploadEvent. |
| 0002 stage1 hardening (`a7c1e2f3b4d5`) | 1 | Реализовано: provenance-колонки, `Actor.principal`, `Unit` dimension/scale + seed (m/pcs/pack/set), `UploadBatchItem.reused/state_changed_at`, `Job.lease_owner/heartbeat_at`, `ImportComponent` identity `UNIQUE(project, blob, kind, component_key)` (R-08), enum-triggers, неизменяемость `review_events`, индексы FK. Backfill: дубли компонентов схлопываются, `processing`→`running`. Downgrade не поддерживается (восстановление из backup). Проверена воспроизведением на SQLite-заглушке, не реальным Alembic. |
| 0003_procurement (`c3d4e5f6a7b8`) | 2 | ProcurementDocument/Item, MaterialMatchCandidate, provenance и review |
| 0004_project_positions (`d4e5f6a7b8c9`) | 2 | ProjectMaterialPosition; backfill существующих строк УПД, сохранение material_id |
| 0005_position_quality (`e5f6a7b8c9d0`) | 3 | QualityDocument, PositionQualityLink, PositionExport; проектные и evidence constraints |
| 0006_position_rules (`f6a7b8c9d0e1`) | 3 | Реквизиты/сроки/версии QualityDocument, MaterialQualityLink, PositionRuleSet, PositionAssessment; immutable history и project triggers |

Дальнейшие revisions ещё не назначены: SupplyLot/BatchQualityLink и приложения,
DesignDocument/Revision, поиск/FTS, факт/LotUse, рабочие документы/контексты,
комплект акта. Номер этапа не определяет номер миграции.

0006 проверена чистым запуском и обновлением заполненной копии 0005, повторным
upgrade и `alembic check`; FK-check пуст. Существующие подтверждения сохраняются.
MaterialQualityLink появляется только при новом пользовательском review с известным
material_id; миграция не создаёт прежним документам подтверждение задним числом.


Перед upgrade production: остановить writer/worker, выполнить проверенную полную
резервную копию, применить migration, integrity/FK/hash проверки. Никакого изменения
app_data вручную. Downgrade с потерей данных заменяется восстановлением отдельного
каталога из backup. Для будущих этапов SQLAlchemy metadata и новые Alembic
revisions сверяются с текущей схемой; CHECK, composed FK, triggers, indexes и
FTS reviewed вручную.

Idempotency уникальна по principal/operation/key, request_hash неизменяем.
UUID связывают восстановленные сущности без смены ID. Миграция ключей/статусов
обязана backfill существующие строки. Scale=6 проверяется на 64-bit overflow.
Текстовое raw значение и исходный blob сохраняются при любой нормализации.
