"""Word table properties and merges unavailable through python-docx's public API."""

import fixture_factory as fixtures
import pytest
from docx import Document as WordDocument
from docx.oxml import parse_xml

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

_SPAN = '<w:gridSpan w:val="2"/>'
_BEFORE = '<w:gridBefore w:val="2"/>'
_VSTART = '<w:vMerge w:val="restart"/>'
_ALARM = CheckItem("a", "A", "AlarmName", "ALARM")
_KEEP = CheckItem("k", "K", "KeptName", "KEEP")
_GN = CheckItem("g", "G", "ALARM", "not present", expected_description="Delay2s")


def _alternate(*choices, fallback=None):
    branches = "".join(f'<mc:Choice Requires="w14">{c}</mc:Choice>' for c in choices)
    if fallback is not None:
        branches += f"<mc:Fallback>{fallback}</mc:Fallback>"
    return f"<mc:AlternateContent>{branches}</mc:AlternateContent>"


def _cell(text, props=""):
    return f"<w:tc><w:tcPr>{props}</w:tcPr><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"


def _check(tmp_path, rows, *items, cols=4, heading=False):
    doc = WordDocument()
    if heading:
        doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(rows=0, cols=cols)
    for row in rows:
        table._tbl.append(
            parse_xml(
                f"<w:tr {fixtures.NSDECL} "
                'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
                'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
                f"{row}</w:tr>"
            )
        )
    path = tmp_path / "table.docx"
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    results = verify_document(document, items).results
    assert path.read_bytes() == original
    return document, results


def _assert_unlinked(result):
    assert result.resolution is Resolution.UNRESOLVED
    assert result.status is None
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert result.review_reasons == ("uncertain-function-table",)
    assert [e.match_type for e in result.evidence] == [
        MatchType.FUNCTION_NAME,
        MatchType.EXPECTED_DESCRIPTION,
    ]


@pytest.mark.parametrize(
    "leading",
    [
        _cell("ID", _alternate(_SPAN, fallback=_SPAN)),
        f"<w:trPr>{_alternate(_BEFORE, fallback=_BEFORE)}</w:trPr>",
        _alternate(f"<w:trPr>{_BEFORE}</w:trPr>", fallback=f"<w:trPr>{_BEFORE}</w:trPr>"),
        _cell("ID", _alternate('<w:gridSpan w:val="1"/>', fallback=_SPAN)),
    ],
    ids=["span", "before", "row-properties", "fallback-span"],
)
def test_alternate_grid_must_not_compare_remarks(tmp_path, leading):
    header = _cell("ID", _SPAN) + _cell("功能描述") + _cell("备注")
    data = leading + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, heading=True)
    _assert_unlinked(result)
    assert result.evidence[1].block_id == "t0r1c2:table-cell:p0"
    assert doc.blocks[-1].location.cell == TableCellCoordinates(0, 1, 3)
    assert doc.coverage is Coverage.LIMITED
    assert doc.limited_table_indices == {0}
    assert "alternate-content-excluded" in doc.warnings


@pytest.mark.parametrize(
    ("span", "column", "ambiguous"),
    [
        (_alternate(_SPAN, _SPAN), 2, False),
        (_alternate(_SPAN, _SPAN, fallback=_SPAN), 2, False),
        (_alternate(_SPAN, '<w:gridSpan w:val="3"/>', fallback=_SPAN), 2, True),
        # Only the property is omitted. The retained cell occupies its default column.
        (_alternate(_SPAN, '<w:gridSpan w:val="3"/>'), 1, True),
        (_alternate(_SPAN, fallback=""), 1, True),
        (_alternate(_SPAN, fallback=_alternate("", fallback=_SPAN)), 2, True),
    ],
    ids=["no-fallback", "equal", "mixed", "absent-disagreement", "empty", "nested"],
)
@pytest.mark.parametrize("excluded", [False, True])
def test_alternate_widths_apply_inside_excluded_cells(tmp_path, span, column, ambiguous, excluded):
    first = _cell("ALARM", span)
    if excluded:
        first = f'<w:customXml w:element="hidden">{first}</w:customXml>'
    doc, (alarm, keep) = _check(tmp_path, [first + _cell("KEEP")], _ALARM, _KEEP)
    assert keep.status is CheckStatus.CONFIGURED
    (hit,) = keep.evidence
    assert hit.location.cell == TableCellCoordinates(0, 0, column)
    assert hit.raw_text == "KEEP" and hit.matched_span == (0, 4)
    assert doc.limited_table_indices == {0}
    assert "alternate-content-excluded" in doc.warnings
    assert ("ambiguous-alternate-grid" in doc.warnings) is ambiguous
    if excluded:
        assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    else:
        assert alarm.evidence[0].location.cell == TableCellCoordinates(0, 0, 0, column)


@pytest.mark.parametrize(
    "merge",
    [
        _alternate("<w:vMerge/>", fallback='<w:vMerge w:val="continue"/>'),
        _alternate("<w:vMerge/>", fallback=_VSTART),
        _alternate(_VSTART, fallback="<w:vMerge/>"),
        _alternate("<w:vMerge/>", fallback=""),
    ],
    ids=["implicit", "fallback-restart", "fallback-continuation", "empty-fallback"],
)
def test_possible_vertical_continuation_is_not_an_independent_hit(tmp_path, merge):
    rows = [
        _cell("Master", _VSTART) + _cell(""),
        _cell("ALARM", merge) + _cell("KEEP"),
    ]
    doc, (alarm, keep) = _check(tmp_path, rows, _ALARM, _KEEP, cols=2)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 1)
    assert doc.limited_table_indices == {0}
    assert "merged-cell-continuation-content-excluded" in doc.warnings


def test_alternate_cell_properties_preserve_nested_coordinates(tmp_path):
    width = _alternate(f"<w:tcPr>{_SPAN}</w:tcPr>", fallback=f"<w:tcPr>{_SPAN}</w:tcPr>")
    nested = (
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>"
        f"<w:tr>{_cell('ID', _alternate(_SPAN, fallback=_SPAN))}{_cell('KEEP')}</w:tr></w:tbl>"
    )
    row = f"<w:tc>{width}{nested}<w:p/></w:tc>{_cell('ALARM')}"
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=3)
    assert alarm.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)
    nested_location = keep.evidence[0].location
    assert nested_location.ancestor_path == (TableCellCoordinates(0, 0, 0, 2),)
    assert nested_location.cell == TableCellCoordinates(0, 0, 2)
    assert doc.limited_table_indices == {0}


def test_prior_cell_properties_do_not_replace_current_grid(tmp_path):
    previous = _alternate(_SPAN + "<w:vMerge/>", fallback=_SPAN + "<w:vMerge/>")
    change = f'<w:tcPrChange w:id="1" w:author="Test"><w:tcPr>{previous}</w:tcPr></w:tcPrChange>'
    row = _cell("ALARM", change) + _cell("KEEP")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=2)
    assert doc.limited_table_indices == {0}
    assert alarm.evidence[0].location.cell == TableCellCoordinates(0, 0, 0)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 1)


def test_alternate_tracked_cell_keeps_only_supported_sibling(tmp_path):
    marker = '<w:cellIns w:id="1" w:author="Test"/>'
    first = _cell("ALARM", _alternate(marker + _SPAN, fallback=_SPAN))
    doc, (alarm, keep) = _check(tmp_path, [first + _cell("KEEP")], _ALARM, _KEEP, cols=3)
    assert "tracked-revisions-unsupported" in doc.warnings
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)


def test_alternate_offset_and_continuation_after_excluded_spanned_cell(tmp_path):
    prefix = _alternate('<w:gridBefore w:val="1"/>', fallback=_BEFORE)
    hidden = _cell("ALARM", _alternate("", fallback=_SPAN))
    rows = [
        f"<w:trPr>{prefix}</w:trPr>" + _cell("master", _VSTART) + _cell(""),
        f'<w:customXml w:element="x">{hidden}</w:customXml>'
        + _cell("", "<w:vMerge/>")
        + _cell("KEEP"),
    ]
    doc, (alarm, keep) = _check(tmp_path, rows, _ALARM, _KEEP)
    assert "ambiguous-alternate-grid" in doc.warnings
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 2)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 3)


@pytest.mark.parametrize("value", ["0", "invalid"])
def test_invalid_choice_still_uses_the_fallback_span(tmp_path, value):
    width = _alternate(f'<w:gridSpan w:val="{value}"/>', fallback=_SPAN)
    row = _cell("ALARM", width) + _cell("KEEP")
    doc, (keep,) = _check(tmp_path, [row], _KEEP, cols=3)
    assert "invalid-table-grid" in doc.warnings
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)


@pytest.mark.parametrize(
    "wrapped",
    [
        '<w:customXml w:element="hidden">{}</w:customXml>',
        "<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>",
    ],
    ids=["custom", "control"],
)
def test_conflicting_alternatives_replace_whole_excluded_cells(tmp_path, wrapped):
    # A missing whole-cell fallback contributes zero when the branches disagree.
    hidden = _alternate(_cell("ALARM", _alternate(_SPAN)), _cell("ALARM"))
    row = wrapped.format(hidden) + _cell("KEEP")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=3)
    assert "ambiguous-alternate-grid" in doc.warnings
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 0)
