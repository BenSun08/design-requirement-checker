"""Function lists locate candidates but cannot establish a requirement on their own."""

import pytest
from docx import Document as Word
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from design_requirement_checker.application import import_document, verify_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckItemAlias,
    CheckStatus,
    ComparisonState,
    Document,
    MatchType,
    Resolution,
    StrikeCoverage,
    TableCellCoordinates,
)

_ITEM = CheckItem(
    "a",
    "A",
    "ALARM",
    "Arm:ON",
    aliases=(CheckItemAlias("s", "Signal"),),
    expected_description="Delay2s",
)


def _table(parent, text, headers=("序号", "功能")):
    table = parent.add_table(rows=2, cols=len(headers))
    for cell, header in zip(table.rows[0].cells, headers, strict=True):
        cell.text = header
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = text
    return table


def _verify(tmp_path, source, item=_ITEM):
    path = tmp_path / "summary.docx"
    source.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    (result,) = verify_document(document, (item,)).results
    assert path.read_bytes() == original
    return result


def _assert_summary_only(result, *additional_reasons):
    assert result.resolution is Resolution.UNRESOLVED
    assert result.status is None
    assert result.review_reasons == ("function-summary-only", *additional_reasons)
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    for hit in result.evidence:
        assert hit.comparison_state is ComparisonState.NOT_COMPARED
        if hit.match_type is not MatchType.EXPECTED_DESCRIPTION:
            assert hit.comparison_blocker == "function-table-locator"


@pytest.mark.parametrize(
    "term,method",
    [
        ("ALARM", MatchType.FUNCTION_NAME),
        ("Signal", MatchType.ALIAS),
        ("Arm:ON", MatchType.EXACT),
        ("Arm：ON", MatchType.NORMALIZED),
    ],
)
def test_summary_only_preserves_raw_identity(tmp_path, term, method):
    doc = Word()
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Introduction"
    table = _table(doc, "Other", (" 序号　", "　功能 "))
    table.add_row().cells[1].text = f"• {term}3s"
    result = _verify(tmp_path, doc)
    _assert_summary_only(result)
    (hit,) = result.evidence
    assert hit.match_type is method
    assert hit.location.cell == TableCellCoordinates(1, 2, 1)
    assert hit.raw_text == f"• {term}3s"
    assert hit.matched_span == (2, 2 + len(term))
    assert hit.requirement_span == (2, len(hit.raw_text))


@pytest.mark.parametrize("strike", [StrikeCoverage.PARTIAL, StrikeCoverage.FULL])
def test_struck_summary_is_not_a_struck_requirement(tmp_path, strike):
    doc = Word()
    paragraph = _table(doc, "AL").cell(1, 1).paragraphs[0]
    paragraph.runs[0].font.strike = True
    paragraph.add_run("ARM").font.strike = strike is StrikeCoverage.FULL
    result = _verify(tmp_path, doc)
    reasons = ("partial-strike",) if strike is StrikeCoverage.PARTIAL else ()
    _assert_summary_only(result, *reasons)
    (hit,) = result.evidence
    assert hit.strike_coverage is strike


def test_repeated_summaries_and_unassociated_description_still_need_review(tmp_path):
    doc = Word()
    _table(doc, "Signal").add_row().cells[1].text = "ALARM"
    doc.add_paragraph("Delay2s")
    _table(doc, "Arm:ON")
    result = _verify(tmp_path, doc)
    _assert_summary_only(result)
    assert [(e.raw_text, e.match_type) for e in result.evidence] == [
        ("Signal", MatchType.ALIAS),
        ("ALARM", MatchType.FUNCTION_NAME),
        ("Delay2s", MatchType.EXPECTED_DESCRIPTION),
        ("Arm:ON", MatchType.EXACT),
    ]


def test_summary_locator_preserves_prohibition_and_strike_conflict(tmp_path):
    doc = Word()
    table = _table(doc, "禁止ALARM")
    table.add_row().cells[1].paragraphs[0].add_run("Signal").font.strike = True
    result = _verify(tmp_path, doc)
    _assert_summary_only(result, "leading-prohibition", "active-and-struck-coexist")
    assert [e.strike_coverage for e in result.evidence] == [
        StrikeCoverage.NONE,
        StrikeCoverage.FULL,
    ]


def test_summary_locators_preserve_cross_item_ambiguity(tmp_path):
    doc = Word()
    _table(doc, "ALARM")
    path = tmp_path / "ambiguous.docx"
    doc.save(path)
    document = import_document(path)
    assert isinstance(document, Document)
    other = CheckItem("b", "B", "Indicator", "ALARM")
    results = verify_document(document, (_ITEM, other)).results
    assert len(results) == 2
    for result in results:
        _assert_summary_only(result, "ambiguous-function-identity")
        assert result.evidence[0].ambiguous


@pytest.mark.parametrize(
    "headers",
    [("编号", "功能"), ("序号", "功能描述"), ("功能", "序号"), ("序号", "功能", "备注")],
)
def test_similar_headers_do_not_create_a_summary(tmp_path, headers):
    doc = Word()
    _table(doc, "ALARM", headers)
    assert _verify(tmp_path, doc).status is CheckStatus.CONFIGURED


def test_blank_paragraphs_in_the_header_do_not_change_its_labels(tmp_path):
    doc = Word()
    table = _table(doc, "ALARM")
    table.cell(0, 1).add_paragraph("　")
    _assert_summary_only(_verify(tmp_path, doc))


def test_wider_data_row_with_omitted_header_cell_is_not_a_summary(tmp_path):
    doc = Word()
    table = _table(doc, "ALARM", ("序号", "功能", ""))
    table.cell(1, 2).text = "Delay2s"
    header = table.rows[0]._tr
    header.remove(header.tc_lst[-1])
    omitted = OxmlElement("w:gridAfter")
    omitted.set(qn("w:val"), "1")
    header.get_or_add_trPr().append(omitted)
    assert _verify(tmp_path, doc).status is CheckStatus.CONFIGURED


@pytest.mark.parametrize("extra", ["nested", "gap", "additional-text"])
def test_uncertain_header_does_not_create_a_summary(tmp_path, extra):
    doc = Word()
    header = _table(doc, "ALARM").cell(0, 1)
    if extra == "nested":
        header.add_table(rows=1, cols=1)
    elif extra == "gap":
        header.paragraphs[0].add_run()._r.append(OxmlElement("w:sym"))
    else:
        header.add_paragraph("备注")
    assert _verify(tmp_path, doc).status is CheckStatus.CONFIGURED


@pytest.mark.parametrize("place", ["nested", "serial"])
def test_only_top_level_function_column_counts(tmp_path, place):
    doc = Word()
    if place == "nested":
        _table(doc.add_table(rows=1, cols=1).cell(0, 0), "ALARM")
    else:
        _table(doc, "Other").cell(1, 0).text = "ALARM"
    assert _verify(tmp_path, doc).status is CheckStatus.CONFIGURED


def test_header_and_description_only_hits_are_not_summary_entries(tmp_path):
    doc = Word()
    _table(doc, "Delay2s")
    header = CheckItem("h", "H", "功能", "unused")
    assert _verify(tmp_path, doc, header).status is CheckStatus.CONFIGURED
    assert _verify(tmp_path, doc).review_reasons == ("expected-description-only",)


@pytest.mark.parametrize("section", ["body", "gn"])
def test_independent_requirement_keeps_its_comparison(tmp_path, section):
    doc = Word()
    _table(doc, "ALARM")
    if section == "gn":
        doc.add_paragraph("GN12：ALARM")
        _table(doc, "Delay2s", ("序号", "功能描述"))
    else:
        doc.add_paragraph("Arm:ON3s")
    result = _verify(tmp_path, doc)
    assert result.status is CheckStatus.CONFIGURED
    expected = ComparisonState.SAME if section == "gn" else ComparisonState.DIFFERENT
    assert result.comparison_state is expected
    assert result.evidence[0].raw_text == "ALARM"
    assert result.evidence[0].comparison_blocker != "function-table-locator"
    assert any(e.comparison_state is expected for e in result.evidence[1:])
