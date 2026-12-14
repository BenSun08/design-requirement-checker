"""Coverage in regions deliberately omitted from searchable body text."""

import fixture_factory as fixtures
import pytest
from docx import Document as Word
from docx.oxml import parse_xml
from docx.oxml.ns import qn

from design_requirement_checker.application import import_document, verify_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    MatchType,
    Resolution,
    TableCellCoordinates,
)

ALARM = CheckItem("a", "A", "ALARM", "Signal", expected_description="Delay2s")
PARTS = [
    prefix + side for prefix in ("", "first_page_", "even_page_") for side in ("header", "footer")
]


def _review(path):
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    alarm, hidden = verify_document(
        document, (ALARM, CheckItem("h", "H", "Other", "HIDDEN"))
    ).results
    assert path.read_bytes() == original
    assert hidden.status is CheckStatus.MISSING and not hidden.evidence
    assert [b.text for b in document.blocks if b.text] == [
        "GN36：ALARM",
        "功能描述",
        "KEEP",
        "Delay2s",
    ]
    return document, alarm


def _uncertain(alarm):
    assert alarm.resolution is Resolution.UNRESOLVED and alarm.status is None
    assert alarm.comparison_state is ComparisonState.NOT_COMPARED
    assert alarm.review_reasons == ("uncertain-function-table",)
    assert [(e.match_type, e.block_id) for e in alarm.evidence] == [
        (MatchType.FUNCTION_NAME, "body:p0"),
        (MatchType.EXPECTED_DESCRIPTION, "t0r1c1:table-cell:p0"),
    ]


@pytest.mark.parametrize("part", [*PARTS, "continuation"])
@pytest.mark.parametrize("content", ["chunk", "paragraph-change", "run-change", "hyphen", "nested"])
def test_exclusion_without_visible_text(tmp_path, part, content):
    document, alarm = _review(fixtures.build_skipped_part(tmp_path / "part.docx", part, content))
    assert document.coverage is Coverage.LIMITED
    if part == "continuation":
        assert document.limited_table_indices == {0}
        assert "merged-cell-continuation-content-excluded" in document.warnings
        _uncertain(alarm)
    else:
        side = part.split("_")[-1]
        assert document.warnings == (f"{side}-content-not-checked",)
        assert not document.limited_table_indices
        assert alarm.status is CheckStatus.CONFIGURED
        assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("part", [*PARTS, "continuation"])
@pytest.mark.parametrize("content", ["empty", "layout"])
def test_empty_or_formatting_only_region_is_not_content(tmp_path, part, content):
    document, alarm = _review(fixtures.build_skipped_part(tmp_path / "part.docx", part, content))
    assert document.coverage is Coverage.COMPLETE and not document.warnings
    assert not document.limited_table_indices
    assert alarm.status is CheckStatus.CONFIGURED
    assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("change", ["grid", "exceptions", "section"])
def test_prior_grid_or_property_snapshot_is_not_current(tmp_path, change):
    path = fixtures.build_skipped_part(tmp_path / "table.docx", "continuation", "empty")
    doc = Word(path)
    table = doc.tables[0]
    if change == "grid":
        table._tbl.tblGrid.append(
            parse_xml(
                f'<w:tblGridChange {fixtures.NSDECL} w:id="4">'
                '<w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid></w:tblGridChange>'
            )
        )
    elif change == "exceptions":
        table.rows[0]._tr.insert(
            0,
            parse_xml(
                f'<w:tblPrEx {fixtures.NSDECL}><w:tblPrExChange w:id="5" w:author="A">'
                "<w:tblPrEx/></w:tblPrExChange></w:tblPrEx>"
            ),
        )
    else:
        doc.element.body.find(qn("w:sectPr")).append(
            parse_xml(
                f'<w:sectPrChange {fixtures.NSDECL} w:id="6" w:author="A">'
                "<w:sectPr/></w:sectPrChange>"
            )
        )
    doc.save(path)
    document, alarm = _review(path)
    assert document.coverage is Coverage.LIMITED
    assert "tracked-revisions-unsupported" in document.warnings
    source = next(b for b in document.blocks if b.text == "Delay2s")
    assert source.location.cell == TableCellCoordinates(0, 1, 1)
    if change == "section":
        assert not document.limited_table_indices
        assert alarm.status is CheckStatus.CONFIGURED
        assert alarm.comparison_state is ComparisonState.SAME
    else:
        assert document.limited_table_indices == {0}
        _uncertain(alarm)
