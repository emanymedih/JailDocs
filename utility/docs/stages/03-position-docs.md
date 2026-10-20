# Этап 3 B03: первый срез документов позиции

## stage_id

`03-position-docs` — первый сквозной срез B03. Этап 3 целиком открыт.

## implemented_requirements

- QualityDocument с буквальным `official_title`, отдельной категорией и
  review_status. Загрузка файла по конкретной ProjectMaterialPosition создаёт
  PositionQualityLink `candidate`; файл переживает перезапуск и виден в реестре.
- Пользователь открывает оригинал, вводит буквальный заголовок, категорию и
  основание применимости. Подтверждение фиксирует actor, ReviewEvent,
  evidence_basis и версию связи. Другой позиции тот же источник сначала
  предлагается отдельным candidate. Смена названия уже reviewed документа
  блокируется как конфликт.
- Состояния в реестре: нет файлов, на проверке, подтверждённые файлы при
  отсутствующих правилах. Зелёный статус достаточности ещё не выводится.
- ZIP одной позиции включает её confirmed файлы и `manifest.json` с
  link/document IDs, категорией, status, версией, именем и SHA-256.
  `include_candidates=true` добавляет их в отдельную папку `candidate/`.
  УПД остаётся отдельным исходником и блокируется как QualityDocument.
  ZIP строится с проверкой source hash и ограничением размера.

## changed_contracts

- `GET /api/v1/uploads?project_id=` показывает последние 100 файлов проекта.
- `POST /api/v1/project-material-positions/{id}/documents` прикрепляет upload;
  `POST /api/v1/position-quality-links/{id}/review` подтверждает заголовок,
  категорию и evidence с `expected_version`.
- `GET /api/v1/quality-documents/{id}/file` выдаёт доступный оригинал.
- `POST /api/v1/project-material-positions/{id}/documents/export` с
  `Idempotency-Key` создаёт готовый export и возвращает 202;
  `GET /api/v1/exports/{id}` и `/file` дают manifest и ZIP.
- Позиция реестра возвращает массив `documents` и честный статус файлов.
  Обновлён OpenAPI snapshot; MCP ещё только contract stub.

## migrations

- `0005_position_quality`: QualityDocument, PositionQualityLink, PositionExport,
  project FKs, категории/статусы/обязательность evidence, индексы и триггеры
  согласованности project/component/position. Миграция 0004 сохраняется.
- Чистая база: upgrade head, повторный upgrade, `alembic check` без diff.
  Заполненный upgrade 0004 проверяется следующим прогоном CI и перед поставкой.

## commands_run / tests_passed

- `uv run python scripts/tests.py`: Ruff, mypy strict, OpenAPI/MCP snapshots,
  pytest `68 passed`, TypeScript и production build.
- Проверены candidate/confirmed, пустое evidence, запрет УПД, доступ проекта,
  idempotent export, ZIP без УПД, candidate в отдельной папке и BROKEN_BLOB.
- Повторный CI документационного коммита `9db83b1` обнаружил плавающий
  `503` в Windows при шести одновременных загрузках одинакового файла
  (run `39411664826`). Коммит `8597a17` сериализует запись одинакового
  blob в локальном процессе и увеличивает ожидание записи SQLite до 15 с;
  ошибка теста теперь показывает коды и тела всех ответов. Локально
  конкурентный тест прошёл 8 последовательных прогонов и полный набор
  `68 passed`. GitHub Actions run `39412084466` прошёл на Ubuntu и Windows.

## tests_failed / skipped / known_limits

- Локальный итоговый набор без ошибок. GitHub Actions run `39411388171`
  для коммита `6a1457e` завершился успешно на Ubuntu и Windows.
  Ручной Windows 11/browser smoke ожидает отдельной проверки.
- Заголовок, вид и evidence вводит и проверяет пользователь; OCR титула и
  приложений ещё не реализован. Структурные серия/партия/система и сроки ещё
  не оцениваются. Один PDF с УПД и сертификатом требует ручного выделения
  отдельного компонента, пока он блокируется при выгрузке.
- ZIP создаётся синхронно до ответа 202; большие пакеты ограничены 100 МиБ.
  Очередь worker и длительный progress относятся к следующему срезу.
- Список выбора загрузок ограничен 100 последними; пагинация ожидает B03.
- По этим причинам A-18 и UC-09 пока частичны. A-19 проверен для отдельного
  исходного файла и выбранной позиции; совместный PDF с УПД не экспортируется.

## unresolved_D / next_stage_dependencies

- D07: утверждённые правила состава реального комплекта, партии/системы,
  периода и обязательных приложений. Без них статус «достаточно» запрещён.
- Продолжить B03: правила позиции, документы партий и систем, приложения,
  DesignDocument/Revision и первые MCP read инструменты; затем повторить A-18
  и всю UC-09. D08/D09 остаются по прежнему графику.
