"""A gap may hide a new GN section without removing the enclosing paragraph."""

import fixture_factory as fixtures
import pytest
from docx import Document as Word
from docx.oxml import OxmlElement

from design_requirement_checker.application import import_document, verify_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    MatchType,
    Resolution,
)

ALARM = CheckItem("a", "A", "ALARM", "Signal", expected_description="Delay2s")
OTHER = CheckItem("b", "B", "Other", "Motor", expected_description="Delay3s")


def _table(doc, actual="Delay2s"):
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = actual


def _verify(doc, tmp_path, *items):
    path = tmp_path / "section.docx"
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    outcome = verify_document(document, items)
    assert path.read_bytes() == original
    for result in outcome.results:
        for hit in result.evidence:
            source = next(b for b in document.blocks if b.block_id == hit.block_id)
            assert source.text == hit.raw_text
    return document, outcome.results


def _assert_uncertain(result):
    assert result.resolution is Resolution.UNRESOLVED
    assert result.status is None
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert result.review_reasons == ("uncertain-function-table",)
    assert all(hit.match_type is not MatchType.TABLE_DESCRIPTION for hit in result.evidence)


@pytest.mark.parametrize("wrapper", ["sdt", "customXml", "alternate", "ins"])
@pytest.mark.parametrize(
    ("left", "hidden", "right", "actual"),
    [
        ("", "GN37：Other", "", "Delay2s"),
        ("", "GN37：", "Other", "Delay3s"),
        ("G", "N", "37：Other", "Delay2s"),
        ("GN", "37", "：Other", "Delay3s"),
        ("　 GN37 ", "：", "Other", "Delay2s"),
    ],
)
def test_hidden_gn_prefix_blocks_comparison(tmp_path, wrapper, left, hidden, right, actual):
    doc = Word()
    doc.add_paragraph("GN36：ALARM")
    fixtures.add_interrupted_paragraph(doc, left, hidden, right, wrapper)
    _table(doc, actual)
    document, (result,) = _verify(doc, tmp_path, ALARM)
    assert document.coverage is Coverage.LIMITED
    assert not document.body_gaps
    assert document.blocks[1].text == left + right
    assert document.blocks[1].text_gaps == (len(left),)
    _assert_uncertain(result)
    expected = [(MatchType.FUNCTION_NAME, "body:p0", (5, 10))]
    if actual == "Delay2s":
        expected.append((MatchType.EXPECTED_DESCRIPTION, "t0r1c0:table-cell:p0", (0, 7)))
    assert [(e.match_type, e.block_id, e.matched_span) for e in result.evidence] == expected


def test_shared_expected_text_preserves_candidates_on_both_sides_of_a_hidden_heading(tmp_path):
    from dataclasses import replace

    doc = Word()
    doc.add_paragraph("GN36：ALARM")
    fixtures.add_interrupted_paragraph(doc, "GN", "37：Other", "", "sdt")
    _table(doc)
    doc.add_paragraph("GN38：Other")
    _table(doc)
    other = replace(OTHER, expected_description="Delay2s")
    _, (alarm, linked) = _verify(doc, tmp_path, ALARM, other)
    _assert_uncertain(alarm)
    assert linked.status is CheckStatus.CONFIGURED
    assert linked.comparison_state is ComparisonState.SAME
    assert linked.primary_evidence_id == "b@6:3"
    assert [e.evidence_id for e in alarm.evidence] == ["a@0:0", "a@3:1", "a@6:2"]
    assert [e.evidence_id for e in linked.evidence] == ["b@3:0", "b@4:1", "b@6:2", "b@6:3"]
    for result in (alarm, linked):
        assert [
            (e.block_id, e.matched_span, e.comparison_blocker)
            for e in result.evidence
            if e.match_type is MatchType.EXPECTED_DESCRIPTION
        ] == [
            (f"t{i}r1c0:table-cell:p0", (0, 7), "unassociated-expected-description") for i in (0, 1)
        ]


def test_intervening_omissions_retain_independent_hits_and_restart_at_visible_heading(tmp_path):
    doc = Word()
    doc.add_paragraph("GN36：ALARM")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "unrelated"
    doc.add_paragraph("Signal")
    fixtures.add_interrupted_paragraph(doc, "　", "GN37：Other", "", "sdt")
    doc.add_table(rows=0, cols=1)
    doc.add_paragraph("Introduction")
    fixtures.add_interrupted_paragraph(doc, "GN", "38", ":Other", "customXml")
    _table(doc)
    doc.add_paragraph("GN39:Other")
    _table(doc, "Delay3s")
    _, (alarm, other) = _verify(doc, tmp_path, ALARM, OTHER)
    _assert_uncertain(alarm)
    assert [(e.match_type, e.block_id) for e in alarm.evidence] == [
        (MatchType.FUNCTION_NAME, "body:p0"),
        (MatchType.EXACT, "body:p1"),
        (MatchType.EXPECTED_DESCRIPTION, "t2r1c0:table-cell:p0"),
    ]
    assert other.status is CheckStatus.CONFIGURED
    assert other.comparison_state is ComparisonState.SAME
    assert any(
        e.match_type is MatchType.TABLE_DESCRIPTION and e.block_id == "t3r1c0:table-cell:p0"
        for e in other.evidence
    )


@pytest.mark.parametrize("position", ["before", "after", "mid-prose", "ordinary", "layout"])
def test_unrelated_gaps_and_layout_keep_reliable_link(tmp_path, position):
    doc = Word()
    if position == "before":
        fixtures.add_interrupted_paragraph(doc, "", "GN35：Other", "", "sdt")
    doc.add_paragraph("GN36：ALARM")
    if position == "mid-prose":
        fixtures.add_interrupted_paragraph(doc, "Notes ", "omitted", " on wiring", "sdt")
    if position == "layout":
        paragraph = doc.add_paragraph()
        paragraph.add_run()._r.append(OxmlElement("w:lastRenderedPageBreak"))
        paragraph.add_run()._r.append(OxmlElement("w:softHyphen"))
    doc.add_paragraph("Introduction")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "other table"
    _table(doc, "Delay3s")
    if position == "after":
        fixtures.add_interrupted_paragraph(doc, "", "GN37：Other", "", "ins")
    document, (result,) = _verify(doc, tmp_path, ALARM)
    if position in ("ordinary", "layout"):
        assert document.coverage is Coverage.COMPLETE
    else:
        assert document.coverage is Coverage.LIMITED
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.DIFFERENT
    assert result.evidence[-1].block_id == "t1r1c0:table-cell:p0"
