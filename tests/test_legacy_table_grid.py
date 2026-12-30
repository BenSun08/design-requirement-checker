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
    StrikeCoverage,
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


def _node(xml):
    return parse_xml(
        f"<w:root {fixtures.NSDECL} "
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
        f"{xml}</w:root>"
    )[0]


def _check(tmp_path, rows, *items, cols=4, heading=False):
    doc = WordDocument()
    if heading:
        doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(rows=0, cols=cols)
    for row in rows:
        table._tbl.append(_node(f"<w:tr>{row}</w:tr>"))
    return _check_document(tmp_path, doc, *items)


def _check_document(tmp_path, doc, *items):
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


_NARROW = '<w:gridCol w:w="1200"/>'
_WIDE = '<w:gridCol w:w="3600"/>'
_COLUMNS = _NARROW + _WIDE
_PRIOR_GRID = f"<w:tblGrid>{_COLUMNS}</w:tblGrid>"


def _function_table(source, heading="GN36：ALARM", description="Delay2s"):
    source.add_paragraph(heading)
    table = source.add_table(rows=2, cols=2)
    for index, text in enumerate(("ID", "功能描述", "1", description)):
        table.cell(*divmod(index, 2)).text = text
    return table


def _change(prior):
    return f'<w:tblGridChange w:id="4">{prior}</w:tblGridChange>'


def _revise_grid(table, content=_COLUMNS + _change(_PRIOR_GRID)):
    table._tbl.replace(table._tbl.tblGrid, _node(f"<w:tblGrid>{content}</w:tblGrid>"))


@pytest.mark.parametrize(
    "text,struck,status,comparison",
    [
        ("Delay2s", False, CheckStatus.CONFIGURED, ComparisonState.SAME),
        ("Delay3s", False, CheckStatus.CONFIGURED, ComparisonState.DIFFERENT),
        ("Delay2s", True, CheckStatus.STRUCK_OUT, ComparisonState.NOT_COMPARED),
    ],
    ids=["same", "different", "struck"],
)
def test_identical_grid_revision_keeps_gn_evidence(tmp_path, text, struck, status, comparison):
    source = WordDocument()
    table = _function_table(source, description=text)
    table.cell(1, 1).paragraphs[0].runs[0].font.strike = struck
    _revise_grid(table)
    doc, (result,) = _check_document(tmp_path, source, _GN)
    assert doc.coverage is Coverage.LIMITED
    assert doc.warnings == ("tracked-revisions-unsupported",)
    assert result.status is status
    assert result.comparison_state is comparison
    (hit,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
    assert hit.location.cell == TableCellCoordinates(0, 1, 1)
    assert hit.raw_text == text
    assert hit.strike_coverage is (StrikeCoverage.FULL if struck else StrikeCoverage.NONE)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(_COLUMNS + _change(_PRIOR_GRID.replace("1200", "1201")), id="width"),
        pytest.param(_WIDE + _NARROW + _change(_PRIOR_GRID), id="order"),
        pytest.param(_COLUMNS + _WIDE + _change(_PRIOR_GRID), id="count"),
        pytest.param(_COLUMNS + _change(""), id="missing"),
        pytest.param(_COLUMNS + _change(_PRIOR_GRID * 2), id="duplicate-grid"),
        pytest.param(_COLUMNS + _change(_PRIOR_GRID) * 2, id="duplicate-change"),
        pytest.param(_NARROW + _change(_PRIOR_GRID) + _WIDE, id="nonterminal"),
        pytest.param(_change("<w:tblGrid/>"), id="empty"),
        pytest.param(_COLUMNS + _change(f'<w:tblGrid w:foo="1">{_COLUMNS}</w:tblGrid>'), id="attr"),
        pytest.param(_COLUMNS + _change(_PRIOR_GRID + "extra"), id="non-layout-text"),
        pytest.param(_COLUMNS + _change(_PRIOR_GRID + "<w:unknown/>"), id="extra-sibling"),
        pytest.param(_COLUMNS + "<w:unknown/>" + _change(_PRIOR_GRID), id="extra-child"),
    ],
)
def test_unproven_grid_revision_blocks_gn_link(tmp_path, content):
    source = WordDocument()
    _revise_grid(_function_table(source), content)
    doc, (result,) = _check_document(tmp_path, source, _GN)
    assert doc.coverage is Coverage.LIMITED and doc.limited_table_indices == {0}
    assert "tracked-revisions-unsupported" in doc.warnings
    _assert_unlinked(result)


@pytest.mark.parametrize("other", ["property-revision", "alternate", "nested-change"])
def test_identical_grid_revision_does_not_hide_another_table_warning(tmp_path, other):
    source = WordDocument()
    table = _function_table(source)
    _revise_grid(table)
    if other == "nested-change":
        _revise_grid(table.cell(1, 0).add_table(1, 2), _WIDE + _NARROW + _change(_PRIOR_GRID))
    elif other == "property-revision":
        change = '<w:tblPrChange w:id="5" w:author="A"><w:tblPr/></w:tblPrChange>'
        table._tbl.tblPr.append(_node(change))
    else:
        table._tbl.tblPr.append(_node(_alternate("<w:bidiVisual/>", fallback="")))
    doc, (result,) = _check_document(tmp_path, source, _GN)
    assert doc.limited_table_indices == {0}
    assert "tracked-revisions-unsupported" in doc.warnings
    assert ("alternate-content-excluded" in doc.warnings) is (other == "alternate")
    _assert_unlinked(result)


def test_grid_revision_is_scoped_to_its_containing_table(tmp_path):
    source = WordDocument()
    _revise_grid(_function_table(source), _WIDE + _NARROW + _change(_PRIOR_GRID))
    second = _function_table(source, "GN37：KEEP", "Confirm")
    _revise_grid(second.cell(1, 0).add_table(1, 2), _COLUMNS + _change(f"\n  {_PRIOR_GRID}\n"))
    item = CheckItem("k", "K", "KEEP", "unused", expected_description="Confirm")
    doc, (alarm, keep) = _check_document(tmp_path, source, _GN, item)
    _assert_unlinked(alarm)
    assert doc.limited_table_indices == {0}
    assert doc.warnings == ("tracked-revisions-unsupported",)
    assert keep.status is CheckStatus.CONFIGURED
    assert keep.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("where", ["grid", "equal", "nested", "properties", "exception", "plain"])
def test_table_compatibility_properties_limit_only_the_affected_table(tmp_path, where):
    source = WordDocument()
    source.add_table(rows=1, cols=1).cell(0, 0).text = "KEEP"
    source.add_paragraph("GN36：ALARM")
    table = source.add_table(rows=2, cols=3)
    for index, text in enumerate(["ID", "功能描述", "备注", "1", "Delay2s", "Remarks"]):
        table.cell(*divmod(index, 3)).text = text

    if where in ("grid", "equal", "nested"):
        if where == "nested":
            table = table.cell(0, 0).add_table(rows=1, cols=1)
        grid = table._tbl.tblGrid
        col = '<w:gridCol w:w="1200"/>'
        grid.replace(grid[0], _node(_alternate(col if where == "equal" else col * 2, fallback=col)))
    elif where == "properties":
        table._tbl.tblPr.append(_node(_alternate("<w:bidiVisual/>", fallback="")))
    elif where == "exception":
        layout = _alternate('<w:tblLayout w:type="fixed"/>', fallback="")
        table.rows[1]._tr.insert(0, _node(f"<w:tblPrEx>{layout}</w:tblPrEx>"))

    doc, (result, keep) = _check_document(tmp_path, source, _GN, _KEEP)
    assert keep.status is CheckStatus.CONFIGURED
    assert not any(block.text_gaps for block in doc.blocks)
    if where == "plain":
        assert doc.coverage is Coverage.COMPLETE
        assert result.comparison_state is ComparisonState.SAME
    else:
        _assert_unlinked(result)
        assert result.evidence[1].block_id == "t1r1c1:table-cell:p0"
        assert doc.coverage is Coverage.LIMITED
        assert doc.limited_table_indices == {1}
        assert doc.warnings == ("alternate-content-excluded",)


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


_HSTART = '<w:hMerge w:val="restart"/>'
_HCONTINUE = '<w:hMerge w:val="continue"/>'
_IMPLICIT = "<w:hMerge/>"


@pytest.mark.parametrize(
    ("start", "following", "span", "limited"),
    [
        (_HSTART, _cell("ALARM", _HCONTINUE), 2, True),
        (_HSTART, _cell("", _IMPLICIT), 2, False),
        (_HSTART, _cell("", _IMPLICIT) + _cell("ALARM", _HCONTINUE), 3, True),
        (_SPAN + _HSTART, _cell("", _SPAN + _IMPLICIT), 4, False),
        (
            _HSTART,
            _cell("", _IMPLICIT).replace(
                "<w:t></w:t>", '<w:sym w:font="Wingdings" w:char="F0FC"/>'
            ),
            2,
            True,
        ),
        (
            _alternate(_HSTART, fallback=_HSTART),
            _cell("ALARM", _alternate(_IMPLICIT, fallback=_HCONTINUE)),
            2,
            True,
        ),
        (
            _HSTART,
            f'<w:customXml w:element="x">{_cell("ALARM", _SPAN + _IMPLICIT)}</w:customXml>',
            3,
            True,
        ),
        (
            _HSTART,
            _alternate(_cell("ALARM", _IMPLICIT), fallback=_cell("ALARM", _SPAN + _IMPLICIT)),
            3,
            True,
        ),
    ],
    ids=["text", "empty", "multiple", "grid-span", "symbol", "compatibility", "custom", "fallback"],
)
def test_legacy_horizontal_merge_keeps_one_master(tmp_path, start, following, span, limited):
    row = _cell("Master", start) + following + _cell("KEEP")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=span + 1)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert [b.text for b in doc.blocks] == ["Master", "KEEP"]
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 0, span)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, span)
    assert doc.coverage is (Coverage.LIMITED if limited else Coverage.COMPLETE)
    assert doc.limited_table_indices == ({0} if limited else set())


def test_legacy_groups_restart_at_the_correct_grid_column(tmp_path):
    group = _cell("KEEP", _HSTART) + _cell("", _IMPLICIT)
    row = f"<w:trPr>{_BEFORE}</w:trPr>" + group + group + _cell("ALARM")
    doc, (keep, alarm) = _check(tmp_path, [row], _KEEP, _ALARM, cols=7)
    assert doc.coverage is Coverage.COMPLETE
    assert [e.location.cell for e in keep.evidence] == [
        TableCellCoordinates(0, 0, 2, 2),
        TableCellCoordinates(0, 0, 4, 2),
    ]
    assert alarm.evidence[0].location.cell == TableCellCoordinates(0, 0, 6)


@pytest.mark.parametrize(
    ("alternatives", "master_span", "following"),
    [
        (_alternate(_cell("ALARM", _SPAN + _IMPLICIT), _cell("", _HCONTINUE) * 2), 3, 3),
        (
            _alternate(
                _cell("ALARM", _IMPLICIT + '<w:cellDel w:id="1" w:author="Test"/>'),
                _cell("", _HCONTINUE),
            ),
            2,
            2,
        ),
        (
            _alternate(
                _cell("", _IMPLICIT) * 2 + _cell("ALARM", _SPAN),
                _cell("", _SPAN + _HCONTINUE) + _cell("ALARM") * 2,
            ),
            3,
            5,
        ),
        (
            _alternate(
                _alternate(_cell("", _IMPLICIT) * 2, _cell("ALARM", _SPAN + _IMPLICIT)),
                _cell("", _SPAN + _HCONTINUE),
            )
            + _cell("", _IMPLICIT),
            4,
            4,
        ),
        # Same overall width, conflicting membership in the visible merge.
        (_alternate(_cell("", _IMPLICIT) * 2, _cell("ALARM", _SPAN)), 1, 3),
        (_alternate(_cell("", _IMPLICIT) * 2, fallback=_cell("ALARM", _SPAN)), 1, 3),
        (_alternate(_cell("ALARM", _SPAN), fallback=_cell("", _IMPLICIT) * 2), 3, 3),
    ],
    ids=["split", "revised", "trailing", "nested", "conflict", "fallback-end", "fallback-join"],
)
def test_alternative_cells_preserve_agreed_leading_merge_width(
    tmp_path, alternatives, master_span, following
):
    nested = f"<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr>{_cell('KEEP')}</w:tr></w:tbl>"
    master = _cell("Master", _HSTART).replace("</w:tc>", nested + "<w:p/></w:tc>")
    row = master + alternatives + _cell("Next")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=following + 1)
    assert doc.limited_table_indices == {0}
    assert "alternate-content-excluded" in doc.warnings
    assert "ambiguous-alternate-grid" not in doc.warnings
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 0, master_span)
    assert keep.evidence[0].location.ancestor_path == (TableCellCoordinates(0, 0, 0, master_span),)
    assert doc.blocks[-1].location.cell == TableCellCoordinates(0, 0, following)


@pytest.mark.parametrize(
    "props",
    [_HCONTINUE, _IMPLICIT, '<w:hMerge w:val="bad"/>', "<w:vMerge/>", '<w:vMerge w:val="bad"/>'],
    ids=["orphan", "implicit", "malformed", "vertical-orphan", "vertical-malformed"],
)
def test_orphan_or_invalid_merge_cannot_authorize_independent_evidence(tmp_path, props):
    row = _cell("ordinary") + _cell("ALARM", props) + _cell("KEEP")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=3)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)
    assert "ambiguous-merged-cell" in doc.warnings
    assert doc.limited_table_indices == {0}


@pytest.mark.parametrize(
    ("fallback", "master_span"),
    [(_HSTART, 1), (_IMPLICIT, 2), ("", 1)],
    ids=["restart", "continue", "empty"],
)
def test_possible_horizontal_continuation_is_not_an_independent_hit(
    tmp_path, fallback, master_span
):
    prop = _alternate(_IMPLICIT, _HSTART, fallback=fallback)
    row = _cell("Master", _HSTART) + _cell("ALARM", prop) + _cell("KEEP")
    doc, (alarm, keep) = _check(tmp_path, [row], _ALARM, _KEEP, cols=3)
    assert doc.limited_table_indices == {0}
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 0, master_span)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)


def test_legacy_merge_on_gn_header_withholds_association(tmp_path):
    header = _cell("ID") + _cell("功能描述", _HSTART) + _cell("", _IMPLICIT)
    data = _cell("1") + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, cols=3, heading=True)
    _assert_unlinked(result)
    assert result.evidence[1].block_id == "t0r1c1:table-cell:p0"
    assert doc.blocks[2].location.cell == TableCellCoordinates(0, 0, 1, 2)
    assert doc.coverage is Coverage.COMPLETE


@pytest.mark.parametrize(
    "props",
    [_IMPLICIT, _IMPLICIT + _HSTART, "<w:vMerge/>" + _VSTART],
    ids=["orphan", "conflicting-horizontal", "conflicting-vertical"],
)
def test_ambiguous_empty_continuation_blocks_gn_association(tmp_path, props):
    header = _cell("ID") + _cell("功能描述") + _cell("备注")
    data = _cell("", props) + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, cols=3, heading=True)
    _assert_unlinked(result)
    assert doc.limited_table_indices == {0}


def test_nested_tables_in_legacy_master_and_continuation(tmp_path):
    inner = _cell("KEEP", _HSTART) + _cell("", _IMPLICIT)
    nested = f"<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid><w:tr>{inner}</w:tr></w:tbl>"
    master = _cell("", _HSTART).replace("<w:p>", nested + "<w:p>")
    hidden = _cell("", _IMPLICIT).replace("<w:p>", nested.replace("KEEP", "ALARM") + "<w:p>")
    doc, (alarm, keep) = _check(tmp_path, [_cell("") + master + hidden], _ALARM, _KEEP, cols=3)
    assert doc.limited_table_indices == {0}
    assert "merged-cell-continuation-content-excluded" in doc.warnings
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    (hit,) = keep.evidence
    assert hit.location.ancestor_path == (TableCellCoordinates(0, 0, 1, 2),)
    assert hit.location.cell == TableCellCoordinates(0, 0, 0, 2)


@pytest.mark.parametrize("legacy", [True, False])
def test_combined_horizontal_vertical_rectangle(tmp_path, legacy):
    if legacy:
        master = _cell("ALARM", _HSTART + _VSTART) + _cell("", _IMPLICIT + _VSTART)
        below = _cell("", _HSTART + "<w:vMerge/>") + _cell("", _IMPLICIT + "<w:vMerge/>")
    else:
        master = _cell("ALARM", _SPAN + _VSTART)
        below = _cell("", _SPAN + "<w:vMerge/>")
    rows = [master + _cell("top"), below + _cell("KEEP")]
    doc, (alarm, keep) = _check(tmp_path, rows, _ALARM, _KEEP, cols=3)
    assert doc.coverage is Coverage.COMPLETE
    assert [b.text for b in doc.blocks] == ["ALARM", "top", "KEEP"]
    assert alarm.evidence[0].location.cell == TableCellCoordinates(0, 0, 0, 2)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 2)


def test_mismatched_vertical_span_blocks_gn_association(tmp_path):
    header = _cell("ID", _SPAN + _VSTART) + _cell("功能描述")
    data = _cell("", "<w:vMerge/>") + _cell("Note") + _cell("Delay2s")
    doc, (result,) = _check(tmp_path, [header, data], _GN, cols=3, heading=True)
    _assert_unlinked(result)
    assert doc.limited_table_indices == {0}


def test_legacy_merge_outside_description_leaves_valid_association(tmp_path):
    header = _cell("ID", _HSTART) + _cell("", _IMPLICIT) + _cell("功能描述")
    data = _cell("1", _SPAN) + _cell("Delay2s")
    doc, (result,) = _check(tmp_path, [header, data], _GN, cols=3, heading=True)
    assert doc.coverage is Coverage.COMPLETE
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.SAME
    (description,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
    assert description.block_id == "t0r1c2:table-cell:p0"


@pytest.mark.parametrize(
    "leading",
    [
        _cell("ID", _SPAN + '<w:gridSpan w:val="1"/>'),
        f'<w:trPr>{_BEFORE}<w:gridBefore w:val="1"/></w:trPr>',
        _cell("ID", _SPAN).replace("<w:p>", '<w:tcPr><w:gridSpan w:val="1"/></w:tcPr><w:p>'),
        f'<w:trPr>{_BEFORE}</w:trPr><w:trPr><w:gridBefore w:val="1"/></w:trPr>',
        f"<w:trPr>{_BEFORE}</w:trPr>" * 2,
    ],
    ids=["span", "before", "cell-properties", "row-properties", "repeated-row-properties"],
)
def test_duplicate_grid_properties_cannot_reassign_remarks(tmp_path, leading):
    # Non-conforming duplicate declarations. Keep first coordinates for inspection only.
    header = _cell("ID", _SPAN) + _cell("功能描述") + _cell("备注")
    data = leading + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, heading=True)
    _assert_unlinked(result)
    assert result.evidence[1].block_id == "t0r1c2:table-cell:p0"
    assert "invalid-table-grid" in doc.warnings
    assert doc.limited_table_indices == {0}


@pytest.mark.parametrize("marker", [_IMPLICIT, '<w:cellDel w:id="1" w:author="Test"/>'])
def test_duplicate_property_container_cannot_hide_continuation_or_revision(tmp_path, marker):
    # A suspect cell still reserves its first width but cannot contribute a hit.
    suspect = _cell("ALARM", _SPAN).replace("<w:p>", f"<w:tcPr>{marker}</w:tcPr><w:p>")
    doc, (alarm, keep) = _check(tmp_path, [suspect + _cell("KEEP")], _ALARM, _KEEP)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)
    assert "invalid-table-grid" in doc.warnings


@pytest.mark.parametrize("row", [False, True], ids=["span", "before"])
@pytest.mark.parametrize(
    ("value", "valid"),
    [("0_1", False), ("１", False), ("\u00a02", False), (" +002 ", True), ("2", True)],
    ids=["underscore", "fullwidth", "non-xml-space", "signed", "plain"],
)
def test_grid_width_uses_xml_decimal_syntax(tmp_path, row, value, valid):
    header = _cell("ID", _SPAN) + _cell("功能描述") + _cell("备注")
    leading = (
        f'<w:trPr><w:gridBefore w:val="{value}"/></w:trPr>'
        if row
        else _cell("ID", f'<w:gridSpan w:val="{value}"/>')
    )
    data = leading + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, heading=True)
    if valid:
        assert doc.coverage is Coverage.COMPLETE
        assert result.comparison_state is ComparisonState.SAME
    else:
        _assert_unlinked(result)
        assert "invalid-table-grid" in doc.warnings
        assert doc.limited_table_indices == {0}
        assert result.evidence[1].block_id == f"t0r1c{0 if row else 1}:table-cell:p0"


def test_excessive_grid_before_is_ignored_and_limits_the_table(tmp_path):
    header = _cell("ID", _SPAN) + _cell("功能描述") + _cell("备注")
    data = '<w:trPr><w:gridBefore w:val="9"/></w:trPr>' + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, heading=True)
    _assert_unlinked(result)
    assert doc.limited_table_indices == {0}
    assert "invalid-table-grid" in doc.warnings
    assert result.evidence[1].block_id == "t0r1c0:table-cell:p0"
    assert doc.blocks[-1].location.cell == TableCellCoordinates(0, 1, 1)


def test_duplicate_grids_cannot_establish_an_offset_bound(tmp_path):
    source = WordDocument()
    table = source.add_table(rows=0, cols=1)
    table._tbl.append(_node("<w:tblGrid>" + "<w:gridCol/>" * 3 + "</w:tblGrid>"))
    table._tbl.append(_node(f"<w:tr><w:trPr>{_BEFORE}</w:trPr>{_cell('KEEP')}</w:tr>"))
    doc, (keep,) = _check_document(tmp_path, source, _KEEP)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 0, 2)
    assert "invalid-table-grid" in doc.warnings
    assert doc.limited_table_indices == {0}


def test_grid_span_can_expand_a_declared_grid_before_a_later_offset(tmp_path):
    header = _cell("ID", '<w:gridSpan w:val="5"/>') + _cell("功能描述") + _cell("备注")
    data = '<w:trPr><w:gridBefore w:val="5"/></w:trPr>' + _cell("Delay2s") + _cell("Remarks")
    doc, (result,) = _check(tmp_path, [header, data], _GN, heading=True)
    assert doc.coverage is Coverage.COMPLETE
    assert result.comparison_state is ComparisonState.SAME
    assert doc.blocks[-2].location.cell == TableCellCoordinates(0, 1, 5)


def test_skipped_cell_may_expand_grid_before_a_later_offset(tmp_path):
    previous = _cell("ALARM", '<w:gridSpan w:val="6"/><w:cellDel w:id="1" w:author="Test"/>')
    offset = '<w:trPr><w:gridBefore w:val="5"/></w:trPr>'
    doc, (alarm, keep) = _check(tmp_path, [previous, offset + _cell("KEEP")], _ALARM, _KEEP)
    assert alarm.status is CheckStatus.MISSING
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 5)
    assert "invalid-table-grid" not in doc.warnings
    assert doc.limited_table_indices == {0}


def test_short_fallback_does_not_establish_a_bound_for_later_rows(tmp_path):
    previous = _cell("ID", _alternate('<w:gridSpan w:val="6"/>', fallback=_SPAN))
    offset = '<w:trPr><w:gridBefore w:val="5"/></w:trPr>'
    doc, (keep,) = _check(tmp_path, [previous, offset + _cell("KEEP")], _KEEP)
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 0, 2)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 5)
    assert "invalid-table-grid" not in doc.warnings
    assert "ambiguous-alternate-grid" in doc.warnings


@pytest.mark.parametrize("case", ["empty", "absent", "wrapped", "short", "no-rows"])
def test_excluded_row_may_expand_the_grid_even_with_zero_fallback_rows(tmp_path, case):
    source = WordDocument()
    table = source.add_table(rows=0, cols=3)
    wide = _cell("ALARM", '<w:gridSpan w:val="6"/>')
    choice = f"<w:tr>{wide}</w:tr>"
    short = f"<w:tr>{_cell('ALARM')}</w:tr>"
    if case == "absent":
        markup = _alternate(choice, choice + short)
    elif case == "no-rows":
        markup = _alternate("", fallback="")
    else:
        markup = _alternate(choice, fallback=short if case == "short" else "")
    if case == "wrapped":
        markup = f"<w:customXml>{markup}</w:customXml>"
    table._tbl.append(_node(markup))
    offset = '<w:trPr><w:gridBefore w:val="5"/></w:trPr>'
    table._tbl.append(_node(f"<w:tr>{offset}{_cell('KEEP')}</w:tr>"))
    doc, (alarm, keep) = _check_document(tmp_path, source, _ALARM, _KEEP)
    assert doc.coverage is Coverage.LIMITED and doc.limited_table_indices == {0}
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert keep.evidence[0].location.cell == TableCellCoordinates(
        0, 1 if case == "short" else 0, 0 if case == "no-rows" else 5
    )
    assert ("invalid-table-grid" in doc.warnings) is (case == "no-rows")
    assert ("ambiguous-alternate-grid" in doc.warnings) is (case in ("empty", "absent", "wrapped"))


@pytest.mark.parametrize("case", ["equal", "absent", "empty", "alternate-grid", "fallback"])
def test_grid_before_needs_a_known_smaller_bound(tmp_path, case):
    source = WordDocument()
    table = source.add_table(rows=0, cols=2)
    grid = table._tbl.tblGrid
    width = 2 if case == "equal" else 3
    leading = f'<w:gridBefore w:val="{width}"/>'
    if case == "absent":
        table._tbl.remove(grid)
    elif case == "empty":
        grid.clear()
    elif case == "alternate-grid":
        grid.append(_node(_alternate("<w:gridCol/>" * 2, fallback="<w:gridCol/>")))
    elif case == "fallback":
        leading = _alternate(_BEFORE, fallback=leading)
    row = f"<w:tr><w:trPr>{leading}</w:trPr>{_cell('KEEP')}</w:tr>"
    table._tbl.append(_node(row))
    doc, (result,) = _check_document(tmp_path, source, _KEEP)
    assert result.evidence[0].location.cell == TableCellCoordinates(0, 0, width)
    assert "invalid-table-grid" not in doc.warnings
    if case in ("alternate-grid", "fallback"):
        assert doc.limited_table_indices == {0}
    else:
        assert doc.coverage is Coverage.COMPLETE


@pytest.mark.parametrize("location", ["row", "cell", "same-row", "content", "equal-span"])
def test_layout_metadata_does_not_expand_a_known_grid(tmp_path, location):
    layout = _alternate("<w:cantSplit/>", fallback="<w:cantSplit/>")
    shading = _alternate('<w:shd w:fill="FF0000"/>', fallback="")
    same = _alternate(_SPAN, fallback=_SPAN)
    row_props = f"<w:trPr>{layout}</w:trPr>" if location == "row" else ""
    cell_props = {"cell": shading, "equal-span": same}.get(location, "")
    previous = row_props + _cell("ID", cell_props)
    if location == "content":
        previous += _cell("Notes") + _alternate(_cell("ALARM"), fallback=_cell("Other"))
    current = layout if location == "same-row" else ""
    offset = f'<w:trPr><w:gridBefore w:val="5"/>{current}</w:trPr>'
    doc, (keep, alarm) = _check(tmp_path, [previous, offset + _cell("KEEP")], _KEEP, _ALARM, cols=3)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 0)
    assert doc.limited_table_indices == {0}
    assert "alternate-content-excluded" in doc.warnings
    assert "invalid-table-grid" in doc.warnings
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence


def test_ignored_offset_does_not_expand_the_grid_for_the_next_row(tmp_path):
    offset = '<w:trPr><w:gridBefore w:val="5"/></w:trPr>'
    doc, (keep,) = _check(tmp_path, [offset + _cell("ID"), offset + _cell("KEEP")], _KEEP, cols=3)
    assert doc.blocks[0].location.cell == TableCellCoordinates(0, 0, 0)
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, 0)
    assert doc.warnings == ("invalid-table-grid",)


@pytest.mark.parametrize(
    "case,expected_column",
    [
        ("empty-choices", 0),
        ("old-grid", 0),
        ("equal-columns", 0),
        ("equal-grids", 0),
        ("nested", 0),
        ("different-columns", 6),
        ("different-grids", 6),
        ("absent-grid", 6),
        ("duplicate", 6),
    ],
)
def test_grid_before_uses_only_an_agreed_current_grid_width(tmp_path, case, expected_column):
    source = WordDocument()
    source.add_paragraph("GN36：ALARM")
    table = source.add_table(0, 3)._tbl
    column = '<w:gridCol w:w="2000"/>'
    grid = f"<w:tblGrid>{column * 3}</w:tblGrid>"
    wide = f"<w:tblGrid>{column * 8}</w:tblGrid>"
    if case in ("equal-grids", "different-grids", "absent-grid", "duplicate"):
        other = {"equal-grids": grid, "different-grids": wide, "absent-grid": "", "duplicate": grid}
        choice = _node(_alternate(grid, fallback=other[case]))
        if case == "duplicate":
            table.append(choice)
        else:
            table.replace(table.tblGrid, choice)
    elif case in ("old-grid", "empty-choices"):
        old = f'<w:tblGridChange w:id="4">{wide}</w:tblGridChange>'
        table.tblGrid.append(_node(_alternate(old if case == "old-grid" else "", fallback="")))
    else:
        fallback = _alternate(column, fallback=column) if case == "nested" else column
        count = 6 if case == "different-columns" else 1
        table.tblGrid.replace(
            table.tblGrid[0], _node(_alternate(column * count, fallback=fallback))
        )
    header = _cell("ID") + _cell("功能描述") + _cell("备注")
    table.append(_node(f"<w:tr>{header}</w:tr>"))
    offset = '<w:trPr><w:gridBefore w:val="6"/></w:trPr>'
    table.append(_node(f"<w:tr>{offset}{_cell('KEEP')}{_cell('Delay2s')}</w:tr>"))
    doc, (alarm, keep) = _check_document(tmp_path, source, _GN, _KEEP)
    _assert_unlinked(alarm)
    assert doc.coverage is Coverage.LIMITED and doc.limited_table_indices == {0}
    assert keep.evidence[0].location.cell == TableCellCoordinates(0, 1, expected_column)
    assert alarm.evidence[1].location.cell == TableCellCoordinates(0, 1, expected_column + 1)
    assert ("invalid-table-grid" in doc.warnings) is (expected_column == 0 or case == "duplicate")


def test_inherited_revision_limits_both_matching_tables_including_nested_use(tmp_path):
    from docx.enum.style import WD_STYLE_TYPE

    doc = WordDocument()
    parent = doc.styles.add_style("ChangedBase", WD_STYLE_TYPE.PARAGRAPH)
    parent.element.get_or_add_rPr().append(
        _node('<w:rPrChange w:id="1" w:author="A"><w:rPr><w:strike/></w:rPr></w:rPrChange>')
    )
    style = doc.styles.add_style("Shared", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = parent
    outer = doc.add_table(1, 1)
    nested = outer.cell(0, 0).add_table(1, 1)
    nested.cell(0, 0).add_paragraph("First", style)
    doc.add_table(1, 1).cell(0, 0).text = "KEEP"
    doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(2, 1)
    table.cell(0, 0).text = "功能描述"
    paragraph = table.cell(1, 0).paragraphs[0]
    paragraph.style = style
    paragraph.add_run("Delay2s")

    document, (result, keep) = _check_document(tmp_path, doc, _GN, _KEEP)
    assert document.limited_table_indices == {0, 2}
    assert document.warnings == ("tracked-revisions-unsupported",)
    assert document.coverage is Coverage.LIMITED and keep.status is CheckStatus.CONFIGURED
    _assert_unlinked(result)
    assert result.evidence[1].block_id == "t2r1c0:table-cell:p0"
    assert document.blocks[-1].runs[0].effective_strike is False
