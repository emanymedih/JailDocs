# Состояния и транзакции

Состояния Job, Staging, Link, Review, Index и BatchItem независимы.
Отдельный registry состояний будет расширяться вместе с миграциями.

| Объект | Переходы | Условия |
| --- | --- | --- |
| ImportJob | queued / running / needs_review / committed / failed / canceled | Lease/heartbeat; retry истёкшего running; COMMIT идемпотентен |
| UploadBatchItem | uploading / uploaded / processing / needs_review / imported / failed / canceled | Агрегат jobs; reused отдельный флаг; один сбой не отменяет пакет |
| StagingRecord | extracted / needs_review / approved / committed / rejected | Expected version; выбранные observation IDs; rejected сохраняет источник |
| Quality link | candidate / confirmed / rejected | Confirmed только owner, evidence и version |
| ActualWork | reported / confirmed | Источник или ручной actor/reason; correction увеличивает version и создаёт stale issues |
| WorkContext | draft / frozen | Frozen при commit ревизии; новые правки только через новый draft |
| WorkingDocument | draft / active / archived | Active имеет один current; archive сохраняет историю |
| Index | pending / indexing / indexed / failed | Отдельно от успешного доменного commit; degraded lexical search |

## Загрузка смешанного пакета

Выбор project и файлов создаёт batch/items. Каждый upload в своём scope проверяет
размер/MIME/hash, сохраняет оригинал, создаёт UploadEvent и source component/job.
Классификатор предлагает тип и границы в staging. Domain parser извлекает поля;
review принимает только выбранную version. Outbox индексирует raw и confirmed
данные с различимой видимостью. UI показывает progress/error/review/index отдельно.
Имя файла служит подсказкой, номер и official_title сохраняются буквально.

## Новая рабочая ревизия

1. Получить current_revision_id, context_id, version и hash.
2. Получить одноразовый upload ticket на 60 минут для principal/workdoc/size.
3. Загрузить DOCX; проверить ZIP, MIME и hash; записать immutable blob.
4. BEGIN IMMEDIATE; проверить expected current/context, principal/project и sources.
5. Проверить allocations, lot uses, units и active current суммы.
6. Заморозить draft context; создать WorkRevision; переключить current; записать outbox.
7. COMMIT. Cache и индекс могут догонять SQLite; reads используют DB current.

409 сохраняет введённые сведения и upload. До COMMIT current прежний; после
COMMIT blob и context стабильны. Rollback создаёт N+1 с новой проверкой текущих
распределений других актов. Новая РД не переписывает pinned design revision.
Content review и completeness остаются отдельными результатами.

## Неоднозначность Job и UI

Imported означает, что соответствующий доменный component закоммичен; aggregate
item становится imported, когда приняты все его обязательные компоненты.
Частично импортированный файл показывает счётчики компонентов и needs_review.
Ошибка index task не отменяет imported; UI сообщает failed/degraded индекс.
Retry не создаёт новый domain component или ReviewEvent того же решения.
