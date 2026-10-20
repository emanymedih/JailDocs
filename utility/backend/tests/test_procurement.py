"""Deterministic table parsing and explainable procurement material suggestions."""

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from app.services.procurement import parse_procurement_table, suggest_material_matches

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def test_upd_fixture_preserves_all_ten_rows_raw_values_and_provenance():
    parsed = parse_procurement_table("УПД.csv", (FIXTURES / "upd_10.csv").read_bytes())

    assert len(parsed) == 10
    assert parsed[0].raw_name == "Кабель КПСнг(А)-FRHF 1x2x0,5"
    assert parsed[0].raw_quantity == "300"
    assert parsed[0].raw_unit == "м"
    assert parsed[0].quantity_scaled == 300_000_000
    assert parsed[0].field_anchors["name"] == {
        "kind": "csv",
        "source": "csv",
        "row": 2,
        "column": 2,
    }
    assert parsed[-1].raw_name == "Маркировка кабеля"
    assert parsed[-1].quantity_scaled is None
    assert parsed[-1].errors == ("quantity_missing",)


def test_fourteen_row_uc_fixture_keeps_duplicate_line_numbers_as_distinct_source_rows():
    parsed = parse_procurement_table(
        "specification.csv", (FIXTURES / "procurement_uc01_14.csv").read_bytes()
    )

    assert len(parsed) == 14
    assert parsed[0].source_row_key == "csv:r2"
    assert parsed[1].source_row_key == "csv:r3"
    assert all(row.source_row_key != row.line_no for row in parsed)
    assert parsed[-2].raw_name == "Неидентифицированный комплект"
    assert parsed[-1].raw_article is None


def test_matcher_explains_candidates_and_blocks_conflicting_technical_tokens():
    materials = [
        {
            "id": "frhf",
            "name": "Кабель КПСнг(А)-FRHF 1x2x0,5",
            "article": "KPS-05",
            "manufacturer": "ТехКабель",
        },
        {
            "id": "frls",
            "name": "Кабель КПСнг(А)-FRLS 1x2x0,5",
            "article": "KPS-05",
            "manufacturer": "ТехКабель",
        },
        {"id": "smd", "name": "Скоба СМД 19–20", "article": "SMD-20", "manufacturer": "Метиз"},
        {"id": "smo", "name": "Скоба СМО 19–20", "article": "SMD-20", "manufacturer": "Метиз"},
    ]
    cable = suggest_material_matches(
        "Кабель КПСнг(А)-FRHF 1x2x0,5", "KPS-05", "ТехКабель", materials
    )
    by_id = {candidate.material_id: candidate for candidate in cable}
    assert by_id["frhf"].score > by_id["frls"].score
    assert not by_id["frhf"].blocking_conflicts
    assert any("FRHF" in item and "FRLS" in item for item in by_id["frls"].blocking_conflicts)

    bracket = suggest_material_matches("Скоба СМД 19–20", "SMD-20", "Метиз", materials)
    by_id = {candidate.material_id: candidate for candidate in bracket}
    assert any("СМД" in item and "СМО" in item for item in by_id["smo"].blocking_conflicts)


def test_matcher_can_only_return_candidates_and_never_marks_a_match_confirmed():
    result = suggest_material_matches(
        "Кабель КПСнг(А)-FRHF 1x2x0,5",
        "KPS-05",
        "ТехКабель",
        [
            {
                "id": "m1",
                "name": "Кабель КПСнг(А)-FRHF 1x2x0,5",
                "article": "KPS-05",
                "manufacturer": "ТехКабель",
            }
        ],
    )
    assert len(result) == 1
    assert result[0].score == 0.8
    assert result[0].factors["article_exact"] == 1.0


def test_xlsx_inline_strings_keep_sheet_cell_anchors():
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as workbook:
        workbook.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Таблица" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        workbook.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
            "</Relationships>",
        )
        workbook.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Наименование</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>Количество</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>Кабель FRHF</t></is></c>'
            '<c r="B2"><v>12.5</v></c></row></sheetData></worksheet>',
        )
    parsed = parse_procurement_table("table.xlsx", archive.getvalue())
    assert len(parsed) == 1
    assert parsed[0].source_row_key == "xlsx:Таблица:r2"
    assert parsed[0].quantity_scaled == 12_500_000
    assert parsed[0].field_anchors["name"]["column"] == 1
