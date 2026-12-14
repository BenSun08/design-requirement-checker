"""Production DOCX search must consume only contiguous visible hits."""

import fixture_factory as fixtures
import pytest
from docx import Document as Word

from design_requirement_checker.application import import_document, verify_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckItemAlias,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    MatchType,
    Resolution,
    StrikeCoverage,
)


@pytest.mark.parametrize(
    ("item", "kind"),
    [
        (CheckItem("x", "X", "转换器", "DC/DC"), MatchType.EXACT),
        (
            CheckItem("x", "X", "转换器", "直流", aliases=(CheckItemAlias("a", "DC/DC"),)),
            MatchType.ALIAS,
        ),
        (CheckItem("x", "X", "DC/DC", "直流"), MatchType.FUNCTION_NAME),
        (
            CheckItem("x", "X", "转换器", "直流", expected_description="DC/DC"),
            MatchType.EXPECTED_DESCRIPTION,
        ),
    ],
)
def test_search_restarts_after_omission_for_each_field(tmp_path, item, kind):
    path = fixtures.build_review_segments(
        tmp_path / "converter.docx", (("DC/", True), ("DC/DC", False))
    )
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    assert document.coverage is Coverage.LIMITED
    assert document.blocks[0].text_gaps == (3,)
    (result,) = verify_document(document, (item,)).results
    (evidence,) = result.evidence
    assert evidence.matched_span == evidence.requirement_span == (3, 8)
    assert evidence.raw_text == "DC/DC/DC"
    assert evidence.strike_coverage is StrikeCoverage.NONE
    assert evidence.match_type is kind
    assert evidence.alias_id == ("a" if kind is MatchType.ALIAS else "")
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    if kind is MatchType.EXPECTED_DESCRIPTION:
        assert result.status is None and result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("expected-description-only",)
    else:
        assert result.status is CheckStatus.CONFIGURED
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("term", "segments", "spans"),
    [
        ("复位复位", ("复位", "复位复位", "复位", "复位复位"), [(2, 6), (8, 12)]),
        ("A: A", ("A：\t　", "A：　\tA"), [(4, 9)]),
        (" DC", ("A　", "\t DC"), [(2, 6)]),
        ("DC ", ("DC\t", "　A"), [(0, 3)]),
        ("DC/DC", ("DC/", "DC", "/DC"), []),
        ("DC DC", ("DC\t", "　DC"), []),
        ("DC/DC", ("DC/DC/DC",), [(0, 5)]),
    ],
)
def test_candidate_bounds_and_plain_non_overlap(tmp_path, term, segments, spans):
    path = fixtures.build_review_segments(
        tmp_path / "segments.docx", tuple((text, True) for text in segments)
    )
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    assert document.coverage is (Coverage.LIMITED if len(segments) > 1 else Coverage.COMPLETE)
    item = CheckItem("x", "X", "设备", term, expected_description=term)
    (result,) = verify_document(document, (item,)).results
    for description in (False, True):
        assert [
            e.matched_span
            for e in result.evidence
            if (e.match_type is MatchType.EXPECTED_DESCRIPTION) == description
        ] == spans
    assert result.status is (CheckStatus.STRUCK_OUT if spans else CheckStatus.MISSING)
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert all(e.strike_coverage is StrikeCoverage.FULL for e in result.evidence)
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("text", "status"),
    [("要求：禁止开启风机", CheckStatus.CONFIGURED), ("要求；禁止开启风机", None)],
)
def test_prohibition_policy_boundary(tmp_path, text, status):
    path = fixtures.build_review_prohibition(tmp_path / "fan.docx", text)
    document = import_document(path)
    (result,) = verify_document(document, (CheckItem("x", "X", "冷却风机", "开启风机"),)).results
    assert result.status is status
    assert result.review_reasons == (("leading-prohibition",) if status is None else ())


def test_gn_independent_table_identity_current_policy(tmp_path):
    doc = Word()
    doc.add_paragraph().add_run("GN48：冷却风机").font.strike = True
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "开启风机"
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = "温升时开启"
    path = tmp_path / "fan.docx"
    doc.save(path)
    item = CheckItem("x", "X", "冷却风机", "开启风机", expected_description="温升时开启")
    (result,) = verify_document(import_document(path), (item,)).results
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.SAME
