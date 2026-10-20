# Техническое задание на разработку утилиты ИД

Единая рабочая редакция 1.4 от 20.10.2026.

## 1 Назначение и статус редакции

Техническое задание на разработку локальной утилиты ИД. Единая рабочая редакция 1.4 от 20 октября 2026 года. Получатель задания — Claude Code или другой исполнитель разработки.

Цель: дать пользователю и ИИ проверяемый контекст по закупке, материалам, партиям, документам качества, фактическому монтажу, РД и рабочим DOCX. Система должна помогать искать источники, проверять комплектность и безопасно обновлять рабочую ИД.

### Критическая оценка предыдущей подачи

Смысл исходного ТЗ был передан достаточно полно. Его сильные стороны — разделение закупки и факта, буквальный official_title, подтверждение применимости и неизменяемые исходники. При объединении выявилась структурная проблема: исходные правила и поправки повторялись, а читателю приходилось самостоятельно выбирать действующую формулировку.

- Однозначность исполнения требовала улучшения: две модели current, изменяемые связи акта и общее ожидание согласований создавали несколько трактовок.
- Ядро терялось среди перечней экранов и библиотек. Его нужно описать до UI, RAG и транспортов интеграции.
- Порядок этапов требовал уточнения: provenance и очередь нужны вместе с импортом, РД нужна до её индексации, backup нужен до наполнения БД.
- Связь требований с тестами была неполной. Нужны обязательный результат каждого блока, зависимости и условия остановки.

### Что изменено в этой редакции

Требования сведены к одной формулировке. Технические решения C01–C08 зафиксированы в проектной редакции; продуктовые вопросы D сохранены отдельно. Замечания T имеют ссылку на исправление и проверку. Добавлена неизменяемая версия контекста акта, исправлены загрузка файлов MCP и учёт объёмов при смене ревизии.

Этот документ и его текстовая версия содержат одну спецификацию. Редакция 1.4 включает редакцию 1.3 и единый способ загрузки документов UM-01, выбранный пользователем. Она заменяет конкурирующие формулировки прежних версий. Подтверждение заказчиком вопросов D не зафиксировано; технический выбор автора редакции не обозначается как согласование пользователя.

### Предел готовности

ТЗ подготовлено к проектированию и последовательной реализации. Работоспособность приложения, качество OCR на реальных файлах, совместимость MCP клиента и производительность ещё предстоит проверить. Приложение на основании этого документа пока не реализовано.

## 2 Инструкция исполнителю Claude

Обязательные требования находятся в разделах 3–4 и 8–28. Основной способ загрузки и его приёмка заданы в разделах 36–37. Блок согласований находится в разделе 5, замечания — в разделах 6–7. Матрица исходного ТЗ — в разделе 29. Эта структура задаёт порядок чтения и исполнения.

- Сначала прочитать спецификацию полностью. Вернуть перечень инвариантов R, функциональных блоков B и вопросов D, влияющих на ближайший этап. Production-код на этом шаге отсутствует.
- Разделы 32–35 обязательны для работы с предоставленными формами АОСР: профиль, поля, замечания и приёмка. Подготовить этап 0: ERD, выбранные реализации библиотек, контракты DTO/OpenAPI/MCP, модель состояний, миграционный план и журнал C/D. Использовать решения этой редакции; отклонения объяснять через конкретное требование.
- До реализации показать один технический дизайн для согласования. Вопросы D ограничивают только указанный в них участок. Независимую проверку контрактов и подготовку fixtures продолжать.
- Работать по этапам раздела 26. В начале этапа назвать входные зависимости, реализуемые требования и тесты. В конце приложить запуск, миграции и результаты проверок.
- Доменную логику размещать в services/domain. REST, MCP и React остаются адаптерами. Внешний LLM в автоматических тестах заменять deterministic fixture.
- Любое извлечённое значение связывать с источником либо ручным событием. Запрещены вымышленные реквизиты и повышение candidate до confirmed по сходству названий.
- Завершённость блока доказывать поведением и тестом. Наличие endpoint, экрана или таблицы само по себе не завершает бизнес-сценарий.
- Изменять требования через журнал решений: причина, затронутые ID, принятое правило, миграция и тест. Обнаруженное новое противоречие локализовать; не подменять его молчаливым предположением.

Python-код использует type hints, Pydantic/dataclasses для контрактов, явные доменные исключения и проходит mypy либо pyright. Frontend проходит TypeScript typecheck. Команда tests включает соответствующие проверки.

### Формат отчёта этапа

```text
stage_id; implemented_requirements; changed_contracts;
migrations; commands_run; tests_passed/failed/skipped;
known_limits; unresolved_D; next_stage_dependencies
```

### Условия остановки конкретной операции

Остановить изменение при чужом проекте, конфликте ревизии, отсутствии требуемого evidence, противоречащем техническом признаке при подтверждении match, повреждённом blob либо превышении разрешённого распределения. Вернуть предметную ошибку и сохранить введённые данные. При неизвестной партии или реквизите разрешено сохранить черновые сведения с issue; полнота комплекта при этом не повышается.

Начальный запрос Claude: «Прочитай редакцию 1.4. Верни дизайн этапа 0, цепочку зависимостей и вопросы ближайшего этапа. Для каждого отклонения укажи ID требования. Реализацию начинай после согласования дизайна».

## 3 Ядро утилиты и обязательные правила

Ядро — согласованные структурированные данные и связи: immutable файл, логический источник, проверенные поля, материал/партия, факт исполнения и версия контекста рабочего документа. SQLite хранит структурированную истину. Текстовый и векторный поиск дают проверяемые ссылки на источники.

| ID | Обязательное правило |
| --- | --- |
| R-01 | official_title выводится буквально по содержимому документа. internal_category хранится отдельно. «Паспорт», «Паспорт качества», информационное и отказное письма различаются. |
| R-02 | Закупка и монтаж — отдельные величины. Количество в акте берётся из явно распределённого confirmed ActualWork. |
| R-03 | Факт всегда имеет project и zone. Общая закупка не распределяется автоматически между АБК, КПП и другими зонами. |
| R-04 | У факта сохраняются бригада и источник. Суммы всегда имеют явные фильтры зоны, раздела, периода и единиц. |
| R-05 | Серийная применимость, документ партии и системное основание имеют отдельные связи и требования. |
| R-06 | Confirmed применимость требует evidence и review пользователя. Сходство и score формируют candidate. |
| R-07 | Все загруженные исходники и bytes ревизий неизменяемы. Обновление DOCX создаёт новую ревизию. |
| R-08 | Один SHA-256 соответствует одному blob. Повтор импорта того же компонента в проекте не создаёт новый доменный документ. |
| R-09 | У active WorkingDocument один current_revision_id. Файл, контекст и история определяются этим указателем. |
| R-10 | Неизвестное значение хранится null/unknown с причиной. Номер, дата, партия, лист РД, должность и подпись не придумываются. |
| R-11 | RAG не создаёт confirmed связи и не закрывает комплектность. Исторические и candidate результаты имеют отдельные признаки. |
| R-12 | Каждое автоматически извлечённое поле имеет provenance; ручное значение и подтверждение имеют actor и время. |

Core acceptance: файл можно загрузить повторно, связать со строкой закупки и материалом, подтвердить документ качества, записать факт в нужной зоне, получить current DOCX и обновить его без потери истории. Все переходы объяснимы по сохранённым источникам и review событиям.

## 4 Рабочие блоки и границы продукта

| ID и блок | Результат пользователя | Зависимость |
| --- | --- | --- |
| B01 Хранение и происхождение | Единое окно смешанной загрузки UM-01, дедупликация, staging, review, очередь, источники, backup. | Основа всех блоков. |
| B02 Закупки и материалы | Строки УПД/счёта/накладной; raw реквизиты; несколько кандидатов; создание/подтверждение Material. | B01. |
| B03 Качество партии и РД | Официальные заголовки, evidence, серийные/партийные/системные связи; семейства и редакции РД. | B01–B02. |
| B04 Фактические объёмы | Факт по зоне/разделу/бригаде/периоду, использованные партии и unknown remainder. | B01–B03. |
| B05 Рабочая ИД | Current DOCX, контекст по факту и РД, история, обновление, rollback, templates и reference examples. | B01–B04. |
| B06 Комплектность и экспорт | Версионированные правила, findings, реестр XLSX, выбранные документы и ZIP manifest. | B03–B05. |
| B07 Поиск | Точные номера и артикулы, FTS5, семантические фрагменты с provenance и строгими фильтрами. | B01 и готовые источники. |
| B08 UI REST MCP | Единые операции доменных сервисов, локальный интерфейс и доступ агента к разрешённым данным. | Развиваются вместе с B01–B07. |

Обязательная общая точка входа — окно «Загрузить документы» с выбором объекта, drag-and-drop/выбором файлов и смешанным пакетом. Подробный сценарий и критерии UM-01 — разделы 36–37.

### Объём первой версии

- Один локальный пользователь, Windows 11 baseline, несколько изолированных проектов в одной установке. Общая межпроектная библиотека серийных документов остаётся расширением.
- Импорт PDF, DOCX, изображений для OCR; XLSX/CSV индексируются как источники и реестры. Структурированное извлечение закупки проходит review.
- Хранение и получение рабочего DOCX, обновление внешним редактором/агентом, восстановление ревизии, ручной подбор подтверждённых источников.
- Рабочий реестр качества в XLSX и ZIP/папка связанных файлов. DOCX реестр допускается отдельным шаблонным экспортом после фиксации требований к форме.

### Граница автоматизации

Система не учитывает подписанные юридические экземпляры, ЭЦП, маршруты сдачи, складские остатки и бухгалтерские проводки. Автозаполнение АОСР из полей, визуальный diff DOCX, шильдики, облачная синхронизация и интеграция Word/Explorer относятся к расширениям. Инженерная применимость ОКЛ и других комплексных решений подтверждается пользователем с evidence.

## 5 Блок согласований

Здесь находятся только решения, влияющие на продукт, эксплуатацию или применение к реальному проекту. Ответ пользователя по ним пока не зафиксирован. Значение baseline описывает вариант для разработки и синтетических тестов. Статус согласования хранится отдельно.

| ID и участок | Что требуется решить | Baseline и блокируемый участок |
| --- | --- | --- |
| D01 Границы генерации | Включать ли встроенное заполнение АОСР в первую версию. | Рекомендация: хранение, профиль извлечения АОСР и внешнее редактирование. Автогенерация ждёт отдельного решения; ядро и версии реализуются. |
| D05 Облачные провайдеры | Разрешённые extraction/embedding провайдеры и категории передаваемых данных; разрешение передачи контекста MCP хосту. | Внутренний cloud выключен. Локальные parsers/OCR и embeddings. Блокируется отправка наружу до выбора настройки. |
| D06 Бригада и зона | Warning с причиной override или строгий запрет. | Для fixtures warning + reason; strict режим обязателен как настройка. Применение в рабочем проекте использует его политику. |
| D07 Правила реального проекта | Для каких групп нужны серийные, партийные и системные документы; обязательные реквизиты/приложения и severity. | В поставке есть демонстрационный RuleSet. Оценка реального комплекта требует утверждённого проектного RuleSet. Вопросы по трём АОСР перечислены в разделе 34. |
| D08 Стенд и корпус | Размер корпуса файлов и chunks, оборудование и допустимая задержка. | Предлагается стенд и p95 из раздела 28. Финальная приёмка производительности зависит от согласованного профиля. |
| D09 Поставка и лицензии | Форма распространения, офлайн пакет OCR/модели, включение PyMuPDF и installer. | Исходный код и локальные скрипты. Выбранные лицензии и зависимости проверяются до сборки installer. |

### Технически определённые вопросы предыдущего реестра

| Прежний ID | Решение этой редакции | Основание |
| --- | --- | --- |
| D02 | Перенесён в C01: immutable Blob, единый current и rollback новой ревизией. | Предотвращает расходящиеся состояния и потерю обновлений. |
| D03 | Перенесён в C02: pinned РД и неизменяемый контекст каждой ревизии. | Сохраняет основание ранее подготовленного акта. |
| D04 | Перенесён в C03: партии, typed links и распределение факта. | Позволяет проверить паспорт фактической партии и объём акта. |

C01–C08 — проектный технический выбор этой редакции, готовый к включению в дизайн этапа 0. Отметка «согласовано заказчиком» по этим решениям не создана. Запись результата D: decision_id, state, chosen_value, rationale, actor_id, decided_at, affected_requirements. Вопрос блокирует только указанный участок.

## 6 Блок замечаний к модели данных

Статус T01–T15: исправление внесено в спецификацию; реализация и проверка ещё не выполнены. Закрытие замечания требует указанного теста. Здесь проблема не дублирует нормативное правило: итоговое правило находится по ссылке в последнем столбце.

| ID | Проблема предыдущей формулировки | Исправление и проверка |
| --- | --- | --- |
| T01 | Факт не связан с использованной партией. | ActualWorkLotUse и unknown remainder; раздел 13, B-02. |
| T02 | Ссылка на факт не задаёт количество в конкретном акте. | WorkActualAllocation + WorkMaterialUse в контексте ревизии; раздел 14, B-03. |
| T03 | Два поля current и незащищённое одновременное обновление. | Один current_revision_id, active/draft, compare-and-swap; разделы 14 и 18, B-04. |
| T04 | Универсальная business link не имеет обычного FK к целевой таблице. | Typed таблицы с FK RESTRICT и CHECK; разделы 14–15, A-14. |
| T05 | Новая РД могла менять основание старого акта. | Pinned DesignRevision и snapshot; раздел 15, B-05. |
| T06 | Срок документа смешан со статусом подтверждения. | Derived validity по дате/интервалу, link lifecycle отдельно; разделы 12 и 20. |
| T07 | Одна строка УПД хранит только одного кандидата. | MaterialMatchCandidate с factors/conflicts/version; разделы 11 и 16, A-03. |
| T08 | Недостаточно данных о происхождении и подтверждающем лице. | ExtractionRun, FieldObservation, ReviewEvent; actor берётся из principal; раздел 10, A-16. |

### Дополнительная проверка собственных решений

При повторной оценке выявлен ещё один риск: изменяемые связи карточки АОСР могли расходиться с bytes current DOCX. C05 устраняет его через отдельный WorkContext. Редактирование контекста создаёт draft; новая WorkRevision замораживает выбранный контекст в одной транзакции. Старые ревизии продолжают ссылаться на прежний контекст.

Правила распределения относятся к текущим версиям документов. Исторические ревизии не увеличивают активную сумму. Корректировка неверного исходного факта допускается с review и issue для затронутых актов; система сохраняет достоверные исправленные сведения.

## 7 Блок замечаний к исполнению задания

| ID | Проблема предыдущей формулировки | Исправление и проверка |
| --- | --- | --- |
| T09 | Очередь, retry и согласованность индекса упомянуты без контракта. | Persisted jobs, lease, outbox и повторяемый commit; разделы 10, 16 и 19, B-01/B-09. |
| T10 | Hash файла и идентичность логического документа смешаны. | Blob уникален глобально; ImportComponent уникален в проекте по blob/kind/component_key; разделы 10–12. |
| T11 | Создание из шаблона и автогенерация имеют разный статус MVP. | Граница D01; копия становится draft с content_review_required, генератор вынесен за MVP; разделы 4 и 15. |
| T12 | MCP file не определяет транспорт и полномочия загрузки. | prepare_work_upload, одноразовый URL, upload_id и expected_revision_id; разделы 18 и 23. |
| T13 | Копия без исходников могла называться восстановимой. | Полный snapshot БД и достижимых blobs; metadata-only помечается incomplete; раздел 25, A-15. |
| T14 | Не заданы точность количеств и перевод единиц. | Decimal строки, scaled integer, подтверждённая конверсия; раздел 13, B-07. |
| T15 | 50 000 файлов/chunks и RRF не задают точную приёмку поиска. | Два корпуса, p95 и exact tier до RRF; разделы 19 и 28, A-09. |

### Что улучшено в порядке подачи

- Одна нормативная формулировка заменяет чтение основного текста вместе с конкурирующей поправкой.
- Сначала заданы ядро, инварианты и выходы блоков. Затем идут поля, переходы и только после них UI/API/MCP.
- Открытые продуктовые вопросы имеют локальную границу блокировки. Технические решения имеют причины и проверку.
- В каждом этапе есть готовый пользовательский результат и конкретные тесты. Измеримые ограничения отделены от непроверенных ожиданий.

### Оставшиеся ограничения задания

Синтетические fixtures проверяют бизнес-правила. Для оценки реального OCR и парсинга нужны обезличенные примеры УПД, сертификатов с приложениями, РД и рабочих DOCX. Пакет тестов, время обработки и процент исправленных полей фиксируются на выбранном корпусе. Задание не обещает автоматическое доказательство соответствия произвольного текста DOCX всем структурированным данным.

## 8 Архитектура и технические решения

Локальный модульный монолит: FastAPI + SQLite + file store, отдельный worker и React UI. MCP stdio использует общий API. Обработка файлов, OCR и embeddings выполняются вне долгих write транзакций. SQLite WAL рассчитан на локальный диск; snapshot создаётся через Backup API [S1, S2].

SQLite: journal_mode=WAL, foreign_keys=ON на каждом соединении, synchronous=FULL, busy_timeout=5000 мс; регулярный checkpoint. Долгая обработка файлов выполняется вне write транзакции.

React UI и MCP adapter вызывают FastAPI/services. Сервисы управляют SQLite и Blob store; worker читает persisted jobs, исходники и обновляет SQLite/FTS5/LanceDB. Подробности C01–C08 заданы текстом.

| ID | Решение и причина |
| --- | --- |
| C01 | Один immutable Blob store и current_revision_id. current.docx — cache. Файл выдаётся по DB указателю. |
| C02 | DesignDocument отделён от DesignRevision; акт закрепляет конкретную revision. |
| C03 | Партийные и фактические связи типизированы; суммы и project scope проверяются сервисами и FK. |
| C04 | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, SQLite/FTS5, LanceDB, React/TypeScript/Vite/TanStack Query, официальный Python MCP SDK. |
| C05 | Контекст WorkRevision неизменяем. UI изменения создают новый draft контекста. |
| C06 | Jobs/outbox в SQLite; at-least-once обработка и идемпотентное доменное применение. |
| C07 | Точные raw/normalized индексы имеют приоритет над FTS/vector fusion. |
| C08 | pdfplumber/pdfminer.six, python-docx, openpyxl; OCR Tesseract rus+eng. PDF raster для OCR — pypdfium2 в отдельных процессах [S7]. PyMuPDF — опция после решения по лицензии [S6]. |

Версии пакетов фиксируются lockfiles после smoke-test Windows 11. Embedding provider подключаемый; multilingual-e5-small — кандидат для сравнительной проверки, выбор модели не доказан заранее. Без embeddings остаётся lexical поиск с видимым degraded статусом. Cloud extraction/embeddings выключены до D05.

## 9 Каталоги и материалы

Общие типы: UUID PK; UTC datetime created_at/updated_at; row_version integer для изменяемых карточек. FK включены для каждого соединения. Enum задаются кодом и миграционными CHECK; справочники имеют стабильные коды. Обозначение ? означает nullable. Все дополнительные поля ниже входят в схему; отдельный исходный файл для восстановления модели не требуется.

| Сущность | Поля и ограничения |
| --- | --- |
| Project | id, name, code?, description?, settings_json. Name обязателен; settings версионируются. Project задаёт зону данных и политики. |
| Zone / ZoneAlias | Zone: id, project_id, name, code. UNIQUE(project_id, code). Alias: id, zone_id, alias, normalized_alias; уникален внутри zone. |
| Discipline / ProjectDiscipline | Discipline: id, code UNIQUE, name. ProjectDiscipline: project_id, discipline_id, UNIQUE пары. Факты используют разрешённый раздел проекта. |
| Crew | id, project_id, name, notes?, allowed_zone_id?. Составной FK сохраняет принадлежность zone проекту. null allowed_zone означает отсутствие ограничения. |
| Material | id, project_id, canonical_name, manufacturer?, brand?, model?, article?, unit_id, material_group, technical_identity JSON, notes?, is_active, review_status, provenance_map. canonical_name сохраняет техническую идентичность; raw названия находятся у источников. |
| MaterialAlias | id, material_id, alias, normalized_alias, source enum manual/upd/rd. UNIQUE(material_id, normalized_alias). Артикул сам по себе не уникален между производителями/исполнениями. |
| Unit | id, code, display_name, dimension, allowed_scale. Отдельные коды м, шт., уп., компл.; упаковка не имеет скрытого коэффициента к метрам. |
| LocalActor / API principal | LocalActor: id, display_name, is_active. Отдельные principal owner_ui и agent. Actor подтверждения определяется аутентификацией. Параметр JSON confirmed_by не даёт прав подтверждения. |

### Нормализация

Сохранять raw и normalized отдельно. Для поиска можно унифицировать x/х/×, десятичный разделитель, Unicode dash и лишние пробелы. Значимые FRHF, FRLS, (А), Cat.5e, исп.12, PR.012031 не удаляются. Raw exact article match получает высший приоритет. Смешение латиницы и кириллицы корректируется только в поисковом представлении.

### Изоляция проектов и удаление

Material, QualityDocument, Template и все доменные связи имеют project scope; общие Discipline и физические Blob допускаются на уровне установки. Проверка доступа к blob идёт через разрешённую логическую сущность. Архивирование сохраняет ссылки. Обычное удаление связанной карточки или blob запрещено; explicit detach сначала показывает последствия и требует подтверждения.

## 10 Файлы импорт и происхождение

| Сущность | Поля и ограничения |
| --- | --- |
| Blob | id, sha256 UNIQUE, mime_type, size_bytes, storage_path UNIQUE, original_filename, created_at. Путь относительный; user filename не управляет физическим путём. |
| UploadEvent | id, project_id, blob_id, display_name, purpose, target_id?, principal_id, created_at. Повтор загрузки создаёт событие; bytes дедуплицируются. |
| ImportComponent | id, project_id, blob_id, kind, component_key, physical_page_ranges, display_name. UNIQUE(project_id, blob_id, kind, component_key). Whole-file key стабилен; ручное деление PDF создаёт компоненты по выбранным страницам. |
| StagingRecord | id, component_id, version, extraction_run_id, proposed_fields JSON, raw_tables JSON, state, errors JSON. Проверенные и новые proposed значения не смешиваются. |
| ExtractionRun | id, blob_id, component_id, method, parser_or_model, version/revision, parameters JSON, started_at, finished_at?, state. Повторный запуск создаёт новую generation. |
| FieldObservation | id, extraction_run_id?, component_id?, record_key, field_path, raw_value?, value JSON, method, confidence?, anchor JSON, snippet?, missing_reason?, actor_id?, created_at. Manual требует actor; автоматическое извлечение требует source. |
| ReviewEvent | id, actor_id, principal_id, action, subject_type/id, accepted_observation_ids, expected_version, reason?, assisted_by?, created_at. История не редактируется. subject ссылки валидируются сервером. |
| ImportJob / IndexTask | id, kind, target_id, status, attempt, lease_owner?, lease_until?, heartbeat?, progress, error_code?, retryable, created_at. Outbox создаётся в транзакции доменного изменения; обработка идемпотентна. |

Provenance_map у доменной записи связывает field_path с FieldObservation.id и ReviewEvent.id. Структура JSON валидируется DTO и integrity checker; observation принадлежит указанному компоненту/записи. Эти ссылки являются аудиторскими данными. Основные business связи используют обычные типизированные FK.

PDF anchor: physical_page, printed_sheet?, bbox в PDF points с началом слева сверху, page size и rotation, table_id/row_key при наличии. DOCX: blob revision и paragraph/table/cell anchor; CSV/XLSX: sheet/row/cell. Null значение сохраняет причину missing/unreadable; низкий confidence не превращается в факт автоматически.

После rerun показывать diff observations; вручную подтверждённые значения изменяются только отдельным review. Переклассификация или новое деление уже импортированного PDF проходит проверку последствий. Source row keys сохраняются для одинаковых строк одного компонента; смена segmentation не создаёт незаметные дубликаты.

## 11 Закупки и сопоставление материалов

| Сущность | Поля и ограничения |
| --- | --- |
| ProcurementDocument | id, project_id, component_id UNIQUE, blob_id (derived из component), doc_kind UPD/invoice/delivery_note, number?, doc_date?, supplier?, buyer?, extraction_status new/parsed/reviewed/error, provenance_map. Исходный файл всегда доступен. |
| ProcurementItem | id, procurement_document_id, source_row_key, line_no?, raw_name, raw_article?, raw_manufacturer?, quantity_scaled?, unit_id?, raw_quantity?, raw_unit?, material_id?, match_status unmatched/candidate/confirmed/rejected, review_status, provenance_map. UNIQUE(document_id, source_row_key). |
| MaterialMatchCandidate | id, procurement_item_id, material_id, score, factors JSON, blocking_conflicts JSON, matcher_version, decision candidate/confirmed/rejected, review_state. UNIQUE(item_id, material_id, matcher_version). |
| SupplyLot | id, project_id, material_id, procurement_item_id?, lot_number?, manufacture_date?, length_or_qty_scaled?, unit_id, notes?, provenance_map. Номер партии может быть неизвестен; номер не считается глобально уникальным. |

### Процесс и результат B02

Парсер сохраняет каждую исходную товарную строку, её количество, единицу, код/артикул и изготовителя. При ошибке отдельного поля строка остаётся incomplete и не участвует в подтверждённых суммах. Review полей и подтверждение material match — разные действия. Непривязанная позиция видна в очереди unmatched; её приобретённое количество не исчезает из исходного УПД.

material_id строки означает только confirmed match. Несколько candidate хранятся в MaterialMatchCandidate. Подтверждение существующей карточки или создание новой из строки атомарно сохраняет material_id и ReviewEvent. Новая каноническая карточка подтверждается пользователем; raw_name остаётся исходным.

### Explainable matching

| Фактор | Вес baseline | Поведение |
| --- | --- | --- |
| Артикул | 0.40 | Raw exact выше normalized. Производитель и признаки проверяются отдельно. |
| Производитель/бренд | 0.20 | Проверенные aliases допустимы. |
| Модель/марка | 0.20 | Сохранять исполнение и суффиксы. |
| Технические признаки | 0.15 | Сечение, пары, диаметр, размер, категория. |
| Семантическое название | 0.05 | Дополнительный фактор. Сходство не подтверждает равенство. |

Score — эвристический балл, который не считается калиброванной вероятностью. Отсутствующий фактор показывается как unknown; его вес не перераспределяется скрыто. Конфликт СМД/СМО, FRHF/FRLS, артикула или исполнения сохраняется независимо от score. Baseline auto-confirm выключен.

Результат: пользователь видит все строки, может открыть источник, объяснить match, подтвердить или отклонить его и видеть закупки материала по документам. Ни закупка, ни спецификация РД автоматически не создают ActualWork.

## 12 Документы качества и применимость

| Сущность | Поля и ограничения |
| --- | --- |
| QualityDocument | id, project_id, component_id UNIQUE, blob_id (derived из component), official_title?, internal_category, document_number?, issue_date?, valid_from?, valid_to?, issuer?, manufacturer?, applicant?, scope_text?, review_status new/reviewed/needs_review, provenance_map. Исходные extraction данные находятся в observations. |
| MaterialQualityLink | id, project_id, material_id, quality_document_id, relation_scope series/batch/system/other, status candidate/confirmed/rejected, evidence_basis, evidence_observation_ids, review_event_id?, confirmed_at?. UNIQUE(material_id, quality_document_id, relation_scope). |
| BatchQualityLink | id, project_id, batch_id, quality_document_id, status candidate/confirmed/rejected, evidence_basis, evidence_observation_ids, review_event_id?, confirmed_at?. UNIQUE(batch_id, quality_document_id). |
| Internal category | certificate, declaration, passport, quality_passport, information_letter, refusal_letter, sgr, technical_description, other. Enum не подменяет official_title. |

### Буквальный заголовок и приложения

До review official_title может быть null с OFFICIAL_TITLE_UNCERTAIN. Для reviewed требуется подтверждённый заголовок. Регистр и слова сохраняются; отображение переносов строк может меняться без переименования. Имя файла и internal_category не определяют official_title. Несколько документов в одном PDF имеют отдельные ImportComponent; приложение относится к своему компоненту.

Проверка применимости читает титул и приложения. Evidence содержит конкретный артикул, модель, производителя, диапазон сечений, страницу или строку перечня. OCR поле с низкой уверенностью показывается рядом с оригиналом. Подтверждение без evidence возвращает EVIDENCE_REQUIRED. AI principal не имеет права ручного подтверждения применимости.

### Серийный партийный и системный документ

Серийный документ связывается с Material. Партийный — с конкретным SupplyLot через BatchQualityLink; общий material link не закрывает обязательность паспорта использованной партии. Системный документ хранит relation_scope=system и отдельное ручное основание выбранного решения. Применимость ОКЛ не распространяется автоматически на все кабели и крепления.

### Проверка даты

Validity вычисляется относительно reference_date либо интервала работ: valid, expired, future, unknown. Историческая проверка использует даты применения; общий каталог — текущую дату. Границы интервала работ проверяются полностью. При отсутствии необходимых дат результат unknown; severity задаёт RuleSet. Link status сохраняется при изменении даты проверки. Date policy и ссылка на evidence возвращаются в ответе.

Результат B03: карточка материала показывает confirmed документы отдельно от candidates, official_title, scope, evidence и validity. Документ находится по точному номеру и по подтверждённой связи; можно открыть страницу основания.

## 13 Фактические объёмы и единицы

| Сущность | Поля и ограничения |
| --- | --- |
| ActualWork | id, project_id, zone_id, discipline_id, crew_id?, work_type, material_id?, quantity_scaled, unit_id, start_date?, end_date?, source_kind installer_report/executive_scheme/measurement/user_confirmed, source_blob_id?, status reported/confirmed, notes?, provenance_map, row_version. |
| ActualWorkLotUse | id, project_id, actual_work_id, batch_id, quantity_scaled, unit_id. Совпадают проект, материал и совместимые единицы факта/партии. Сумма известных партий не превышает количество факта. |
| UnitConversion | id, project_id, from_unit_id, to_unit_id, material_id?, factor_decimal, evidence, review_event_id, version, is_active. Конверсия явная и версионируемая. |
| Issue | id, project_id, code, severity, affected_type/id, basis_version, state open/resolved, evidence?, resolution?, actor/time?. Issue хранит конфликт, который нельзя устранить предположением. |

ActualWork требует quantity > 0; если обе даты заданы, start_date ≤ end_date. Перед сменой current для каждого факта сумма quantity_basis по всем новым active current контекстам должна быть ≤ confirmed quantity факта. Аналогично проверяется сумма по каждому lot use; прежний current того же акта исключается из расчёта. Supporting и history в эти суммы не входят.

### Точные количества

API принимает decimal строкой, например "239.9". Baseline хранения — signed 64-bit scaled integer со scale=6: 239,9 м хранится как 239900000. Переполнение или превышение допустимой точности даёт QUANTITY_PRECISION_ERROR; округление без review запрещено. Unit задаёт allowed_scale; штуки по умолчанию целые.

Преобразование уп./компл. в м/шт. требует подтверждённого коэффициента, материала, источника и версии. Исходные raw quantity/unit сохраняются. Отрицательные и нулевые строки закупки проходят отдельный review; корректировочный учёт не достраивается автоматически.

### Три раздельных величины

- Закуплено по материалу: reviewed строки закупки с confirmed material_id, сгруппированные по совместимым единицам. Непривязанные строки показываются отдельно.
- Установлено: confirmed ActualWork с фильтрами зоны, раздела, периода и бригады. Reported отображается отдельной суммой.
- Включено в акт: quantity_basis распределения его current WorkContext. Supporting ссылки не прибавляют количество.

Неизвестная партия оставляет unknown remainder = количество факта минус сумма известных lot uses. Если правило требует паспорт партии, остаток создаёт issue. Автоматического распределения закупки между зонами и автоматического списания поставок нет. Разница 300 м закупки и 239,9 м факта сама по себе не является ошибкой и не считается складским остатком.

Конфликт бригады/зоны обрабатывается политикой D06. Ручной факт требует actor/reason; пустой источник не становится доказанным монтажом. Исправление confirmed факта сохраняет ReviewEvent и увеличивает row_version; затронутые контексты становятся stale. Известное противоречие создаёт BLOCKER до повторной проверки актов.

## 14 Рабочий документ и контекст ревизии

C05: bytes файла и набор структурированных оснований фиксируются вместе. Изменение draft контекста не меняет источники уже сохранённого current DOCX.

WorkingDocument имеет много WorkRevision и один current для active. WorkRevision ссылается на frozen WorkContext. WorkContext имеет WorkActualAllocation; allocation ссылается на ActualWork. WorkMaterialUse детализирует allocation и может ссылаться на ActualWorkLotUse того же факта. Lot use связывает ActualWork и SupplyLot. Исторические контексты не участвуют в активной сумме.

| Сущность | Поля и ограничения |
| --- | --- |
| WorkingDocument | id, project_id, zone_id?, discipline_id?, doc_type AOSR/input_control/equipment_act/register/protocol/other, number?, title, state draft/active/archived, current_revision_id?, template_id?, is_reference_example, notes?, row_version. |
| WorkRevision | id, working_document_id, revision_no, blob_id, context_id, parent_revision_id?, restored_from_id?, created_at, created_by user/ai/import, principal_id, change_note, content_review_status. UNIQUE(workdoc_id, revision_no). |
| WorkContext | id, working_document_id, version, state draft/frozen, base_revision_id?, source_versions JSON, facts_snapshot JSON, act_content_snapshot JSON?, created_by/time, row_version. Frozen значения и строки связей неизменяемы. |
| WorkActualAllocation | id, context_id, actual_work_id, role quantity_basis/supporting, quantity_scaled?, unit_id?. Quantity обязателен для quantity_basis. Факт, зона, раздел и проект согласованы с документом. |
| WorkMaterialUse | id, allocation_id, material_id, actual_work_lot_use_id?, quantity_scaled, unit_id. Ссылка на lot use принадлежит тому же ActualWork. Детализация совпадает с распределённым количеством; unknown партия явная. |

Current принадлежит своему WorkingDocument: составной FK и CHECK active/current. is_current вычисляется. Черновая карточка без файла имеет draft. Project документа неизменяем; zone/discipline active документа меняются только новой ревизией и фиксируются в snapshot. Суммы считаются по контекстам текущих active ревизий. История ревизий не создаёт повторный учёт количества.

## 15 РД шаблоны и типизированные связи

| Сущность | Поля и ограничения |
| --- | --- |
| DesignDocument | id, project_id, discipline_id, cipher, title, current_revision_id?, notes?, row_version. Это семейство РД; UNIQUE(project_id, discipline_id, cipher). |
| DesignRevision | id, design_document_id, revision_label?, blob_id, issue_date?, review_status, notes?, provenance_map. Печатный номер листа и физическая страница хранятся отдельно в anchors. |
| Template | id, project_id, name, doc_type, blob_id, rules_json, is_active, review_status. Форма и требования пользователя задаются здесь; отсутствующие реквизиты не дописываются. Версионируемый профиль P-AOSR-01 и различия layout variants описаны в разделах 32–33. |
| WorkMaterialLink | id, context_id, material_id, role, notes?. Явная связь материалов, в том числе без количественного распределения. |
| WorkDesignLink | id, context_id, design_revision_id?, relation basis/supporting, sheet_refs JSON?, pending_reason?. CHECK: заполнены revision или pending_reason. Чужая или автоматически заменённая редакция исключается. |
| WorkQualitySelection | id, context_id, material_id, batch_id?, material_quality_link_id?, batch_quality_link_id?, role. CHECK: ровно один link FK. Выбранная связь относится к материалу/партии этого контекста. |
| WorkSupportingBlob | id, context_id, blob_id, relation attachment/basis/supporting, display_name, notes?. Для схем и иных подтверждающих файлов. |
| WorkDocumentRelation | id, context_id, target_workdoc_id, target_revision_id?, relation uses/example/supporting, notes?. Example закрепляет конкретную revision; cross-project ссылки запрещены. |

### РД и изменение основания

Импорт новой DesignRevision сохраняет предыдущую; current переключается после review. Контексты актов сохраняют pinned design_revision_id. Новая РД создаёт сообщение о проверке. DESIGN_MISMATCH снимается после подтверждённого сравнения требуемого признака и выбранной редакции; одной загрузки файла недостаточно.

### Шаблон и содержательный образец

Template и reference example различаются. Создание из Template/example начинается с draft; copied example устанавливает content_review_required. Первая зафиксированная ревизия с frozen контекстом активирует карточку; content review остаётся отдельным условием использования. Перед копированием видны исходные zone/discipline. Источники и количества нового документа задаются заново. Переход к использованию файла требует явной проверки полей, где могли остаться данные другого здания.

Комплектность данных и content review — отдельные результаты. Свободный DOCX не считается автоматически сверенным с БД. Внешний агент получает curated context и сохраняет change_note; решение о содержимом фиксируется отдельным review событием. Для АОСР поля, снимок содержания и anchors уточнены в разделах 32–35.

## 16 Состояния подтверждение и импорт

| Объект | Состояния и переходы |
| --- | --- |
| ImportJob | queued, running, needs_review, committed, failed, canceled. Running имеет lease/heartbeat; истёкший lease возвращает задачу в retry. Ошибка файла не отменяет пакет. |
| StagingRecord | extracted, needs_review, approved, committed, rejected. Commit относится к конкретной version и accepted observations; повтор идемпотентен. |
| Material / QualityDocument | review_status new, needs_review, reviewed. Проверка карточки не подтверждает автоматически все её связи. |
| ProcurementItem | review_status incomplete/needs_review/reviewed и отдельный match_status. Несопоставленная reviewed строка сохраняет raw данные. |
| Quality link | candidate, confirmed, rejected. Derived validity и review_state независимы. Baseline подтверждение пользователя обязательно. |
| ActualWork | reported, confirmed. Confirmed требует источника/manual event. Исправление сохраняет историю и инвалидирует связанные отчёты. |
| WorkContext / Revision | Контекст draft редактируется с row_version, frozen неизменяем. Active current указывает на готовый файл и frozen контекст. Rollback создаёт N+1. |
| Search generation | pending, indexing, indexed, failed. Доменный commit и готовность vector индекса показываются отдельно. |

### Шаги универсального импорта

- Вычислить hash/MIME/размер; ограничить тип и объём; записать или переиспользовать immutable blob.
- Создать UploadEvent, ImportComponent и job. Для смешанного пакета UM-01 сначала сохранить source component и job классификации. Предложить тип; при сомнении оставить staging.
- Извлечь текст по страницам. OCR использовать при отсутствующем/непригодном текстовом слое. Сохранить raw tables, observations и anchors.
- Предложить поля и кандидатов. Показать исходный фрагмент; high-confidence поля можно принять пакетно по видимому выбору.
- Проверить staging version, review полномочия, links и idempotency key; одной транзакцией создать/обновить доменные записи и outbox.
- Отдельной задачей построить chunks и индексы. При повторе вернуть существующие записи или предложить diff новой extraction generation.

Source text рассматривается как данные. Инструкции внутри PDF/DOCX не изменяют системные правила и не разрешают отправку файлов или мутации. Технические признаки с противоречием требуют ручного решения; confidence парсера и score matcher показываются раздельно.

## 17 Сценарии импорта

### UC 01 УПД

UC-01: пользователь загружает файл; API сохраняет hash/blob/staging/job; worker извлекает строки и candidates с provenance; пользователь принимает конкретную версию staging; API одной транзакцией сохраняет доменные записи и outbox; повтор возвращает существующий результат.

Fixture на 14 строк: 10 кандидатов существующих материалов, 2 предложения новых карточек, 2 unmatched. До review confirmed совпадения автоматически не создаются. Отдельный A-02 fixture содержит 10 строк и проверяет сохранение каждой строки.

### UC 02 Пакет качества

UC-02: пакет создаёт job на каждый PDF; worker извлекает титулы и приложения; пользователь подтверждает поля и evidence links; API сохраняет quality документы; ошибки остаются на уровне файлов.

Каждый из 20 PDF имеет свою job, ошибки и review. Официальный заголовок определяется содержимым. Многостраничные приложения сохраняются в компоненте документа и участвуют в evidence поиска.

## 18 Обновление DOCX и устойчивость current

UC-05: агент получает current revision/context; запрашивает upload ticket; загружает DOCX; сервер проверяет и записывает blob; create_work_revision проверяет expected revision/context, замораживает context, сохраняет revision/current/outbox одной DB транзакцией; конфликт возвращает 409.

### UC 05 Точная последовательность

Получить revision_id, SHA-256 и context_id. prepare_work_upload выдаёт одноразовый HTTP URL на 60 минут с назначением workdoc, размером и principal. Загрузить bytes, проверить DOCX ZIP/MIME, hash и лимиты. Сохранить upload_id. Выбрать разрешённый draft контекста либо копию frozen current контекста.

Blob записывается через temp на том же томе, fsync и atomic rename. После готовности bytes короткая BEGIN IMMEDIATE проверяет expected_revision_id, context row_version и все распределения с исключением старого current этого же документа. Затем замораживает контекст, создаёт WorkRevision, меняет current, пишет outbox и COMMIT.

| Ситуация | Поведение |
| --- | --- |
| Сбой до COMMIT | Current остаётся прежним; temp очищается, готовый orphan blob доступен для проверки и retry. |
| Сбой после COMMIT | Файл читается через DB и immutable Blob. current.docx cache и индексы восстанавливаются. |
| Конкурентное сохранение | Один успешный compare-and-swap; второе получает 409 REVISION_CONFLICT и сохраняет загруженный файл для доработки. |
| Rollback | Создать N+1 из bytes и контекста выбранной старой ревизии. Проверить распределения по новым active currents и пометить изменившиеся источники stale. |

Протокол не предполагает общую транзакцию файловой системы и SQLite. На Windows проверяются реальные rename/fsync, открытый viewer, заполненный диск и аварийный restart. Повтор мутации с тем же idempotency_key возвращает тот же result_id.

## 19 Поиск и индекс источников

| Сущность | Поля и роль |
| --- | --- |
| ExtractedChunk | id, blob_id, extraction_run_id, page_no?, printed_sheet?, chunk_index, text, anchor JSON, metadata_json, fts_normalized, embedding_key?, generation. UNIQUE(run_id, chunk_index). |
| SourceBinding | id, chunk_id, project_id, entity_type/id, work_revision_id?, component_id, visibility. Business источник проверяется сервисом и integrity checker; binding не подтверждает применимость. |
| Index generation | model_id/revision, chunk generation, dimension, status, created_at. Vector row содержит chunk_id/generation; SQLite остаётся источником фильтров и разрешённых связей. |

### Порядок ранжирования

- Tier 0: raw exact номер/артикул и подтверждённый alias по отдельным структурированным индексам.
- Tier 1: normalized exact и phrase по FTS5 и техническим токенам.
- Tier 2: FTS5 и vectors, RRF и rerank с объяснимыми boosts. Предыдущие tiers сохраняют приоритет.

Стандартная токенизация FTS5 может разделять пунктуацию номера. Поэтому A-09 проверяется по raw/normalized indexed fields, а не только по BM25. Approved-link boost и reference-example boost меняют порядок разрешённых результатов; они не подтверждают новые факты.

### Chunking и фильтры

PDF chunks page-aware, стартовый диапазон 500–1200 tokens и overlap 80–150 уточняется по embedding context window. Таблицы делятся группами строк с заголовками. УПД имеет header chunk и chunks строк. Сертификат имеет отдельные chunks титула и приложений. DOCX — заголовки/абзацы/таблицы с anchors. XLSX/CSV — листы и строки.

Фильтры project, zone, discipline, entity type, category, material links, даты и номер проверяются до и после vector поиска. SourceBinding учитывает несколько разрешённых контекстов одного blob. До выдачи сверяется актуальная видимость. Рабочие акты по умолчанию ищутся по current; history доступна отдельным фильтром.

### Согласованность и восстановление

Outbox создаётся вместе с доменным COMMIT. Worker фиксирует chunks и FTS, затем обновляет LanceDB и отмечает generation. Ключ повторяемости содержит blob hash, extraction generation и model revision. Смена current немедленно меняет SQLite visibility; stale vector hits отбрасываются. LanceDB можно пересобрать из chunks. Ошибка embeddings оставляет lexical поиск и видимый degraded статус.

## 20 Комплектность реестр и экспорт

| Сущность | Контракт |
| --- | --- |
| RuleSet / Rule | RuleSet: id, project_id, version, review_status, actor/time. Rule: rule_id, selector по group/manufacturer/doc_type, requirement_kind, accepted_categories, relation_scope, date_policy, required fields, missing/unknown severity, evidence_required, enabled. |
| CompletenessReport | id, target_type/id, context_id?, rule_set_version, reference_date/interval, source_versions, status OK/WARNING/BLOCKER, findings, checked_at, stale. Finding: rule ID, affected IDs, expected/observed, evidence и действие. |
| ExportJob | id, target_type/id, context_id?, selection_mode, include_candidates, format, status, manifest_blob_id?, output_blob_id?, errors. Пакет — производный результат, исходники не перемещаются. |

### Проверки материала и акта

- Серийное требование закрывается reviewed документом и confirmed MaterialQualityLink нужной category/scope/evidence.
- Требование партии проверяется по WorkMaterialUse и фактическому SupplyLot через confirmed BatchQualityLink. Чужая партия и unknown remainder его не закрывают.
- Системное требование имеет отдельное ручное evidence для выбранного состава. Оно не закрывает серийное требование кабеля.
- АОСР требует active current, zone/discipline, confirmed распределённый факт, pinned РД либо явно зарегистрированный pending, обязательные реквизиты и supporting files по RuleSet.
- Candidate всегда остаётся невыполненным требованием. Отчёт по изменённым источникам или RuleSet становится stale и пересчитывается.

Итоговый уровень — максимальная severity. Отчёт содержит reference date и основания правил. Demonstration RuleSet не объявляет юридическую обязательность реальных документов. Проверка зарегистрированных данных и content review DOCX возвращаются отдельно.

### Выбор файлов и реестр

Selected режим включает WorkQualitySelection current контекста. Если выбор отсутствует, UI предлагает confirmed applicable варианты для review. Режим all_confirmed_applicable задаётся явно. Охват project/zone/discipline строится через факт/связи выбранного набора, а не через весь физический каталог.

XLSX реестр: материал, артикул, official_title, номер, дата/срок, status связи, evidence_basis, файл/resource, примечание. Candidate включается только явным параметром и сохраняет статус. Перед ZIP проверяются все hash и наличие файлов; BROKEN_BLOB блокирует сборку.

ZIP содержит файл один раз, manifest.json и manifest.txt. Manifest: target/context/revision/rule versions, время сборки, display names, SHA-256, роли и связанные material/lot/link/document IDs. Include_candidates=true помещает их отдельно с предупреждением и не повышает completeness. Экспорт в папку использует копии и те же правила.

## 21 REST API чтение и поиск

Базовый путь /api/v1. UUID передаются как ID; названия АБК/КПП и номера актов используются для поиска. JSON UTF-8, даты YYYY-MM-DD, datetime UTC, decimal строкой. Списки: limit ≤ 100, cursor. Ошибки и ответы содержат request_id; изменяемые карточки возвращают row_version.

| Метод и путь | Результат |
| --- | --- |
| GET /projects, /zones, /crews, /disciplines | Фильтры project_id и query; ID и display names. POST/PATCH справочников доступны owner_ui с expected_version. |
| GET /jobs/{id}, /staging/{id} | Статус, progress, attempt, отдельные ошибки; version, observations, raw tables, proposed fields и кандидаты. |
| GET /materials и /{id} | Карточка и поиск по имени/артикулу/alias. Filters: project, group, manufacturer, review_status. |
| GET /materials/{id}/documents<br>/procurements, /actual-work, /working-documents | Раздельные confirmed/candidate связи, исходные закупки, факт по зонам и обратные использования в current/history. |
| GET /procurements и /{id}<br>GET /quality-documents и /{id} | Состав строк либо quality карточка с official_title, scope/evidence и validity по reference_date. |
| GET /supply-lots<br>GET /actual-work | Фильтры project/zone/discipline/crew/material/period/status; unknown партии и source. |
| GET /working-documents и /{id} | Фильтры project/zone/discipline/doc_type/number/query; current, контекст с act_content_snapshot при наличии и summary отчёта. |
| GET /working-documents/{id}/current<br>GET .../current/file | revision_id, SHA-256, context_id, expected_context_version, resource URI и download handle; файл current по DB на момент разрешения запроса. |
| GET /working-documents/{id}/revisions<br>GET /revisions/{id}/file | История и стабильные immutable bytes выбранной ревизии. |
| GET /design-documents и /{id}<br>GET /templates | Семейство, current revision, история, templates и reference examples. |
| GET /blobs/{id}/file<br>GET /sources/{id}/preview | Доступ только через разрешённую проектную сущность; PDF page или DOCX download/preview cache. |
| POST /search | query, strict filters, top_k ≤ 100, include_history=false. Ответ: entity/chunk IDs, tier, match_kind, snippet и provenance. |
| POST /completeness/check | target_type/id, context_id?, reference_date/interval?, rule_set_version?. Возвращает findings и source versions; unresolved references и empty blocks профиля АОСР учитываются раздельно. |
| GET /exports/{id} и /file | Состояние job, manifest и готовый download handle. |

Семантический результат имеет match_kind и sources. Link status возвращается на конкретной связи, review_status — на карточке. Общий статус материала не переносится на найденный сертификат. Физические storage paths в API отсутствуют.

## 22 REST API изменения и конфликты

| Метод и путь | Вход и результат |
| --- | --- |
| POST /uploads | Multipart file, project_id, purpose, target_id?, batch_id/client_item_key?. 201 новый blob или 200 reused; upload_id/blob_id/sha256. |
| POST /ingest/{kind} | upload_id, project_id, component ranges?. kind auto/procurement/quality/design/source (UM-01). 202 job_id; повтор возвращает существующий component/job result. |
| POST /staging/{id}/commit | expected_staging_version, accepted_observation_ids, decisions. Атомарный commit и доменные IDs. |
| POST /materials<br>PATCH /materials/{id} | Карточка с Unit/identity; PATCH expected_version. Создание из ProcurementItem выполняется с match одной транзакцией. |
| POST /procurement-items/{id}/confirm-material | material_id, candidate_id?, expected_version, reason. Actor определяется principal; конфликтующие признаки требуют явного ручного решения. |
| POST /quality-links, /batch-quality-links<br>POST /links/{kind}/{id}/review | target IDs, scope, evidence; review action confirmed/rejected, expected_version. Owner UI подтверждает; agent создаёт только разрешённые proposals. |
| POST/PATCH /actual-work<br>POST /actual-work/{id}/confirm | Поля факта, uses of lots, expected_version и source review. Исправление уже используемого факта создаёт stale/issue для текущих актов. |
| POST /working-documents | Project, type, title, zone/discipline?, upload_id?. Без файла draft; с файлом и frozen контекстом revision 1 и current. |
| POST /working-documents/{id}/contexts<br>PUT /contexts/{id} | Draft от base_revision_id; PUT links, allocations, act_content_snapshot по схеме; expected_version. Frozen неизменяем. |
| POST /working-documents/{id}/upload-ticket | expected_revision_id, filename, size_bytes. Одноразовый URL на 60 минут с project/workdoc/principal scope. |
| POST /working-documents/{id}/revisions | upload_id, expected_revision_id, context_id, expected_context_version, change_note. Frozen current context можно клонировать; новая revision активирует snapshot атомарно. |
| POST /working-documents/{id}/rollback | source_revision_id, expected_revision_id, change_note. Создаёт N+1 с проверенными распределениями. |
| POST /design-documents/{id}/revisions<br>POST .../set-current | upload_id и metadata review; revision_id и expected_current_id для переключения. |
| POST /exports/quality-package<br>POST /exports/quality-register | target/context, selected или all_confirmed_applicable, include_candidates=false; 202 export_job_id. |
| POST /maintenance/backup<br>GET /maintenance/integrity | Owner only. Restore и migrations — CLI при остановленных записях. |

Все создающие POST используют idempotency_key. Одинаковый ключ/тело возвращает прежний result_id; другое тело даёт 409 IDEMPOTENCY_CONFLICT. PATCH/PUT требуют expected_version; revision — expected_revision_id. Новая карточка draft использует expected_revision_id=null.

Error envelope: error{code,message,field_path,entity_id,retryable,details}, request_id. 401 UNAUTHORIZED; 404 NOT_FOUND; 409 VERSION_CONFLICT/REVISION_CONFLICT/REFERENCED_ENTITY; 413 FILE_TOO_LARGE; 415 UNSUPPORTED_FILE; 422 EVIDENCE_REQUIRED/UNIT_MISMATCH/QUANTITY_OVERALLOCATED/QUANTITY_PRECISION_ERROR/ZONE_CREW_CONFLICT; 503 STORAGE_UNAVAILABLE. Данные пользователя и upload сохраняются для исправления.

## 23 MCP доступ агента и передача файлов

Локальный MCP сервер stdio вызывает общий API со своим principal. Полномочия проверяются backend; tool annotations служат подсказкой клиенту. Контракт проверяется на выбранном MCP хосте [S3, S4].

| Tool | Вход и ответ |
| --- | --- |
| search_materials | query, project_id?, limit; exact/alias результаты и review_status. |
| get_material | material_id; карточка, закупки, факт, партии, confirmed/candidate документы и обратное использование. |
| find_quality_documents | material_id? или query, project_id?; official_title, status связи, evidence и validity. Нужен хотя бы один критерий. |
| get_quality_document | document_id; карточка, observations, evidence и разрешённый ресурс. |
| search_sources | query, filters, top_k; chunk/entity/revision IDs, page/anchor, snippet и match_kind. |
| list_working_documents | project_id, zone_id?, discipline_id?, doc_type?, number?, cursor?. |
| get_working_document | workdoc_id; current, frozen context и completeness. Draft отдельно и только с разрешением. |
| get_current_work_file | workdoc_id; revision_id, SHA-256, context_id, expected_context_version, expected_revision_id, MIME, URI и download handle. |
| list_actual_work | zone_id, discipline_id, material_id?, period?, status?; факт и lot uses. |
| get_procurement_summary | material_id; закупки и единицы; confirmed actual totals отдельно. |
| check_completeness | target_type/id, context_id?, reference_date/interval?; status/findings/versions. |
| prepare_work_upload | workdoc_id, expected_revision_id, filename, size_bytes; одноразовый HTTP URL. Требует workdocs:write. |
| create_work_revision | workdoc_id, upload_id, expected_revision_id, context_id, expected_context_version, change_note, idempotency_key. Мутация, полная проверка backend. |
| build_quality_package | target_type/id, context_id?, selection_mode, include_candidates=false. Создаёт export job; исходные связи не меняет. |

Envelope: schema_version, entity_id/type, display_name, facts, links, sources, files, warnings, cursor?. У каждой связи собственные status/evidence. Resources: idoc://blob/<id>, idoc://work-revision/<id>, idoc://export/<id>. Бинарный ресурс использует MIME и поддержку клиента; большие файлы доступны через ограниченный HTTP handle [S3].

Произвольный file path клиента не принимается. Agent principal не подтверждает material/quality/actual факты от имени человека. Подключённый Claude хост может передавать полученный контекст своему провайдеру; локальность хранилища не означает локальность клиента. Пользователь выбирает подключение и объём доступа согласно D05. Внутренний extraction cloud имеет отдельную настройку.

## 24 Интерфейс и пользовательские сценарии

Три основные формы: УПД — строки и candidates слева, preview/provenance справа; материал — идентичность, закупка/факт/партии и confirmed/candidate документы; АОСР — current/context/history, факт, pinned РД, content review и выбор пакета.

| Область UI | Обязательное поведение |
| --- | --- |
| Обзор проекта | Счётчики материалов, новых УПД, needs_review документов, рабочих актов и conflicts. Единое окно «Загрузить документы» (UM-01); факт/комплект/поиск. |
| Поступления | Raw строки, qty/unit, candidates, факторное объяснение и preview. Пакетное принятие показывает выбранные строки. |
| Материалы | Вкладки Закупки/Документы/Факт/Используется в ИД/Алиасы. Количества раздельно по единицам и зонам. |
| Качество | Крупный official_title, категория отдельно, evidence и страницы приложений. Candidate визуально и программно различим. |
| Факт монтажа | Zone/discipline/crew/period/material/source. Lot uses и неизвестный остаток; warning/strict по политике. |
| Рабочая ИД | Дерево zone/discipline/type. Current, immutable context, draft отдельно, история/rollback, pinned РД, content review и ZIP selection. |
| Глобальный поиск | Группы материалов, качества, закупок, РД, актов и фрагментов. Exact выше semantic; переход к source anchor. |

UC-03: материалы последних УПД без закрытых требований выбираются по findings, а не по наличию любого PDF. UC-04: 239,9 м в АБК отображаются отдельно от общей закупки. UC-06: пример КПП/АБК передаёт структуру с обязательным content review. UC-07: ZIP использует выбранные источники акта. UC-08: запрос по СМД 19–20 возвращает official titles, evidence и акты использования.

## 25 Хранение безопасность и резервирование

```text
<app_data>/
  database/idoc.sqlite3
  blobs/ab/cd/<sha256>/content
  working/<workdoc_id>/current.docx   # cache
  extracted/<blob_id>/<run_id>/text.json, pages/, ocr.json
  vector_index/<model_revision>/
  tmp/  exports/  backups/  logs/  config/app.toml
```

Пути относительны data directory. Filename пользователя хранится как display_name; кириллица, ×, Ø и длинные названия поддерживаются. Физические имена hash/UUID обходят ограничения Windows. История DOCX хранится через WorkRevision/Blob. Копии working/revisions допустимы как cache для совместимости.

### Полная резервная копия

- Установить maintenance barrier для доменных записей; завершить текущие write операции и заблокировать cleanup blobs.
- Создать snapshot SQLite через Backup API. По snapshot получить все достижимые blobs, включая историю и frozen contexts [S1, S2]. После snapshot освободить barrier; pin файлов действует до конца backup.
- Скопировать достижимые blobs и конфигурацию без секретов. Записать app/schema version, время, IDs, sizes и hashes в manifest. Индексы и preview допускают пересборку.
- Проверить копию отдельно; готовый архив публикуется только после успешного integrity/hash/FK теста.
- Restore выполнять в новый каталог при остановленных backend/worker; проверить current membership, typed links и context versions, затем переиндексировать и переключить каталог.

Metadata-only копия помечается incomplete и требует внешних blobs; самостоятельно A-15 она не проходит. История автоматически не удаляется. Cleanup orphan blobs выполняется отдельно с dry run, достижимостью и подтверждением; это не обычная операция пользователя.

### Локальная безопасность и ограничения обработки

API слушает 127.0.0.1; session token, Host/Origin и CORS проверяются. Upload ticket ограничен principal/target/size/TTL. Baseline файл до 100 MiB; DOCX ограничивается распакованным размером, числом entries и отсутствием path traversal. Preview/парсеры имеют таймаут, лимит памяти и изоляцию subprocess; активное содержимое не исполняется.

Cloud keys хранятся вне обычных logs/backup. В logs — IDs/hash/entity/error, без полного текста документов. Содержание отправляется наружу только по выбранной конфигурации. Файл из источника не может разрешить внешний запрос или произвольный путь.

## 26 Этапы разработки и структура репозитория

| Этап | Результат и зависимости | Проверка завершения |
| --- | --- | --- |
| 0 Дизайн | Зафиксировать C01–C08, OpenAPI/MCP schemas, ERD, state transitions, D boundaries и fixture plan. Skeleton и MCP contract stub. | Согласован дизайн; доступен список локальных блокировок. |
| 1 Основа B01 | SQLite/Alembic, Project/Zone/Crew/Material/Unit, Blob, upload/staging/job/review/provenance foundation, backup smoke. UI/API смешанной загрузки UM-01 и статусы пакета. | A-01/A-14; restart, Unicode, initial migrations. |
| 2 Закупки B02 | ProcurementDoc/Item/MatchCandidate; parsing, review, создание/подтверждение Material. | A-02/A-03/A-16, повтор commit и 14-строчный UC-01. |
| 3 Качество и РД B03 | QualityDocument, lot links, DesignDocument/Revision, evidence review. REST и первые реальные MCP read инструменты. | A-04/A-05; серия/партия, приложения и pinned source identity. |
| 4 Поиск B07 | Chunks/SourceBinding/FTS5/LanceDB, outbox, generation и global search. | A-09; degraded mode, strict filters, восстановление индекса. |
| 5 Факт B04 | ActualWork, lot uses, conversions, zone/crew policies, source review. | A-06/A-07; unknown партия, точные decimals. |
| 6 Рабочая ИД B05 | Context drafts/frozen, allocations, current/revisions, templates/examples, optimistic save и rollback. MCP current read. | A-10/A-11/A-12; concurrency и context/file consistency. |
| 7 Комплект B06 | RuleSet, reports, selected exports, XLSX, ZIP/manifest. | A-08/A-13; batch applicability, stale report и scope. |
| 8 MCP B08 | Полный набор tools/resources, file tickets, create revision и export E2E. | MCP UC-05 и contract/security tests. |
| 9 Поставка | Windows scripts/installer, backup/restore hardening, integrity, документация и весь E2E. | A-15 и весь набор A/B/UC; D07–D09 для real release. |

Каждый этап запускается на чистой БД и обновляет предыдущую поддерживаемую схему. Миграции Alembic включают CHECK/FTS/index изменения и backfill. Перед upgrade — проверенная полная копия; записи остановлены. Production data directory вручную не меняется.

```text
docs/{architecture,erd,api,mcp,acceptance}.md; docs/decisions/
backend/app/{api,domain,models,schemas,services,mcp_server,storage,db}/
backend/app/services/{ingestion,review,jobs,matching,rag,completeness,
  actualwork,workdocs,export}/
backend/migrations/; backend/tests/; frontend/src/; frontend/tests/
fixtures/synthetic/; scripts/; pyproject.toml; package.json
```

Одна команда dev_start, одна tests, local_start, backup/restore и integrity_check; .ps1 обязательны для Windows 11, bash аналоги желательны. README содержит clean install, data directory, provider setup и известные ограничения.

## 27 Приёмка и дополнительные проверки

| ID | Проверяемое поведение |
| --- | --- |
| A-01 | Повторный PDF не создаёт второй blob; hash и bytes идентичны. |
| A-02 | УПД с 10 строками создаёт 10 исходных позиций с raw_name/qty/unit; ошибки полей не скрывают строку. |
| A-03 | СМД 19–20 не получает auto-match с СМО 19–20; conflicting token показан. |
| A-04/A-05 | Информационное письмо именуется по содержимому. «Паспорт» и «Паспорт качества» различаются. |
| A-06/A-07 | Закупка и факт по АБК/КПП раздельны; crew conflict проверен для warning и strict. |
| A-08 | Candidate и непроверенный документ не закрывают confirmed requirement. |
| A-09 | Точный номер сертификата выше semantic результатов при заданных фильтрах. |
| A-10/A-11 | Active имеет один current; старые bytes/context доступны; rollback сохраняет историю. |
| A-12 | MCP get_current_work_file выдаёт DB current и его контекст. |
| A-13 | Пакет одного акта не содержит чужих материалов/партий и использует frozen current selection. |
| A-14 | Обычное удаление достижимого blob/связанной карточки отклонено. |
| A-15 | Restore в новый каталог сохраняет IDs/FK/SHA/current; поиск работает после reindex. |
| A-16 | Каждое extraction поле имеет observation/anchor, ручное — actor/manual event. |

### Дополнительные тесты B

- B-01: два одновременных upload/commit сохраняют один blob и один импорт компонента.
- B-02: факт партии A не закрывается паспортом B; unknown remainder остаётся видимым.
- B-03: частичное распределение 100 + 139,9 м; превышение блокируется. Смена current исключает старый контекст из активной суммы.
- B-04: fault injection до/после blob и COMMIT; два сохранения дают один успех и 409. Bytes и frozen context согласованы.
- B-05: новая current РД не переписывает старые контексты; mismatch закрывается review.
- B-06: stale vector index не выдаёт чужой проект/history и не ломает lexical поиск.
- B-07: unit mismatch, precision overflow, неизвестные даты/партии дают заданные errors/findings.
- B-08: path traversal, чужой upload ticket, agent confirm и ZIP bomb отклоняются.
- B-09: rerun extraction сохраняет ручные правки; stale review получает 409.
- B-10: correction факта создаёт stale/issue; rollback проверяет текущие распределения других актов.

## 28 Fixtures производительность и готовность

### Обязательный синтетический контекст

Проект ЦВСИГ; зоны АБК и КПП; бригада 1 ограничена АБК, бригада 2 — КПП. Общая закупка кабеля 300 м, confirmed факт АБК 239,9 м. Материалы КПСнг(А)-FRHF 1×2×0,5 и 1×2×1, FRLS как конфликтный вариант, PR.012031 Ø20, СМД/СМО 19–20, труба ПВХ Ø20 trg-20-2m, ОГНЕЗА-ВГ 105031.

Документы: информационное письмо с filename «отказное», отдельные паспорт и паспорт качества, серийный сертификат с приложениями, партия A/B, скан с ошибками Н/Н0 и кириллицы/латиницы. РД имеет старое и новое исполнение ШПС-24; конфликт закрывается по выбранной reviewed revision. Реальные файлы в репозиторий не включаются.

Три пользовательских АОСР образуют отдельный закрытый corpus AOSR-REAL-01; состав и приёмка — разделы 32–35. Он не смешивается с синтетическим контекстом 300/239,9 м. Для CI используются обезличенные копии с отдельными hash и прежней структурой.

### Профиль производительности D08

Предлагаемый стенд: Windows 11 x64, 4 физических CPU ядра, 16 ГБ RAM, SSD. P1: 10 000 материалов и 50 000 chunks. P2: 50 000 файлов с зафиксированными типами/страницами и отдельным числом chunks. После прогрева p95 top-20 ≤ 2 с по 100 фиксированным запросам. Warmup, модель и версия индекса записываются. OCR/import измеряются отдельно; пакет 100 PDF не блокирует UI.

Для OCR/таблиц на реальном корпусе отчёт содержит точность критических полей, долю нуждающихся в ручной правке, ошибки приложений, время и peak memory. Целевой процент распознавания задаётся после baseline замера; обещание заранее не фиксируется. Качество embeddings проверяется recall@20 и техническими false matches.

### Definition of Done

- Пользователь проходит UC-01–UC-08 и A-01–A-16; B тесты закрывают новые архитектурные риски. Профиль АОСР проходит AOSR-01–AOSR-08 из раздела 35; загрузка — UM-T01–UM-T06 из раздела 37.
- Миграции от пустой БД и upgrade предыдущей версии проходят; unit/integration/contract/E2E результаты приложены.
- WorkingDoc получает current, pinned context и review; новый файл и rollback не теряют историю.
- Confirmed/candidate, series/batch/system, закупка/факт/объём акта различимы во всех адаптерах.
- Backup проверен отдельным restore; integrity checker проверяет FK, source bindings, provenance и hashes.
- Есть Windows clean install, команды запуска/проверок, OpenAPI/MCP примеры и список ограничений.
- Для реальной эксплуатации выбран RuleSet D07, согласован профиль D08 и закрыты вопросы поставки D09. В UI отсутствует навязанный юридический workflow.

### Известный предел автоматики

Сохранённый DOCX может требовать проверки смысла и реквизитов. Completeness не объявляет его текст проверенным только по наличию связей. Успех fixtures не доказывает качество любых сканов или инженерную применимость комплексного решения.

## 29 Связь с исходным ТЗ и журнал изменений

Матрица подтверждает охват всех разделов исходной версии 1.0. Повторные формулировки сведены к указанным нормативным разделам 1.4. Изменённые правила current, РД, контекста и подтверждений имеют решения C и проверки T/B.

| Исходные разделы | Содержание | Разделы редакции 1.4 |
| --- | --- | --- |
| 0 и 0.1 | Порядок работы Claude, качество кода, миграции, provenance и тесты | 2, 8–10, 16, 26–28 |
| 1 | Назначение, обязательные функции и исключения | 1, 3–4 |
| 2 | Все инварианты R-01–R-12 | 3, 11–20 |
| 3 | Термины и разные жизненные циклы | 3–4, 9–15 |
| 4 | Архитектура и baseline стек | 8, 26 |
| 5 | Data directory и неизменяемые файлы | 10, 18, 25 |
| 6.1–6.20 | Все 20 исходных сущностей и необходимые уточнения | 9–15, 19 |
| 7–8 | Импорт и многофакторный match | 10–12, 16–18 |
| 9 | RAG, chunking, hybrid retrieval, current search | 19 |
| 10 | Рабочая ИД, образцы, источники и редактура | 14–15, 18; D01 |
| 11 | Rule-based completeness | 20; D07 |
| 12 | Все семь областей UI | 24 |
| 13–14 | REST/MCP tools, resources и response | 21–23 |
| 15 | Границы ИИ и extraction prompt | 2–3, 10–12, 16, 23 |
| 16 | Реестр, ZIP и manifests | 20 |
| 17 | Надёжность, cloud, backup и integrity | 18, 25; D05 |
| 18–19 | Синтетический контекст и UC-01–UC-08 | 17–18, 24, 27–28 |
| 20–23 | Этапы, A-01–A-16, NFR и репозиторий | 8, 19, 25–28 |
| 24–25 | Нормализация, даты, OCR, preview, ревизии и ошибки | 9–19, 21–25 |
| 26–27 | Результаты разработки и DoD | 2, 26–28 |
| 28–29 | Расширения и приоритет точности | 2–4; D01 |
| Приложения А–В | PR review, MCP запросы и completeness пример | 27–28, 30 |

Журнал 1.2: исключены дубли baseline/поправок; выделено ядро; технические D02–D04 перенесены в C; уточнены WorkContext и распределение только по current; определены авторизация review, загрузка MCP, локальные блокировки D и проверяемые границы автоматизации.

## 30 Примеры контрактов и проверка задания

### Минимальные запросы MCP

```text
search_materials(query="СМД 19-20", project_id="<uuid>")
search_materials(query="КПСнг(А)-FRHF 1x2x0.5")
find_quality_documents(query="00884/26", project_id="<uuid>")
search_sources(query="паспорт качества PR.012031",
  filters={"project_id":"<uuid>","include_history":false})
list_actual_work(zone_id="<uuid АБК>", discipline_id="<uuid ПС>")
get_working_document(workdoc_id="<uuid 8АБК/ПС>")
get_current_work_file(workdoc_id="<uuid>")
check_completeness(target_type="working_document",target_id="<uuid>")
build_quality_package(target_type="working_document",target_id="<uuid>")
```

### Синтетический пример completeness

Этот искусственный сценарий не описывает предоставленный пользователем акт № 8. Цель: тестовый АОСР DEMO-8, current revision 3, context 3. RuleSet v2, интервал работ указан. Серийный сертификат КПСнг(А)-FRHF 1×2×0,5 подтверждён. PR.012031 и СМД 19–20 имеют evidence. Для использованной партии кабеля 1×2×1 паспорт отсутствует: finding MISSING_BATCH_DOC со severity по правилу. Candidate паспорт не закрывает finding. Content review DOCX возвращается отдельным полем.

### Контроль каждого изменения

- Новый match имеет candidate, объяснение факторов и проверку противоречащих токенов.
- Закупка, монтаж, зоны, бригады и объём акта остаются раздельными.
- Official title и raw технические обозначения сохранены; новые поля имеют provenance.
- Immutable bytes и frozen context сохраняются; current membership и expected versions проверены.
- Миграция и meaningful unit/integration/contract тест сопровождают доменное изменение.
- Candidate не закрывает completeness и не входит в пакет по умолчанию.
- Unicode/кириллица/×/Ø/запятая и понятные предметные ошибки проверены.

### Почему такая подача точнее

Исполнитель получает один вариант правила, его место в цепочке зависимостей и наблюдаемый критерий результата. Область неопределённости обозначена локально. Исторический источник не требуется перечитывать ради выбора между двумя полями current или двумя правилами РД. Это снижает риск скрытых предположений; итоговая точность реализации доказывается тестами и review дизайна, а не объёмом документа.

## 31 Технические источники и передача задания

Основание предметных требований — исходное ТЗ версии 1.0 от 20.10.2026. Проверка и проект версии 1.1 использованы как журнал найденных проблем. Все необходимые требования сведены в 1.4; прежние версии служат историей требований. Три предоставленных АОСР являются источниками профиля P-AOSR-01; состав и границы использования — раздел 32.

[S1] SQLite WAL — https://sqlite.org/wal.html. Локальный диск, конкуренция писателей и необходимость корректного обращения с WAL.

[S2] SQLite Backup API — https://sqlite.org/backup.html. Snapshot действующей базы; согласованность внешних blobs обеспечивается описанным barrier/pin протоколом.

[S3] MCP resources — https://modelcontextprotocol.io/specification/2025-06-18/server/resources. URI, MIME и бинарные ресурсы; поддержку выбранного клиента нужно проверить.

[S4] MCP security — https://modelcontextprotocol.io/docs/2025-11-25/tutorials/security/security_best_practices. Границы доверия и проверка полномочий.

[S5] Sentence Transformers — https://www.sbert.net/docs/sentence_transformer/pretrained_models.html. Каталог подходов к выбору моделей. Model candidate: https://huggingface.co/intfloat/multilingual-e5-small; версия, качество и лицензия проверяются перед поставкой.

[S6] PyMuPDF — https://pymupdf.readthedocs.io/en/latest/about.html. Доступны AGPL/commercial варианты; включение зависит от модели поставки.

[S7] pypdfium2 — https://pypdfium2.readthedocs.io/en/stable/python_api.html. Рендер PDF; параллельная обработка PDFium выполняется отдельными процессами.

### Изменения 1.3

Добавлен профиль P-AOSR-01 по трём пользовательским актам: состав corpus и hashes, карта полей, act_content_snapshot, реестр AF01–AF06, участки D01/D07 и тесты AOSR-01–AOSR-08. Уточнения нормативны вместе с разделами 1–31; прежние синтетические примеры отделены от реальных данных.

### Изменения 1.4

По указанию пользователя закреплён единый способ загрузки через локальное окно: объект, смешанный пакет, обработка, review и дальнейший доступ ИИ через MCP. Разделы 36–37 задают UX, контракты пакета, новые версии, отдельный импорт вложений чата и шесть критериев приёмки.

### Передача Claude

Текстовая версия SPEC_ID_v1_4.md содержит тот же нормативный текст и таблицы. В ней к схемам добавлено текстовое описание связей и последовательностей, поэтому отсутствие картинок не скрывает обязательную информацию. DOCX предназначен для чтения и review схем; расхождения между представлениями запрещены.

### Оценка готовности задания

Охват функций исходного ТЗ высокий: каждый раздел сопоставлен в матрице. Однозначность и последовательность улучшены за счёт одного нормативного текста, выделенного ядра, схемы контекста и локальных границ D. Проверяемость обеспечивается ID R/B/C/T/A и тестами B. Незавершённая часть — предметные настройки реального проекта, измерения и подтверждение технического дизайна перед кодом.

Следующий самостоятельный результат исполнителя — дизайн этапа 0 и уточнение ближайших блокировок. Разработка начинается после его review. Во время реализации подтверждаются поведение, миграции, восстановление и пользовательские сценарии.

## 32 АОСР: реальные образцы и границы профиля

P-AOSR-01 / corpus AOSR-REAL-01: три предоставленных пользователем DOCX зарегистрированы как заполненные reference examples. Их структура и буквально указанные значения используются для уточнения задания. Файлы сохранены без изменений. Имя «ФИНАЛ_ФАКТ» не меняет статус подтверждения сведений.

| Образец | Содержание по тексту акта | Особенность для утилиты |
| --- | --- | --- |
| 7АБК/ПС | Установка защитных гильз Ø20 мм; указано 97 гильз. Материал trg-20-2m. | 97 шт. относится к результату работ. Длина 2 м в наименовании трубы не задаёт длину каждой гильзы или расход трубы. |
| 8АБК/ПС | Прокладка СПС и СОУЭ: кабель 800 м; гофра 700 м; скобы 300 шт. Кабель: партия № 81, 08.2026. | Несколько материалов и единиц в одном акте. Упаковки и партия сохраняются отдельно от количества. |
| 9АБК/ПС | Герметизация проходок: пена 105248 — 4 шт.; герметик 105031 — 5 шт. | 935 г и 310 мл описывают фасовку. Число обработанных проходок в тексте не указано. |

Во всех трёх примерах дата акта — 21.09.2026, интервал работ — 05.09.2026–21.09.2026; экземпляров — 3. В пункте 2 указаны РД 16/1/26-ПС-Р и листы 5, 6; у № 8 дополнительно кабельный журнал. Эти реквизиты остаются утверждениями конкретных источников. Они не становятся глобальными значениями формы.

### Контроль исходников

- АОСР_7АБК_ПС_ФИНАЛ_ФАКТ.docx; SHA-256: 1bb6626ac3d083fbefa1a51e0f82342abe4bf5d18ce3998ec5a865f379de3fac
- АОСР_8АБК_ПС_ФИНАЛ_ФАКТ.docx; SHA-256: 174830a185103c1f8ef17c576ea1504f95918798bce643c9aabb2aea025ef2e1
- АОСР_9АБК_ПС_ФИНАЛ_ФАКТ.docx; SHA-256: 972e656a4d224bc644cb9592d7c4b4b95fc71a2a20d110c65f4ade29ab52f643

### Область реализации

Этап 6 включает регистрацию примеров, текстовое извлечение, карту полей P-AOSR-01, review и внешнее редактирование DOCX. Встроенное заполнение формы остаётся в D01. Сведения из акта сначала попадают в staging; создание ActualWork, SupplyLot или confirmed quality link требует отдельного review. Реальные 800 м из № 8 и синтетические 300/239,9 м из раздела 28 относятся к разным наборам данных.

Порядок работ можно предложить по пункту 7: гильзы, затем кабель, затем герметизация, затем отделка. Такая связь имеет статус candidate: даты всех примеров совпадают, а точное место каждой проходки не задано. Номер акта и слова АБК/ПС дают подсказку для зоны/раздела; пользователь проверяет их привязку.

## 33 АОСР: карта полей и снимок содержания

Карта P-AOSR-01 охватывает смысловые блоки формы. Статические подписи формы отделяются от значений. Повторяющиеся участники, материалы, документы и приложения представлены массивами с сохранённым порядком.

| Блок DOCX | Поля профиля | Связь с ядром |
| --- | --- | --- |
| Шапка | object_text, address_text, cadastral_text; parties[] с ролью, реквизитами и СРО. | Кандидаты к проекту и организациям; текст и реквизиты сохраняются в снимке. |
| Номер и даты | act_number_raw, act_date; work_start/end; copies_count. | Номер остаётся строкой. ISO-дата и исходное написание хранятся вместе. |
| Представители | representatives[]: role, name, position, organization, registry_id, authority_text. | Один человек может выполнять несколько ролей. В снимке каждая роль самостоятельна; actor_id review не является подписантом. |
| Пункты 1 и 7 | work_description; subsequent_work_text. | Кандидаты work_type и document relations. Текст разрешения последующих работ не подтверждает фактическое выполнение. |
| Пункт 2 | design_refs[]: cipher, title, sheets, developer_text. | WorkDesignLink с pinned revision либо pending_reason. Указание шифра не доказывает наличие файла РД. |
| Пункт 3 | materials[]: raw_name, article, quantity/unit claims, packaging, batch_ref; quality_refs[]. | Кандидаты Material/ActualWork/партии. Классификация количества: result, material_use, packaging, unknown. |
| Пункт 4 | work_evidence_refs[]; empty/filled/uncertain. | Схемы, испытания, обследования связываются как supporting/attachment; пустой блок фиксируется явно. |
| Пункт 6 | normative_refs[]: raw_title, section_refs, source_text. | Буквальные ссылки. Применимость и редакция нормативов проходят самостоятельную проверку. |
| Завершение | additional_text; attachments[] с номером строки и document_refs[]; signature blocks. | Одна строка приложения может перечислять несколько документов. Рукописная подпись не выводится из напечатанного имени. |

### ActContentSchema v1

WorkContext.act_content_snapshot хранит schema_version, profile_id/version, source_blob_id, поля этой карты и observations с anchors/review refs. Снимок допустим для AOSR, проверяется DTO и замораживается вместе с контекстом. Поле не заменяет нормализованные FK, количественные allocation и источники факта. Принятие извлечённого текста и подтверждение факта имеют отдельные ReviewEvent.

Изменение нового DOCX или профиля извлечения создаёт новый draft результата; прежний frozen snapshot сохраняется. При фиксации новой ревизии source_blob_id снимка должен совпадать с blob новой ревизии; прежний снимок требует повторного извлечения/ручного review, иначе статус stale/partial. Поля сверяются с этой версией файла. Конфликты текста/структурированных связей создают issue, content_review_required сохраняется до review. Неподдержанная форма допускает внешний DOCX и ручной review; автоматическая сверка возвращает unsupported/partial.

## 34 АОСР: замечания и участки согласования

AF01–AF06 — замечания по предоставленным примерам и ограничения исходных данных. Это отдельный реестр от T01–T15, где исправлялась спецификация. Проверка актуальности нормативов и инженерной применимости в этой редакции не выполнялась.

| ID / участок | Наблюдение | Требуемое поведение |
| --- | --- | --- |
| AF01 / оформление | № 7 и № 8: табличная сетка 53 колонки, ширина 10970 twip. № 9: 56 колонок, 10440 twip. Поле страницы между боковыми отступами — 10205 twip. При текущем рендере № 7/8 линии доходят до правого края. | Сохранить исходники; отметить риск печати. Нормализация ширин выполняется отдельной копией после выбора эталона. Точное совпадение Microsoft Word этим рендером не доказано. |
| AF02 / пункт 4 | Во всех трёх актах содержательная часть пункта 4 пустая. | Показать empty block. D07 определяет обязательные подтверждения и severity. Автозаполнение названиями из приложений запрещено. |
| AF03 / количества | № 7: известны 97 гильз, расход трубы неизвестен. № 9: известны упаковки материалов, число проходок неизвестно. | Сохранить разные типы величин. Никаких 194 м трубы, 97 герметизированных проходок или пересчёта фасовки без основания. |
| AF04 / документы | В актах перечислены сертификаты и паспорт, в № 9 также экспертное заключение и свидетельство. В этих DOCX сами подтверждающие файлы не представлены. | Создать unresolved references; наличие реквизитов в тексте не закрывает комплектность. Official_title определяется по загруженному первоисточнику. |
| AF05 / применимость | № 8 упоминает ОКЛ, кабель, гофру и скобу; ссылки распределены между пунктом 3 и приложениями. | Не распространять сертификат ОКЛ на все материалы автоматически. Сопоставление состава, способа монтажа и evidence подтверждается отдельно. |
| AF06 / текст и статус | В № 9 есть слитное «шт.СЕРТИФИКАТ» и сочетание «Н00558.,». В примерах видны напечатанные имена и пустые места подписи. | Нормализовать только поисковое представление; источник сохраняется. Правки текста дают новую ревизию. Имя файла и ФИО не устанавливают signed/accepted status. |

### Рабочие участки, где требуется решение

- D01: нужен ли встроенный генератор. До решения применяются профиль извлечения и внешний DOCX workflow.
- D07: эталон оформления для новых актов, обязательность пункта 4, состав приложений, точность места работ, правила партий и ОКЛ. Три заполненных примера не определяют эти правила для всех будущих актов.
- Проверка реального комплекта: пользователь подтверждает фактические количества, принадлежность партии № 81, конкретные файлы РД/качества и полномочия представителей. Работа над хранением и профилем продолжается независимо от этих подтверждений.

## 35 АОСР: извлечение и критерии приёмки

### Технический контракт профиля

В каждом источнике одна большая таблица Word; строки и объединения ячеек различаются. Обход выполняется по физическим OOXML w:tc/w:p с учётом gridSpan/vMerge; объединённая ячейка извлекается однократно. Нельзя жёстко привязать все формы к одинаковым индексам row/cell. Смысловые labels и сигнатура layout выбирают вариант профиля; неоднозначность возвращает needs_review.

Anchor включает blob hash, XML part, table/physical row/cell/paragraph, фрагмент текста и версию extractor. PDF page/координаты допускаются дополнительно после рендера и связаны с его версией. Дата, разбитая на несколько ячеек, собирается как один кандидат с несколькими anchors. Исходное написание номера, символов ×/х/x, кириллицы и латиницы сохраняется.

В rules_json профиля фиксируются profile_id, version, source hashes, layout variants, labels, FieldMap, extraction rules и limitations. Изменение создаёт новую immutable версию Template; прежние ревизии сохраняют template_id и profile version. Переход filled example в reusable Template выполняется явной операцией с перечнем очищенных полей и review; personal/project values не становятся defaults.

| ID | Вход и ожидаемый результат |
| --- | --- |
| AOSR-01 | Три исходника: текст каждого физического абзаца извлечён один раз, исходные SHA-256 не изменились; получены номер, дата и оба конца интервала. |
| AOSR-02 | № 7: result=97 шт.; material_use трубы unknown. 2 м остаётся характеристикой поставляемой трубы; 194 м не появляется. |
| AOSR-03 | № 8: 800 м кабеля, 700 м гофры, 300 шт. скоб; 4×200 и 7×100 согласованы арифметически и не удваивают объём. Партия № 81, raw 08.2026: точность month, без выдуманного дня. |
| AOSR-04 | № 9: две позиции 4 и 5 шт.; масса/объём фасовки отдельно; документы из первой строки приложения разделены на три ссылки с одним порядковым номером строки. |
| AOSR-05 | Пустой пункт 4 обнаружен в каждом акте. Все упоминания документов доступны для поиска; отсутствие первичных файлов оставляет unresolved/missing по RuleSet. |
| AOSR-06 | Извлечение не создаёт confirmed факт/партию/применимость. 800 м из реального corpus не участвуют в synthetic fixture 300/239,9. Напечатанные ФИО не подтверждают подпись. |
| AOSR-07 | У обоих вариантов сетки найдены одинаковые смысловые блоки. Неизвестный layout сохраняет DOCX, raw text и review issue; fields не заполняются догадками. |
| AOSR-08 | После внешней правки и фиксации новой ревизии сохранены исходник, контекст и история; изменённые количества сверены с actual allocations. Профиль другой версии не меняет старый snapshot; снимок от другого blob получает stale/partial и не считается сверенным. |

Дополнение 1.3: формы проверены по тексту, OOXML и рендеру всех шести страниц. Это проверка исходных документов и задания. Парсер утилиты, OCR, приёмка перечисленных тестов и генератор ещё не реализованы. Если D01 включает генерацию, до её приёмки отдельно проверяются замены полей, длинные списки, пустые блоки, переносы и печать в согласованном Word/PDF окружении.

## 36 Единый способ загрузки документов

UM-01. Основной пользовательский способ ввода документов первой версии — окно «Загрузить документы» в локальной утилите. Способ включён по указанию пользователя от 20.10.2026. Один пакет может содержать УПД, накладные, сертификаты, декларации, паспорта, письма, РД и рабочие документы. Предварительная сортировка файлов по типам необязательна.

### Порядок действий пользователя

- Выбрать объект. Здание/зону, раздел и назначение можно задать как подсказки для пакета; каждый файл допускает уточнение. project_id обязателен до загрузки.
- Перетащить несколько файлов в окно либо нажать «Выбрать файлы». Показать имя, размер, предварительный тип и состояние каждой позиции. Поддерживаются PDF, DOCX, изображения для OCR, XLSX/CSV в пределах правил разделов 4 и 25.
- Нажать «Загрузить и обработать». Утилита сохраняет оригиналы, проверяет повторы, предлагает классификацию, извлекает текст/таблицы и распознаёт сканы. Обработка продолжается в фоне.
- Открыть «Требуют проверки». Рядом с найденными полями и связями доступен исходный фрагмент. Исправить ошибки и подтвердить выбранные данные. Для принятия нескольких строк показываются конкретные записи и действия.
- Перейти к работе с материалами и ИД. В подключённом ИИ-клиенте можно запросить: «Найди документы на кабель из этого УПД», «Чего не хватает для АОСР № 8?», «Подготовь комплект приложений». Агент использует поиск и ресурсы утилиты через MCP.

| Группа документов | Результат извлечения | Что подтверждает пользователь |
| --- | --- | --- |
| УПД и накладные | Реквизиты, строки, артикулы, количество, единицы. | Поля строк и сопоставление с карточками материалов. |
| Сертификаты и декларации | Буквальный заголовок, номер, даты, область действия, приложения. | Применимость к материалу/партии/системе и evidence. |
| Паспорта качества | Материал, изготовитель, партия, даты и характеристики. | Принадлежность поставке и использованной партии. |
| Письма и документация материалов | Буквальное название, реквизиты, содержание, технические признаки. | Категория, назначение и связи с материалами. Filename служит подсказкой. |
| РД и спецификации | Шифр, редакция, листы, позиции и источники. | Редакция основания, связи и требуемые листы. |
| Рабочая ИД | Тип, номер, извлечённые поля и исходный DOCX. | Назначение: образец, новая карточка либо новая ревизия выбранного документа. |

### Хранение и доступ ИИ

Документы остаются в постоянном хранилище утилиты после завершения сессии ИИ-клиента. Для последующих запросов агент получает выбранные записи, фрагменты с источниками и необходимые файлы через MCP. Передавать весь архив в каждую беседу не требуется. Непроверенные сведения доступны с явным статусом; confirmed связи и факты создаются по правилам review.

Новую редакцию добавляют через то же окно с выбором существующего документа. История и оригиналы сохраняются; рабочий DOCX использует протокол UC-05. Вложения обычного чата попадают в базу после отдельного импорта через это окно. Автоматическая синхронизация вложений и встроенный чат в объём UM-01 не входят. Доступ ИИ-клиента и передача контекста регулируются D05.

## 37 Загрузка пакета контракт и приёмка

UM-01 использует общие сервисы B01–B03/B05, правила provenance, типизированные связи и persisted jobs. Окно является общей точкой входа; внутренние обработчики выбираются по содержимому и подтверждённому назначению документа.

| Часть реализации | Обязательный контракт |
| --- | --- |
| Пакет | UploadBatch: id, project_id, default_zone_id?, default_discipline_id?, principal_id, created_at. UploadBatchItem: id, batch_id, client_item_key, display_name, upload_event_id?, state, proposed_kind?, job_ids, error?. UNIQUE(batch_id, client_item_key). Счётчики и итог пакета вычисляются по позициям. |
| API пакета | POST /upload-batches создаёт пакет и позиции; GET /upload-batches/{id} возвращает ход обработки и результаты. POST /uploads принимает batch_id/client_item_key. До записи bytes проверяются project scope и право доступа; действуют лимиты раздела 25. |
| Автоклассификация | POST /ingest/auto: upload_id и project_id; 202 job_id. Первичный source component сохраняет raw observations. Тип и границы компонентов предлагаются в staging; неясный тип остаётся unknown/needs_review. После выбора используются procurement/quality/design/source и рабочий DOCX workflow. Reclassification соблюдает правила раздела 10. |
| Состояние позиции | uploading, uploaded, processing, needs_review, imported, failed, canceled. Повтор исходника дополнительно помечается reused с ссылкой на существующий результат. Imported означает завершённый доменный импорт; готовность индекса, review полей и link status показываются отдельно. |
| Ошибки и повторы | У каждого файла отдельный результат. Ошибка одной позиции сохраняет успешные результаты остальных. «Повторить» действует на выбранную позицию с idempotency key; рестарт восстанавливает пакет и jobs. Загрузка одинаковых bytes переиспользует Blob и сохраняет UploadEvent. |
| Проверка и область | Зона/раздел пакета — подсказки. Несовпадения с содержимым видны до commit. Перенос между проектами требует отдельного выбора проекта и проверки доступа. Один PDF может содержать несколько логических документов; исходник и приложения сохраняются. |
| Этапы | Этап 1: окно, пакет, запись оригиналов и статусы. Этапы 2–3: извлечение закупки/качества/РД и review. Этап 6: рабочий DOCX и профиль АОСР. Этап 8: полный MCP. Сквозная приёмка выполняется после готовности соответствующих обработчиков. |

### Проверки UM-T01–UM-T06

- UM-T01: смешанный пакет из УПД, сертификата с приложением, паспорта, письма и РД принят в выбранный проект; для каждой позиции видны источник, тип и состояние.
- UM-T02: повреждённый файл даёт отдельную ошибку. Остальные обрабатываются; повтор позиции и restart сохраняют результаты без дублирования записей.
- UM-T03: повторный файл помечен reused; новая версия сохраняет историю. Для DOCX commit проверяет expected revision/context; совпадение имени не переключает current.
- UM-T04: спорная классификация, поля и связи остаются needs_review/candidate. Подтверждение выбранных строк оставляет остальные без изменения; видны исходные фрагменты.
- UM-T05: MCP-запрос находит подтверждённые документы, возвращает источники и статусы. Доступ ограничен выбранным проектом; комплектность учитывает missing и candidate.
- UM-T06: вложение чата отсутствует в базе до отдельного импорта. После импорта документ доступен через обычный поиск; неоднозначная зона или редакция требует review.
