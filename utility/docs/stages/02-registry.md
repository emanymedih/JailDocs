# Дополнение этапа 2 — реестр позиций УПД по ТЗ 1.5

## stage_id

`02-registry`: A-17 и обновлённый UC-01 реализованы и проверены локально.
Этот отчёт дополняет исторический `02.md` после уточнения владельца.

## implemented_requirements

- Каждая извлечённая строка УПД создаёт ProjectMaterialPosition со стабильным ID
  до review, raw источником и отдельным полем material_id для подтверждённой
  общей карточки. Неполная строка остаётся видимой; повтор разбора сохраняет ID.
- Реестр проекта доступен по API и в UI; вид позиции (материал, оборудование,
  пока неизвестно) устанавливается с optimistic version и ReviewEvent. Рядом
  показан честный статус `rules_not_configured` до правил и документов B03.
- Табличные CSV/XLSX дополнены текстовым PDF с source page/line. PDF без
  извлекаемого текста даёт OCR_REQUIRED и не создаёт вымышленных строк.
  Владелец может внести строки PDF по страницам вручную; значения сохраняют
  manual FieldObservation с actor и page anchor. Source PDF открывается через
  доступ с проверкой проекта и hash.
- Тестовая пара FRHF/FRLS и СМД/СМО осталась защитой от ошибочного объединения;
  запись реестра появляется независимо от оценки совпадения.

## changed_contracts

- `POST /api/v1/procurement-documents/parse`: прежний ответ добавляет
  `registry_position_id`, `registry_kind` на строке, включая PDF.
- `POST /api/v1/procurement-documents/manual-rows`: upload_id, doc_kind,
  непустой список строк с page/name/quantity/unit/article/manufacturer;
  только owner, source остаётся неизменным.
- `GET /api/v1/project-material-positions?project_id=`,
  `GET /api/v1/project-material-positions/{id}`: позиция, источник, review и
  текущий статус документов. `PATCH /{id}` устанавливает kind с expected_version.
- `GET /api/v1/procurement-documents/{id}/file`: исходник с project ACL/hash.
  `GET /api/v1/uploads/{upload_id}/file` открывает исходник до разбора скана.
  OpenAPI snapshot обновлён; MCP snapshot без изменений.

## migrations

- `0004_project_positions`: project FK, UNIQUE(source_procurement_item_id),
  индексы, CHECK kind/review/version и триггер принадлежности проекта для
  source row/Material. Backfill создаёт запись для каждой прежней ProcurementItem,
  переносит подтверждённый material_id и provenance, сохраняя review историю.
- Чистая база: upgrade до head, повторный upgrade и `alembic check` без новых
  операций. Заполненная копия после downgrade 0003 и upgrade 0004 сохраняет
  10:10 строк/позиций и confirmed связь; foreign_key_check пуст.

## commands_run / tests_passed

- `uv run python scripts/export_contracts.py` и `uv run python scripts/tests.py`:
  Ruff, mypy strict, snapshot, pytest `67 passed`, frontend TypeScript и build.
- A-17: 10/14 строк, позиции до review, повтор те же ID, incomplete row,
  review Material сохраняет ID. Проверены PDF/страницы, ручной ввод,
  межпроектный доступ, триггер проектной принадлежности и migration backfill.
- GitHub Actions run `39409779472`: Ubuntu и Windows success.

## tests_failed / skipped / known_limits

- После исправлений локальный итоговый прогон без ошибок. GitHub Actions
  Ubuntu/Windows и ручной Windows browser smoke проверяются отдельно.
- Текстовый PDF требует повторяемой табличной шапки на странице. Сложная
  вёрстка или скан вводятся вручную после OCR_REQUIRED/ошибки разбора; OCR
  rus+eng и показатели на реальном корпусе пока не проверены. PDF anchors
  содержат страницу и строку текста; координаты bbox ещё отсутствуют.
- Классификация material/equipment устанавливается пользователем; тип
  автоматически не угадывается. Documents/RuleSet/ZIP ожидают B03.

## unresolved_D / next_stage_dependencies

- D07 для реального индикатора достаточности, D08 для OCR/performance,
  D09 для поставки. Следующий этап B03: QualityDocument,
  PositionQualityLink, оценка по правилам и экспорт подтверждающих документов
  одной позиции без УПД; затем семейства/редакции РД.
