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
| 0003_procurement | 2 | ProcurementDoc/Item, MatchCandidate, provenance indexes |
| 0004_quality_design | 3 | SupplyLot, QualityDoc, material/batch links, DesignDoc/Revision |
| 0005_search | 4 | Chunk, SourceBinding, generations, FTS5; vector storage rebuildable |
| 0006_actual | 5 | ActualWork, LotUse, UnitConversion, Issue |
| 0007_workdocs | 6 | WorkingDoc/Revision/Context, allocations, material uses, typed links, Template; immutable triggers |
| 0008_completeness | 7 | RuleSet/Rule, reports, ExportJob |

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
