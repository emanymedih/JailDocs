"""One source for tool names, inputs and intended adapter permissions."""

from dataclasses import dataclass

from app import schemas as s


@dataclass(frozen=True)
class ToolContract:
    name: str
    request: type[s.Contract]
    description: str
    stage: int
    read_only: bool = True


TOOLS = (
    ToolContract("search_materials", s.SearchMaterials, "Search reviewed material identities", 3),
    ToolContract("get_material", s.GetMaterial, "Read a scoped material card", 3),
    ToolContract("find_quality_documents", s.FindQualityDocuments, "Find quality evidence", 3),
    ToolContract("get_quality_document", s.GetQualityDocument, "Read quality document sources", 3),
    ToolContract("search_sources", s.SearchSources, "Search scoped current source fragments", 4),
    ToolContract("list_working_documents", s.ListWorkingDocuments, "List scoped documents", 6),
    ToolContract("get_working_document", s.GetWorkingDocument, "Read current frozen context", 6),
    ToolContract(
        "get_current_work_file", s.GetCurrentWorkFile, "Resolve immutable current file", 6
    ),
    ToolContract("list_actual_work", s.ListActualWork, "Read actual installation by zone", 8),
    ToolContract("get_procurement_summary", s.GetProcurementSummary, "Read purchase totals", 8),
    ToolContract("check_completeness", s.CheckCompleteness, "Evaluate a versioned RuleSet", 8),
    ToolContract(
        "prepare_work_upload", s.PrepareWorkUpload, "Prepare scoped upload ticket", 8, False
    ),
    ToolContract("create_work_revision", s.CreateWorkRevision, "Commit DOCX and context", 8, False),
    ToolContract(
        "build_quality_package", s.BuildQualityPackage, "Create selected export job", 8, False
    ),
)

BY_NAME = {tool.name: tool for tool in TOOLS}
