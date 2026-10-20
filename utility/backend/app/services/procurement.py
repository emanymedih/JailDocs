"""Deterministic procurement table readers and explainable material suggestions.

Readers preserve source coordinates and raw cell values. They never confirm a match or
invent a missing value; reviewed persistence is handled by the procurement domain service.
"""

import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.etree import ElementTree

from pypdf import PdfReader


@dataclass(frozen=True)
class SourceRow:
    source_row_key: str
    line_no: str | None
    raw_name: str
    raw_article: str | None
    raw_manufacturer: str | None
    raw_quantity: str | None
    raw_unit: str | None
    quantity_scaled: int | None
    field_anchors: dict[str, dict[str, str | int]]
    errors: tuple[str, ...]


@dataclass(frozen=True)
class MatchCandidate:
    material_id: str
    score: float
    factors: dict[str, float]
    blocking_conflicts: tuple[str, ...]


HEADER_ALIASES: dict[str, frozenset[str]] = {
    "line_no": frozenset({"№", "номер", "номер строки", "line", "line no"}),
    "name": frozenset(
        {
            "наименование",
            "наименование товара",
            "товар",
            "описание",
            "материал",
            "name",
            "description",
        }
    ),
    "article": frozenset({"артикул", "код товара", "sku", "article"}),
    "manufacturer": frozenset({"производитель", "изготовитель", "manufacturer"}),
    "quantity": frozenset({"количество", "кол-во", "qty", "quantity"}),
    "unit": frozenset({"ед. изм.", "единица измерения", "ед.изм", "unit"}),
}
CSV_ENCODINGS = ("utf-8-sig", "cp1251")
CONFLICT_FAMILIES = (
    frozenset({"FRHF", "FRLS"}),
    frozenset({"СМД", "СМО"}),
)


def _norm(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _field(header: str) -> str | None:
    normalized = _norm(header).rstrip(":")
    for name, aliases in HEADER_ALIASES.items():
        if normalized in {_norm(alias) for alias in aliases}:
            return name
    return None


def _quantity(raw: str | None) -> tuple[int | None, str | None]:
    if raw is None or not raw.strip():
        return None, "quantity_missing"
    value = raw.strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        decimal = Decimal(value)
    except InvalidOperation:
        return None, "quantity_invalid"
    exponent = int(decimal.as_tuple().exponent)
    if not decimal.is_finite() or decimal < 0 or exponent < -6:
        return None, "quantity_invalid"
    scaled = decimal * 1_000_000
    if scaled > 2**63 - 1:
        return None, "quantity_overflow"
    return int(scaled), None


def _rows_from_csv(content: bytes) -> tuple[list[list[str]], str]:
    decoded: str | None = None
    for encoding in CSV_ENCODINGS:
        try:
            decoded = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise ValueError("CSV encoding is not supported")
    sample = decoded[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        reader = csv.reader(io.StringIO(decoded), delimiter=";")
    else:
        reader = csv.reader(io.StringIO(decoded), dialect)
    return [row for row in reader], "csv"


def _column_index(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference.upper())
    if letters is None:
        raise ValueError("Invalid spreadsheet cell reference")
    result = 0
    for char in letters.group(0):
        result = result * 26 + ord(char) - 64
    return result - 1


def _xlsx_rows(content: bytes) -> list[tuple[str, list[list[str]]]]:
    """Read XLSX worksheet values without extracting archive members to disk."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        infos = archive.infolist()
        if len(infos) > 10_000 or sum(info.file_size for info in infos) > 500 * 1024 * 1024:
            raise ValueError("Spreadsheet exceeds inspection limits")
        names = {info.filename for info in infos}
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in root]
        wb = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relation_map = {
            row.attrib["Id"]: row.attrib["Target"] for row in rels if "Id" in row.attrib
        }
        ns = {
            "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        }
        result: list[tuple[str, list[list[str]]]] = []
        for sheet in wb.findall("main:sheets/main:sheet", ns):
            name = sheet.attrib.get("name", "Sheet")
            rel_id = sheet.attrib.get(f"{{{ns['rel']}}}id")
            target = relation_map.get(rel_id or "")
            if target is None:
                continue
            sheet_path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            if sheet_path not in names:
                raise ValueError("Spreadsheet references a missing sheet")
            root = ElementTree.fromstring(archive.read(sheet_path))
            rows: list[list[str]] = []
            for row in root.findall(".//main:sheetData/main:row", ns):
                cells: dict[int, str] = {}
                for cell in row.findall("main:c", ns):
                    index = _column_index(cell.attrib.get("r", "A1"))
                    cell_type = cell.attrib.get("t")
                    value = cell.find("main:v", ns)
                    if cell_type == "inlineStr":
                        inline = cell.find("main:is", ns)
                        text = "" if inline is None else "".join(inline.itertext())
                    elif value is None or value.text is None:
                        text = ""
                    elif cell_type == "s":
                        text = shared[int(value.text)]
                    else:
                        text = value.text
                    cells[index] = text
                rows.append([cells.get(i, "") for i in range(max(cells, default=-1) + 1)])
            result.append((name, rows))
        return result


def _parse_table(rows: list[list[str]], location: str) -> list[SourceRow]:
    header_at: int | None = None
    columns: dict[str, int] = {}
    for index, row in enumerate(rows[:10]):
        found = {name: pos for pos, cell in enumerate(row) if (name := _field(cell))}
        if "name" in found:
            header_at, columns = index, found
            break
    if header_at is None:
        raise ValueError("No procurement item name column was found")

    output: list[SourceRow] = []
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        if not any(cell.strip() for cell in row):
            continue
        raw_name = _cell_value(row, columns, "name")
        raw_line = _cell_value(row, columns, "line_no")
        raw_article = _cell_value(row, columns, "article") or None
        raw_manufacturer = _cell_value(row, columns, "manufacturer") or None
        raw_quantity = _cell_value(row, columns, "quantity") or None
        raw_unit = _cell_value(row, columns, "unit") or None
        quantity_scaled, quantity_error = _quantity(raw_quantity)
        errors_list = [quantity_error] if quantity_error else []
        if not raw_name:
            errors_list.append("name_missing")
        if raw_unit and _norm(raw_unit) not in {
            "м",
            "метр",
            "метры",
            "шт",
            "шт.",
            "штука",
            "штуки",
            "уп",
            "уп.",
            "упаковка",
            "компл",
            "компл.",
            "комплект",
            "кг",
            "килограмм",
            "т",
            "тонна",
            "м2",
            "м²",
            "м3",
            "м³",
            "л",
            "литр",
        }:
            errors_list.append("unit_unrecognized")
        errors = tuple(errors_list)
        anchors: dict[str, dict[str, str | int]] = {}
        for field, column in columns.items():
            if column >= len(row) or not row[column].strip():
                continue
            anchors[field] = {
                "kind": location.split(":", 1)[0],
                "source": location,
                "row": offset,
                "column": column + 1,
            }
        output.append(
            SourceRow(
                source_row_key=f"{location}:r{offset}",
                line_no=raw_line or None,
                raw_name=raw_name,
                raw_article=raw_article,
                raw_manufacturer=raw_manufacturer,
                raw_quantity=raw_quantity,
                raw_unit=raw_unit,
                quantity_scaled=quantity_scaled,
                field_anchors=anchors,
                errors=errors,
            )
        )
    return output


def _cell_value(row: list[str], columns: dict[str, int], key: str) -> str:
    column = columns.get(key)
    return row[column].strip() if column is not None and column < len(row) else ""


def parse_procurement_table(filename: str, content: bytes) -> list[SourceRow]:
    """Parse tabular rows, keeping the physical page/sheet/line as source identity."""
    suffix = filename.rsplit(".", 1)[-1].casefold() if "." in filename else ""
    if suffix == "csv":
        rows, kind = _rows_from_csv(content)
        return _parse_table(rows, kind)
    if suffix == "xlsx":
        return [
            parsed
            for sheet, rows in _xlsx_rows(content)
            for parsed in _parse_table(rows, f"xlsx:{sheet}")
        ]
    if suffix == "pdf":
        reader = PdfReader(io.BytesIO(content), strict=True)
        if len(reader.pages) > 200:
            raise ValueError("PDF exceeds the 200-page inspection limit")
        result: list[SourceRow] = []
        for page_no, page in enumerate(reader.pages, start=1):
            text = ""
            if "/Contents" in page:
                text = page.extract_text(extraction_mode="layout") or ""
            if not text.strip():
                raise ValueError(f"Page {page_no} has no selectable text; OCR is required")
            lines = [re.split(r"\s{2,}", line.strip()) for line in text.splitlines()]
            if not any("name" in {_field(cell) for cell in line} for line in lines[:10]):
                raise ValueError(f"Page {page_no} has no reviewable table header")
            result.extend(_parse_table(lines, f"pdf:p{page_no}"))
        if not result:
            raise ValueError("PDF contains no reviewable procurement lines")
        return result
    raise ValueError("Procurement table parser supports CSV, XLSX and text PDF files")


def manual_pdf_rows(content: bytes, rows: list[dict[str, str | int | None]]) -> list[SourceRow]:
    """Map owner-entered PDF lines to explicit page anchors, without guessing missing data."""
    reader = PdfReader(io.BytesIO(content), strict=True)
    if len(reader.pages) > 200:
        raise ValueError("PDF exceeds the 200-page inspection limit")
    output: list[SourceRow] = []
    for index, row in enumerate(rows, start=1):
        page = row["page"]
        if not isinstance(page, int) or not 1 <= page <= len(reader.pages):
            raise ValueError("Manual row references an invalid PDF page")
        name = str(row.get("name") or "").strip()
        if not name:
            raise ValueError("Manual row requires a source name")
        quantity = str(row["quantity"]).strip() if row.get("quantity") is not None else None
        scaled, quantity_error = _quantity(quantity)
        raw_values = {
            "name": name,
            "line_no": row.get("line_no"),
            "article": row.get("article"),
            "manufacturer": row.get("manufacturer"),
            "quantity": quantity,
            "unit": row.get("unit"),
        }
        anchors: dict[str, dict[str, str | int]] = {}
        for key, value in raw_values.items():
            if value is not None and str(value).strip():
                anchors[key] = {"kind": "pdf", "source": f"pdf:p{page}", "page": page, "row": index}
        output.append(
            SourceRow(
                source_row_key=f"pdf:p{page}:manual:r{index}",
                line_no=str(row["line_no"]).strip() if row.get("line_no") else None,
                raw_name=name,
                raw_article=str(row["article"]).strip() if row.get("article") else None,
                raw_manufacturer=str(row["manufacturer"]).strip()
                if row.get("manufacturer")
                else None,
                raw_quantity=quantity,
                raw_unit=str(row["unit"]).strip() if row.get("unit") else None,
                quantity_scaled=scaled,
                field_anchors=anchors,
                errors=(quantity_error,) if quantity_error else (),
            )
        )
    return output


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[\w]+", _norm(value).upper(), flags=re.UNICODE))


def _conflicts(left: str, right: str) -> tuple[str, ...]:
    left_tokens, right_tokens = _tokens(left), _tokens(right)
    conflicts: list[str] = []
    for family in CONFLICT_FAMILIES:
        left_found, right_found = left_tokens & family, right_tokens & family
        if left_found and right_found and left_found != right_found:
            conflicts.append(
                f"incompatible:{'/'.join(sorted(left_found))}!={'/'.join(sorted(right_found))}"
            )
    return tuple(conflicts)


def _article_conflict(left: str | None, right: str) -> str | None:
    if left and right and _norm(left) != _norm(right):
        return f"incompatible_article:{left}!={right}"
    return None


def suggest_material_matches(
    raw_name: str,
    raw_article: str | None,
    raw_manufacturer: str | None,
    materials: list[dict[str, Any]],
) -> list[MatchCandidate]:
    """Return scored candidates; score and exactness never create a confirmed match."""
    results: list[MatchCandidate] = []
    row_tokens = _tokens(raw_name)
    for material in materials:
        name = str(material.get("name", ""))
        article = str(material.get("article") or "")
        manufacturer = str(material.get("manufacturer") or "")
        brand = str(material.get("brand") or "")
        factors: dict[str, float] = {}
        if raw_article and article:
            factors["article_raw_exact"] = float(raw_article == article)
            factors["article_exact"] = float(_norm(raw_article) == _norm(article))
        if raw_manufacturer and manufacturer:
            factors["manufacturer_exact"] = float(_norm(raw_manufacturer) == _norm(manufacturer))
        if raw_manufacturer and brand:
            factors["brand_exact"] = float(_norm(raw_manufacturer) == _norm(brand))
        candidate_model = str(material.get("model") or "")
        if candidate_model:
            factors["model_exact"] = float(_norm(candidate_model) in _norm(raw_name))
        technical_pattern = re.compile(
            r"(?:\d+[xх×]\d+(?:[xх×][\d,.]+)?|Ø\s*\d+|FRHF|FRLS|СМД|СМО|CAT\.?\w+)", re.I
        )
        row_technical = {_norm(token) for token in technical_pattern.findall(raw_name)}
        candidate_technical = {
            _norm(token) for token in technical_pattern.findall(name + " " + candidate_model)
        }
        if row_technical and candidate_technical:
            factors["technical_tokens"] = len(row_technical & candidate_technical) / len(
                row_technical | candidate_technical
            )
        row_semantic = row_tokens - {token.upper() for token in technical_pattern.findall(raw_name)}
        candidate_semantic = _tokens(name + " " + candidate_model) - {
            token.upper() for token in technical_pattern.findall(name + " " + candidate_model)
        }
        if row_semantic and candidate_semantic:
            factors["name_tokens"] = len(row_semantic & candidate_semantic) / len(
                row_semantic | candidate_semantic
            )
        weighted = (
            0.40
            * (
                factors.get("article_raw_exact", 0.0)
                + 0.75
                * max(
                    0.0,
                    factors.get("article_exact", 0.0) - factors.get("article_raw_exact", 0.0),
                )
            )
            + 0.20 * max(factors.get("manufacturer_exact", 0.0), factors.get("brand_exact", 0.0))
            + 0.20 * factors.get("model_exact", 0.0)
            + 0.15 * factors.get("technical_tokens", 0.0)
            + 0.05 * factors.get("name_tokens", 0.0)
        )
        blocking = list(_conflicts(raw_name, name))
        article_conflict = _article_conflict(raw_article, article)
        if article_conflict:
            blocking.append(article_conflict)
        semantic_overlap = len(row_semantic & candidate_semantic)
        has_strong_signal = any(
            factors.get(key, 0.0) > 0
            for key in (
                "article_exact",
                "manufacturer_exact",
                "brand_exact",
                "model_exact",
                "technical_tokens",
            )
        )
        if blocking or has_strong_signal or semantic_overlap >= 2:
            results.append(
                MatchCandidate(
                    material_id=str(material["id"]),
                    score=round(weighted, 6),
                    factors=factors,
                    blocking_conflicts=tuple(blocking),
                )
            )
    return sorted(results, key=lambda row: (-row.score, row.material_id))
