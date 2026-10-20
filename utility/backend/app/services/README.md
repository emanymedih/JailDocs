# Application services

В этапе 1 здесь появятся ingestion, jobs и review; следующие модули:
matching, rag, completeness, actualwork, workdocs и export.
Именно сервис проверяет principal/project, expected versions и domain invariants.
REST и MCP adapters не дублируют эту логику. Этап 0 сохраняет только контракты.
