# Приёмка и fixtures

## Этап 0

Обязательные результаты: архитектура C01–C08, ERD с constraints, модели состояний,
DTO/JSON Schema/OpenAPI, 14 MCP tool schemas и stdio stub, план миграций и fixture
matrix. Технические проверки выполняются `uv run python scripts/tests.py`.
Review дизайна остаётся отдельным результатом; пустая БД и production операции
на этапе 0 отсутствуют.

Contract tests проверяют обязательный project scope, неизвестные поля,
уникальные client_item_key, критерий quality search, порядок дат, UUID,
явный expected_revision, integer versions и безопасные DOCX filenames.
Проверяются точные decimal строки, отсутствие fake success, error envelope,
OpenAPI validation, snapshot drift и реальный MCP stdio handshake/call/error.

## План последующих проверок

| Этап | Приёмка из ТЗ | Fixtures |
| --- | --- | --- |
| 1 | A-01/A-14; B-01/B-08; UM-T01/T02/T03 инфраструктура | повтор bytes, Unicode filename, corrupt container, unsafe path, restart/lease |
| 2 | A-02/A-03/A-16/A-17; B-09; UC-01 | УПД 10 строк создаёт 10 позиций реестра до review; 14 строк остаются отдельным тестом; пары СМД/СМО и FRHF/FRLS проверяют защиту от ошибочного объединения, повтор разбора сохраняет ID |
| 3 | A-04/A-05/A-18/A-19; B-02/B-05; UC-09 | документы на конкретной позиции, индикатор по действующему RuleSet, ZIP без УПД; буквальные титулы, приложения, партии A/B, две revision РД |
| 4 | A-09/B-06 | точный № сертификата, два проекта, stale index/history, degraded lexical |
| 5 | A-06/A-07/B-07 | закупка 300 м, confirmed АБК 239.9 м, КПП отдельно, warning/strict crews, unknown lot remainder |
| 6 | A-10/A-11/A-12/B-03/B-04/B-10, AOSR-01–08 | 100+139.9 allocations; excess; race commits; fault before/after COMMIT; templates и оба layout АОСР |
| 7 | A-08/A-13, UM-T05 | RuleSet серии/партии/ОКЛ, candidate не закрывает finding, selected ZIP/history |
| 8 | UC-05, B-08, UM-T05/T06 | restricted upload ticket, agent confirm forbidden, MCP-host scope |
| 9 | A-15, все UC/A/B/UM/AOSR | clean Windows install, full restore, fixed corpus/p95, orphan dry run |

Synthetic corpus использует фиктивные имена и стабильные UUID. Числа 300/239.9
относятся только к fixture; реальные 800 м из №8 хранятся в отдельном corpus.
Присутствующий в репозитории архив не служит автоматическим подтверждением
полей. CI не читает реальные акты/сертификаты и не отправляет их провайдерам.

Анонимизированные DOCX должны сохранять физические tc/p, gridSpan/vMerge,
порядок labels и разбиение дат по ячейкам; имеют собственные SHA-256.
Реальные эталоны P-AOSR-01 перечислены в SPEC, доступны только при явном выборе.
Пустой пункт 4 и unresolved references остаются отдельными findings.

Этапы закрываются наблюдаемым поведением, соответствующими unit/integration/
contract/E2E и отчётом. Этапы 0–1 подтверждены ранее; прежняя локальная приёмка
табличного среза B02 закрыла A-02/A-03/A-16. GitHub Actions Ubuntu/Windows run
`39391933600` прошёл для прежней редакции. A-17 и UC-01 редакции 1.5
реализованы и локально проверены в `docs/stages/02-registry.md`; GitHub Actions
run `39409779472` завершился успешно на Ubuntu/Windows. Первый срез B03
описан в `docs/stages/03-position-docs.md`: отдельные документы и ZIP доступны,
A-18/UC-09 частичны до RuleSet D07, партий и приложений. Ручной Windows/UI smoke остаётся.

Второй блок B03 (`docs/stages/03-position-rules.md`) покрывает настройку и
утверждение правил, сроки, серийную/системную применимость, stale-историю и
UI индикатор. `test_completeness.py` содержит 10 сценариев/вариантов, включая
переход со заполненной 0005, demo/project, agent/project ACL, idempotency,
целостность источника и неизменяемость отчётов. A-18 остаётся частичной до
SupplyLot/BatchQualityLink и обязательных приложений; РД/MCP также впереди.
