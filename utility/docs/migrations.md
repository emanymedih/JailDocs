# План миграций

Этап 0 не создаёт производственную БД. Реальные Alembic revisions добавляются
по блокам и проверяются на пустой БД и предыдущей поддерживаемой версии.

| Revision | Этап | Содержимое |
| --- | --- | --- |
| 0001_foundation | 1 | Project, Zone/Alias, Discipline/ProjectDiscipline, Crew, Unit, Material/Alias, Actor/Principal |
| 0002_ingestion | 1 | Blob, UploadEvent, Batch/Item, Component, Job, ExtractionRun, Observation, Staging, ReviewEvent, IdempotencyRecord, outbox |
| 0003_procurement | 2 | ProcurementDoc/Item, MatchCandidate, provenance indexes |
| 0004_quality_design | 3 | SupplyLot, QualityDoc, material/batch links, DesignDoc/Revision |
| 0005_search | 4 | Chunk, SourceBinding, generations, FTS5; vector storage rebuildable |
| 0006_actual | 5 | ActualWork, LotUse, UnitConversion, Issue |
| 0007_workdocs | 6 | WorkingDoc/Revision/Context, allocations, material uses, typed links, Template; immutable triggers |
| 0008_completeness | 7 | RuleSet/Rule, reports, ExportJob |

Перед upgrade production: остановить writer/worker, выполнить проверенную полную
резервную копию, применить migration, integrity/FK/hash проверки. Никакого изменения
app_data вручную. Downgrade с потерей данных заменяется восстановлением отдельного
каталога из backup. До этапа 1 сформировать SQLAlchemy metadata и Alembic autogenerate;
CHECK, composed FK, triggers, indexes и FTS reviewing обязательны вручную.

Idempotency уникальна по principal/operation/key, request_hash неизменяем.
UUID связывают восстановленные сущности без смены ID. Миграция ключей/статусов
обязана backfill существующие строки. Scale=6 проверяется на 64-bit overflow.
Текстовое raw значение и исходный blob сохраняются при любой нормализации.
