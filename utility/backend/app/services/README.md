# Application services

`domain/procurement.py` реализует project-scoped parse/review транзакции B02,
`procurement.py` — детерминированный разбор CSV/XLSX и explainable matching.
Следующие модули: quality, rag, completeness, actualwork, workdocs и export.
Именно сервис проверяет principal/project, expected versions и domain invariants.
REST и MCP adapters не дублируют эту логику. Внешний OCR/LLM в тестах не используется.
