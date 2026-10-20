# Технические решения и локальные вопросы

Уточнение владельца о реестре УПД, документах позиции и её выгрузке утверждено
20.10.2026: [решение о реестре](2026-10-20-upd-registry.md).
Детали реализации правил/оценок: [B03 RuleSet](2026-10-20-position-rules.md). Действует ТЗ 1.5;
это изменение требований B02–B03 и приёмки A-17–A-19, с миграцией прежних строк.

Технический дизайн этапа 0 согласован пользователем до начала B01: подтверждены
модель данных, границы/доступ и состав этапа 1. UM-01 и локальный безопасный
режим согласованы. Решение D05 зафиксировано в baseline: облачные вызовы выключены;
MCP получает только явно выбранный проектный контекст сессии. Внешняя передача
проектных данных остаётся выключенной до отдельного решения о провайдере и scope.
D01, D06–D09 остаются pending и блокируют только отмеченные участки.

| ID | Выбор | Следствие |
| --- | --- | --- |
| C01 | Immutable Blob, один current pointer, cache отдельно | Atomic bytes и короткий DB commit; rollback N+1 |
| C02 | DesignDocument/DesignRevision и pinned revision | Новая РД вызывает review, история оснований сохраняется |
| C03 | Typed links, project FKs, lot use и allocation | Cross-project и чужие партии блокируются |
| C04 | Python/FastAPI/Pydantic/SQLAlchemy/Alembic/SQLite, ReactTS, SDK MCP | Текущие версии закреплены; библиотеки этапов 1+ добавляются по smoke-test |
| C05 | Frozen WorkContext на ревизию | Источники и allocations меняются новым draft/commit |
| C06 | SQLite persisted jobs/outbox, at-least-once | Идемпотентные apply, lease/retry, restart tests |
| C07 | Raw exact, normalized exact, затем FTS/vector fusion | Semantic match сохраняет статус candidate |
| C08 | Локальные parsers, Tesseract rus+eng, pypdfium2 processes | Cloud off, PyMuPDF по D09 |
| C09 | SDK mcp 1.30.0 API 1.x для текущего stub | v2 требует миграционного review; реальный stdio тест закрепляет совместимость выбранной версии |
| C10 | Количества сравниваются внутри материала/единицы | №8 имеет три material facts; №7 result quantity не преобразует трубу; №9 count проходок unknown |
| C11 | Project необязателен в некоторых MCP DTO только при configured session scope | Без scope PROJECT_REQUIRED; ID-only lookup проверяет project ACL |

C01–C11 согласованы как дизайн. API и MCP не объявляют извлечённые сведения
confirmed или импортированными без следующего предметного этапа и review.

| Вопрос | Baseline | Заблокированный участок | Когда нужен ответ |
| --- | --- | --- | --- |
| D01 Генерация АОСР | Внешний редактор и профиль | Встроенный генератор | Перед включением генератора |
| D05 Cloud/MCP scope | **Согласовано:** cloud off; MCP только с project-bound session scope | Реальная отправка данных провайдеру/хосту и права отдельного агента | Перед первым внешним подключением к проектным данным |
| D06 Crew policy | warning+reason в fixtures, strict как настройка | Политика рабочего проекта | Этап 5 перед применением |
| D07 RuleSet и форма | Demo RuleSet, empty/missing явно | Индикатор «достаточно» реального проекта и выбор эталона печати | Этап 3 для реальной оценки; этапы 6–7 для акта |
| D08 Corpus/стенд | Предложение Windows 11, 4 cores, 16 GB, SSD | Финальная приёмка p95/качества | До замеров этапа 4 и поставки |
| D09 Поставка/лицензии | Исходники и локальные scripts | Installer/offline bundle/PyMuPDF | Этап 9 |

## Журнал отклонений (deviation log)

| id | Отклонение | Причина |
| --- | --- | --- |
| DEV-01 | Путь blob `blobs/ab/<sha>/content` вместо `blobs/<sha>/content` | Не более 256 каталогов в корне |
| DEV-02 | Состояние job `running` вместо `processing` | Единые имена с очередью SPEC; миграция 0002 переименовывает |
| DEV-03 | `reused` — флаг элемента, а не состояние конвейера | Повтор bytes не является стадией обработки |

Вопросы D сохраняются как pending с выбранным baseline. Поля будущей decision
записи: id, state, chosen_value, rationale, actor_id, decided_at, affected_requirements.
Дальнейшая разработка локального хранения, очередей и synthetic fixtures от этих
ответов не зависит.
