# MCP контракт

Каталог 14 инструментов формируется из `backend/app/registry.py` и Pydantic DTO.
`contracts/mcp-tools.json` содержит inputSchema/outputSchema и annotations.
Stub использует официальный `mcp==1.30.0` и реальный stdio transport.
Тест запускает отдельный процесс, проходит initialize, tools/list,
resources/templates/list и tools/call. Возврат NOT_IMPLEMENTED имеет isError=true.

| Группа | Инструменты | Реальные операции появятся |
| --- | --- | --- |
| Материалы/качество | search_materials, get_material, find_quality_documents, get_quality_document | этап 3 |
| Поиск | search_sources | этап 4 |
| Рабочая ИД | list_working_documents, get_working_document, get_current_work_file | этап 6 |
| Факт/комплект | list_actual_work, get_procurement_summary, check_completeness | этап 8 |
| Изменения | prepare_work_upload, create_work_revision, build_quality_package | этап 8 |

Resources: `idoc://blob/{id}`, `idoc://work-revision/{id}`, `idoc://export/{id}`.
После реализации resource возвращает MIME и bytes или ограниченный download
handle. Локальный путь клиента не принимается. UUID resource всегда разрешается
через доступную проектную сущность и actual visibility, включая current/history.

Success envelope: schema_version, entity_id/type, display_name, facts, links,
sources, files, warnings, cursor. У каждой связи собственный status/evidence.
Метаданные upload handle ограничены principal/target/size/TTL 60 минут.
Expected context/current обязательны; произвольный upload ID не даёт доступа.

ReadOnly hints описывают характер действия; backend authorization остаётся
обязательной. Prepare/upload/revision требуют workdocs:write; export получает
только данные в scope. Agent не получает confirm-material/quality/actual tools.
Cloud provider хоста может получить выбранные данные: D05 блокирует реальные
подключения до настройки разрешённого scope. Stub не обращается к архиву/cloud.

Проверка DTO в call_tool обязательна также для правил, которые JSON Schema
не выражает: хотя бы один критерий, порядок дат, безопасный filename.
SDK validation и domain authorization проверяются раздельно.
