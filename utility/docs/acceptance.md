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
| 2 | A-02/A-03/A-16; B-09; UC-01 | УПД 10 строк отдельно от 14 строк; conflicting СМД/СМО, FRHF/FRLS, duplicate source rows |
| 3 | A-04/A-05; B-02/B-05 | буквальные титулы, letter с filename «отказное», приложения, партии A/B, две revision РД |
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
contract/E2E и отчётом. Этапы 0–1 подтверждены ранее; локальная приёмка этапа 2
закрывает A-02/A-03/A-16 и UC-01 на синтетических fixtures. GitHub Actions Ubuntu/Windows
run `39391933600` прошёл; ручной Windows/UI smoke остаётся перед поставкой. A/UC/UM/AOSR
последующих этапов остаются планом.
