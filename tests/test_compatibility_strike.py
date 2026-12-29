"""Compatibility markup in formatting must not turn deleted text into live evidence."""

import fixture_factory as fixtures
import pytest
from docx import Document as Docx
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import qn

from design_requirement_checker.application import import_document, verify_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    Resolution,
    StrikeCoverage,
)

_ON = "<w:strike/>"
_OFF = '<w:strike w:val="0"/>'
_DOUBLE = "<w:dstrike/>"


def _alternate(choice, fallback=None, *, second=None):
    """Add alternate formatting, which has no public python-docx builder."""
    return (
        f"<mc:AlternateContent {fixtures.NSDECL} "
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
        f'<mc:Choice Requires="w14">{choice}</mc:Choice>'
        + (f'<mc:Choice Requires="w">{second}</mc:Choice>' if second is not None else "")
        + (f"<mc:Fallback>{fallback}</mc:Fallback>" if fallback is not None else "")
        + "</mc:AlternateContent>"
    )


def _verify(doc, path, *, expected=""):
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    item = CheckItem("a", "A", "AlarmName", "ALARM", expected_description=expected)
    (result,) = verify_document(document, (item,)).results
    assert path.read_bytes() == original
    return document, result


@pytest.mark.parametrize(
    ("markup", "single", "double", "status", "strike"),
    [
        (_alternate(_ON, _ON), True, None, CheckStatus.STRUCK_OUT, StrikeCoverage.FULL),
        (_alternate(_OFF, _OFF), False, None, CheckStatus.CONFIGURED, StrikeCoverage.NONE),
        (_alternate(_ON, _OFF), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate(_ON), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate(_ON, ""), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate(_ON, _ON, second=_OFF), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate(_ON, _alternate(_ON, _OFF)), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate(_DOUBLE, _DOUBLE), None, True, None, StrikeCoverage.UNKNOWN),
        (_alternate(_DOUBLE, '<w:dstrike w:val="off"/>'), None, None, None, StrikeCoverage.UNKNOWN),
        (_alternate('<w:strike w:val="invalid"/>', _ON), None, None, None, StrikeCoverage.UNKNOWN),
        (
            _alternate(_alternate(_ON, _ON), '<w:strike w:val="on"/>'),
            True,
            None,
            CheckStatus.STRUCK_OUT,
            StrikeCoverage.FULL,
        ),
        (
            _alternate('<w:dstrike w:val="false"/>', '<w:dstrike w:val="0"/>'),
            False,
            False,
            CheckStatus.CONFIGURED,
            StrikeCoverage.NONE,
        ),
    ],
    ids=[
        "on",
        "off",
        "conflict",
        "missing-fallback",
        "empty-fallback",
        "second-choice",
        "nested-conflict",
        "double",
        "double-conflict",
        "invalid",
        "nested-on",
        "double-off",
    ],
)
def test_strike_requires_consistent_alternatives(tmp_path, markup, single, double, status, strike):
    doc = Docx()
    run = doc.add_paragraph().add_run("ALARM")
    run._r.get_or_add_rPr().append(parse_xml(markup))
    document, result = _verify(doc, tmp_path / "strike.docx")
    (block,) = document.blocks
    (source,) = block.runs
    assert source.effective_strike is single
    assert source.double_strike is double
    assert not block.text_gaps
    assert "alternate-content-excluded" in document.warnings
    assert document.coverage is Coverage.LIMITED
    assert result.status is status
    (hit,) = result.evidence
    assert hit.matched_span == (0, 5)
    assert hit.strike_coverage is strike
    if status is None:
        assert source.strike_reason
        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("unknown-strike-formatting",)
        assert result.comparison_state is ComparisonState.NOT_COMPARED


@pytest.mark.parametrize("layer", ["direct", "character", "paragraph", "default", "doc-defaults"])
@pytest.mark.parametrize(
    ("choice", "fallback", "effective", "status"),
    [
        (_ON, '<w:strike w:val="1"/>', True, CheckStatus.STRUCK_OUT),
        (_OFF, '<w:strike w:val="off"/>', False, CheckStatus.CONFIGURED),
        (_ON, _OFF, None, None),
        (_DOUBLE, _DOUBLE, None, None),
    ],
    ids=["on", "off", "conflict", "double"],
)
def test_alternatives_follow_the_existing_style_chain(
    tmp_path, layer, choice, fallback, effective, status
):
    path = fixtures.build_review_strike_inheritance(tmp_path / "layers.docx", layer, "strike", "1")
    doc = Docx(path)
    paragraph = doc.paragraphs[0]
    run = paragraph.runs[0]
    run.text = "ALARM"
    styles = doc.styles
    properties = {
        "direct": run._r.rPr,
        "character": styles["CharacterBase"].element.rPr,
        "paragraph": styles["ParagraphBase"].element.rPr,
        "default": styles.default(WD_STYLE_TYPE.PARAGRAPH).element.rPr,
        "doc-defaults": styles.element.find(
            f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}"
        ),
    }[layer]
    properties.replace(properties.find(qn("w:strike")), parse_xml(_alternate(choice, fallback)))
    if layer != "doc-defaults" and effective is False:
        # An explicit off must win against inherited on.
        styles.element.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}").append(
            parse_xml(f"<w:strike {fixtures.NSDECL}/>")
        )
    document, result = _verify(doc, path)
    assert document.blocks[0].runs[0].effective_strike is effective
    assert result.status is status
    assert document.coverage is Coverage.LIMITED
    assert "alternate-content-excluded" in document.warnings
    assert not document.blocks[0].text_gaps


@pytest.mark.parametrize("link", ["rStyle", "pStyle", "basedOn"])
@pytest.mark.parametrize("conflict", [False, True])
def test_style_references_can_also_be_alternatives(tmp_path, link, conflict):
    doc = Docx()
    paragraph = doc.add_paragraph("ALARM")
    kind = WD_STYLE_TYPE.CHARACTER if link == "rStyle" else WD_STYLE_TYPE.PARAGRAPH
    doc.styles.add_style("Gone", kind).font.strike = True
    doc.styles.add_style("Live", kind).font.strike = False
    if link == "rStyle":
        owner = paragraph.runs[0]._r.get_or_add_rPr()
    elif link == "pStyle":
        owner = paragraph._p.get_or_add_pPr()
    else:
        paragraph.style = doc.styles.add_style("Derived", kind)
        owner = paragraph.style.element
    gone = f'<w:{link} w:val="Gone"/>'
    owner.append(parse_xml(_alternate(gone, f'<w:{link} w:val="Live"/>' if conflict else gone)))
    document, result = _verify(doc, tmp_path / "reference.docx")
    assert result.status is (None if conflict else CheckStatus.STRUCK_OUT)
    assert document.blocks[0].runs[0].effective_strike is (None if conflict else True)
    assert document.coverage is Coverage.LIMITED
    assert not document.blocks[0].text_gaps


@pytest.mark.parametrize("outer", [True, False])
def test_formatting_survives_split_runs_and_only_content_creates_gaps(tmp_path, outer):
    doc = Docx()
    run = doc.add_paragraph().add_run("ALARM")
    if outer:
        props = "<w:rPr><w:strike/></w:rPr>"
        run._r.insert(0, parse_xml(_alternate(props, props)))
    else:
        run._r.get_or_add_rPr().append(parse_xml(_alternate(_ON, _ON)))
    run._r.append(parse_xml(f'<w:sym {fixtures.NSDECL} w:font="Wingdings" w:char="F0FC"/>'))
    run.add_text("ALARM")
    document, result = _verify(doc, tmp_path / "split.docx")
    (block,) = document.blocks
    assert block.text_gaps == (5,)
    assert [(r.start_offset, r.end_offset, r.effective_strike) for r in block.runs] == [
        (0, 5, True),
        (5, 10, True),
    ]
    assert [e.matched_span for e in result.evidence] == [(0, 5), (5, 10)]
    assert result.status is CheckStatus.STRUCK_OUT


def test_unrelated_alternatives_and_previous_formatting_are_not_current_strike(tmp_path):
    doc = Docx()
    paragraph = doc.add_paragraph("AL")
    run = paragraph.add_run("ARM")
    props = run._r.get_or_add_rPr()
    props.append(parse_xml(_alternate("<w:b/>", "<w:i/>")))
    previous = '<w:rPrChange w:id="1" w:author="Test"><w:rPr><w:strike/></w:rPr></w:rPrChange>'
    props.append(parse_xml(_alternate(previous, previous)))
    document, result = _verify(doc, tmp_path / "metadata.docx")
    (block,) = document.blocks
    assert not block.text_gaps
    assert [r.effective_strike for r in block.runs] == [False, False]
    assert result.status is CheckStatus.CONFIGURED
    assert document.coverage is Coverage.LIMITED


def test_used_style_alternatives_limit_only_affected_table(tmp_path):
    doc = Docx()
    style = doc.styles.add_style("Ambiguous", WD_STYLE_TYPE.CHARACTER)
    style.element.get_or_add_rPr().append(parse_xml(_alternate(_ON, _OFF)))
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "KEEP"
    doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).paragraphs[0].add_run("Delay2s", style=style)
    document, result = _verify(doc, tmp_path / "table.docx")
    assert document.coverage is Coverage.LIMITED
    assert document.limited_table_indices == {1}
    assert document.blocks[-1].runs[0].effective_strike is None
    assert result.resolution is Resolution.UNRESOLVED
    assert "uncertain-function-table" in result.review_reasons
    assert result.comparison_state is ComparisonState.NOT_COMPARED


@pytest.mark.parametrize(
    "layer,change",
    [
        (layer, change)
        for layer in ("character", "paragraph", "parent", "default", "doc", "unused")
        for change in ("strike", "prior-only", "paragraph", "numbering", "inserted", "alternate")
        if layer != "character" or change in ("strike", "prior-only")
    ],
)
def test_consulted_style_metadata_limits_only_tables_using_it(tmp_path, layer, change):
    doc = Docx()
    doc.add_table(1, 1).cell(0, 0).text = "KEEP"
    doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(2, 1)
    table.cell(0, 0).text = "功能描述"
    paragraph = table.cell(1, 0).paragraphs[0]
    run = paragraph.add_run("Delay2s")
    styles = doc.styles
    run_change = change in ("strike", "prior-only")
    if layer == "doc":
        defaults = styles.element.find(qn("w:docDefaults"))
        owner = defaults.find(qn("w:rPrDefault" if run_change else "w:pPrDefault"))
    else:
        if layer == "default":
            style = styles.default(WD_STYLE_TYPE.PARAGRAPH)
        elif layer == "character":
            style = styles.add_style("Checked", WD_STYLE_TYPE.CHARACTER)
            run.style = style
        else:
            style = styles.add_style("Checked", WD_STYLE_TYPE.PARAGRAPH)
            if layer == "parent":
                derived = styles.add_style("Derived", WD_STYLE_TYPE.PARAGRAPH)
                derived.base_style = style
                paragraph.style = derived
            elif layer != "unused":
                paragraph.style = style
        owner = style.element
    tag = qn("w:rPr" if run_change else "w:pPr")
    properties = owner.find(tag)
    if properties is None:
        properties = parse_xml(f"<w:{'rPr' if run_change else 'pPr'} {fixtures.NSDECL}/>")
        owner.append(properties)
    if change == "strike":
        properties.append(parse_xml(f'<w:strike {fixtures.NSDECL} w:val="0"/>'))
    if run_change:
        history = (
            f'<w:rPrChange {fixtures.NSDECL} w:id="1" w:author="A">'
            "<w:rPr><w:strike/></w:rPr></w:rPrChange>"
        )
    elif change == "paragraph":
        history = f'<w:pPrChange {fixtures.NSDECL} w:id="2" w:author="A"><w:pPr/></w:pPrChange>'
    elif change == "alternate":
        history = _alternate("<w:keepNext/>", '<w:keepNext w:val="off"/>')
    else:
        revision = (
            '<w:ins w:id="3" w:author="A"/>'
            if change == "inserted"
            else '<w:numberingChange w:id="3" w:author="A" w:original="%1:1:0:."/>'
        )
        history = f'<w:numPr {fixtures.NSDECL}><w:numId w:val="1"/>{revision}</w:numPr>'
    properties.insert(
        len(properties) if run_change or change == "paragraph" else 0, parse_xml(history)
    )
    document, result = _verify(doc, tmp_path / "style-revision.docx", expected="Delay2s")
    assert document.blocks[-1].runs[0].effective_strike is False
    assert not document.body_gaps and not any(b.text_gaps for b in document.blocks)
    if layer == "unused":
        assert document.coverage is Coverage.COMPLETE
        assert not document.limited_table_indices
        assert result.comparison_state is ComparisonState.SAME
    else:
        expected = (
            "alternate-content-excluded"
            if change == "alternate"
            else "tracked-revisions-unsupported"
        )
        assert document.warnings == (expected,)
        assert document.limited_table_indices == ({0, 1} if layer in ("default", "doc") else {1})
        assert result.resolution is Resolution.UNRESOLVED and result.status is None
        assert result.review_reasons == ("uncertain-function-table",)
        assert result.comparison_state is ComparisonState.NOT_COMPARED


@pytest.mark.parametrize("layer", ["default", "character", "paragraph", "doc-defaults"])
@pytest.mark.parametrize("conflict", [False, True])
def test_whole_style_alternatives_cannot_hide_inherited_strike(tmp_path, layer, conflict):
    doc = Docx()
    paragraph = doc.add_paragraph("ALARM")
    styles = doc.styles
    if layer == "doc-defaults":
        owner = styles.element.find(qn("w:docDefaults"))
        template = "<w:docDefaults><w:rPrDefault><w:rPr>{}</w:rPr></w:rPrDefault></w:docDefaults>"
    else:
        if layer == "default":
            style = styles.default(WD_STYLE_TYPE.PARAGRAPH)
        elif layer == "paragraph":
            style = styles.add_style("Gone", WD_STYLE_TYPE.PARAGRAPH)
            paragraph.style = style
        else:
            style = styles.add_style("Gone", WD_STYLE_TYPE.CHARACTER)
            paragraph.runs[0].style = style
        owner = style.element
        kind = "character" if layer == "character" else "paragraph"
        default = ' w:default="1"' if layer == "default" else ""
        template = (
            f'<w:style w:type="{kind}" w:styleId="{style.style_id}"{default}>'
            '<w:name w:val="Gone"/><w:rPr>{}</w:rPr></w:style>'
        )
    alternate = _alternate(template.format(_ON), template.format(_OFF if conflict else _ON))
    styles.element.replace(owner, parse_xml(alternate))
    document, result = _verify(doc, tmp_path / "whole.docx")
    assert document.coverage is Coverage.LIMITED
    assert result.status is (None if conflict else CheckStatus.STRUCK_OUT)
    assert document.blocks[0].runs[0].effective_strike is (None if conflict else True)


def test_unreferenced_style_alternative_does_not_limit_other_tables(tmp_path):
    doc = Docx()
    template = (
        '<w:style w:type="character" w:styleId="Gone">'
        '<w:name w:val="Gone"/><w:rPr>{}</w:rPr></w:style>'
    )
    doc.styles.element.append(parse_xml(_alternate(template.format(_ON), template.format(_OFF))))
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "ALARM"
    document, result = _verify(doc, tmp_path / "unused.docx")
    assert not document.limited_table_indices
    assert result.status is CheckStatus.CONFIGURED


def test_referenced_style_metadata_does_not_cancel_inherited_strike_or_add_a_gap(tmp_path):
    doc = Docx()
    style = doc.styles.add_style("EmphasisOnly", WD_STYLE_TYPE.CHARACTER)
    style.element.get_or_add_rPr().append(parse_xml(_alternate("<w:b/>", "<w:i/>")))
    paragraph = doc.add_paragraph("AL")
    paragraph.add_run("ARM", style=style)
    paragraph.style = doc.styles.add_style("Deleted", WD_STYLE_TYPE.PARAGRAPH)
    paragraph.style.font.strike = True
    document, result = _verify(doc, tmp_path / "emphasis.docx")
    assert result.status is CheckStatus.STRUCK_OUT
    assert not document.blocks[0].text_gaps
    assert document.coverage is Coverage.LIMITED


def test_alternate_paragraph_properties_have_no_visible_boundary(tmp_path):
    doc = Docx()
    doc.styles.add_style("Deleted", WD_STYLE_TYPE.PARAGRAPH).font.strike = True
    properties = '<w:pPr><w:pStyle w:val="Deleted"/></w:pPr>'
    doc.add_paragraph("ALARM")._p.insert(0, parse_xml(_alternate(properties, properties)))
    document, result = _verify(doc, tmp_path / "paragraph-properties.docx")
    assert not document.blocks[0].text_gaps
    assert result.status is CheckStatus.STRUCK_OUT
    assert document.coverage is Coverage.LIMITED


def test_direct_off_still_overrides_conflicting_inherited_single_strike(tmp_path):
    doc = Docx()
    style = doc.styles.add_style("Ambiguous", WD_STYLE_TYPE.CHARACTER)
    style.element.get_or_add_rPr().append(parse_xml(_alternate(_ON, _OFF)))
    doc.add_paragraph().add_run("ALARM", style=style).font.strike = False
    document, result = _verify(doc, tmp_path / "override.docx")
    assert document.blocks[0].runs[0].strike_origin == "direct"
    assert result.status is CheckStatus.CONFIGURED
    assert document.coverage is Coverage.LIMITED


@pytest.mark.parametrize("marker", ["1", "true", "on"])
@pytest.mark.parametrize(
    ("markup", "effective", "status", "coverage"),
    [
        (None, True, CheckStatus.STRUCK_OUT, Coverage.COMPLETE),
        (_alternate(_ON, _ON), True, CheckStatus.STRUCK_OUT, Coverage.LIMITED),
        (_alternate(_ON, _OFF), None, None, Coverage.LIMITED),
        (_alternate(_DOUBLE, _DOUBLE), None, None, Coverage.LIMITED),
    ],
    ids=["plain", "equal", "conflict", "double"],
)
def test_enabled_default_markers_are_equivalent(
    tmp_path, marker, markup, effective, status, coverage
):
    doc = Docx()
    doc.add_paragraph("ALARM")
    style = doc.styles.default(WD_STYLE_TYPE.PARAGRAPH)
    style.element.set(qn("w:default"), marker)
    if markup is None:
        style.font.strike = True
    else:
        style.element.get_or_add_rPr().append(parse_xml(markup))
    document, result = _verify(doc, tmp_path / "enabled.docx")
    assert document.blocks[0].runs[0].effective_strike is effective
    assert result.status is status
    assert document.coverage is coverage


@pytest.mark.parametrize("marker", ["0", "false", "off", None])
def test_disabled_or_unmarked_style_is_not_an_implicit_default(tmp_path, marker):
    doc = Docx()
    doc.add_paragraph("ALARM")
    style = doc.styles.default(WD_STYLE_TYPE.PARAGRAPH).element
    if marker is None:
        del style.attrib[qn("w:default")]
    else:
        style.set(qn("w:default"), marker)
    style.get_or_add_rPr().append(parse_xml(_alternate(_ON, _OFF)))
    document, result = _verify(doc, tmp_path / "disabled.docx")
    assert document.coverage is Coverage.COMPLETE
    assert result.status is CheckStatus.CONFIGURED


@pytest.mark.parametrize("case", ["no-type", "no-id", "last", "wrapped", "nested"])
@pytest.mark.parametrize("conflict", [False, True])
def test_paragraph_default_uses_its_own_declaration(tmp_path, case, conflict):
    doc = Docx()
    doc.add_paragraph("ALARM")
    styles = doc.styles
    default = styles.default(WD_STYLE_TYPE.PARAGRAPH).element
    fallback = _OFF if conflict else _ON
    if case in ("wrapped", "nested"):
        template = '<w:style w:default="true"><w:rPr>{}</w:rPr></w:style>'
        gone = template.format(_ON)
        choice = _alternate(gone, gone) if case == "nested" else gone
        styles.element.replace(default, parse_xml(_alternate(choice, template.format(fallback))))
    else:
        if case == "last":
            default = styles.add_style("House", WD_STYLE_TYPE.PARAGRAPH).element
            default.set(qn("w:default"), "1")
        else:
            del default.attrib[qn("w:type" if case == "no-type" else "w:styleId")]
        default.get_or_add_rPr().append(parse_xml(_alternate(_ON, fallback)))
    document, result = _verify(doc, tmp_path / "default.docx")
    assert document.coverage is Coverage.LIMITED
    assert result.status is (None if conflict else CheckStatus.STRUCK_OUT)
    assert document.blocks[0].runs[0].effective_strike is (None if conflict else True)


def test_anonymous_default_follows_based_on_without_inventing_a_style_id(tmp_path):
    doc = Docx()
    doc.add_paragraph("ALARM")
    default = doc.styles.default(WD_STYLE_TYPE.PARAGRAPH)
    parent = doc.styles.add_style("Parent", WD_STYLE_TYPE.PARAGRAPH)
    parent.font.strike = True
    default.base_style = parent
    del default.element.attrib[qn("w:styleId")]
    document, result = _verify(doc, tmp_path / "anonymous.docx")
    assert document.coverage is Coverage.COMPLETE
    assert result.status is CheckStatus.STRUCK_OUT
    assert document.blocks[0].runs[0].strike_origin == "paragraph-style"


def test_last_enabled_paragraph_default_supersedes_earlier_alternatives(tmp_path):
    doc = Docx()
    doc.add_paragraph("ALARM")
    earlier = doc.styles.default(WD_STYLE_TYPE.PARAGRAPH).element
    earlier.get_or_add_rPr().append(parse_xml(_alternate(_ON, _OFF)))
    last = doc.styles.add_style("Last", WD_STYLE_TYPE.PARAGRAPH)
    last.element.set(qn("w:default"), "on")
    last.font.strike = False
    doc.styles.add_style("Other", WD_STYLE_TYPE.CHARACTER).element.set(qn("w:default"), "1")
    document, result = _verify(doc, tmp_path / "superseded.docx")
    assert document.coverage is Coverage.COMPLETE
    assert result.status is CheckStatus.CONFIGURED
    assert document.blocks[0].runs[0].strike_origin == "paragraph-style"


@pytest.mark.parametrize("case", ["duplicate-default-id", "duplicate-reference", "bad-marker"])
@pytest.mark.parametrize("setting", [_ON, _DOUBLE], ids=["single", "double"])
def test_ambiguous_style_declarations_require_review_only_when_effective(tmp_path, case, setting):
    doc = Docx()
    paragraph = doc.add_paragraph("ALARM")
    styles = doc.styles
    other = styles.add_style("Other", WD_STYLE_TYPE.PARAGRAPH)
    if case == "duplicate-default-id":
        other.element.set(qn("w:styleId"), styles.default(WD_STYLE_TYPE.PARAGRAPH).style_id)
    elif case == "duplicate-reference":
        original = styles.add_style("Original", WD_STYLE_TYPE.PARAGRAPH)
        paragraph.style = original
        other.element.set(qn("w:styleId"), original.style_id)
    else:
        other.element.set(qn("w:default"), "invalid")
    other.element.get_or_add_rPr().append(parse_xml(_alternate(setting, setting)))
    document, result = _verify(doc, tmp_path / "ambiguous.docx")
    assert result.resolution is Resolution.UNRESOLVED
    assert result.review_reasons == ("unknown-strike-formatting",)
    assert document.blocks[0].runs[0].effective_strike is None
    assert document.coverage is Coverage.LIMITED

    paragraph.runs[0].font.strike = False
    overridden, result = _verify(doc, tmp_path / "overridden.docx")
    assert result.status is (CheckStatus.CONFIGURED if setting == _ON else None)
    assert overridden.coverage is Coverage.LIMITED


@pytest.mark.parametrize("strike", [None, False, True])
def test_invalid_marker_limits_coverage_without_changing_agreed_declarations(tmp_path, strike):
    doc = Docx()
    doc.add_paragraph("ALARM")
    default = doc.styles.default(WD_STYLE_TYPE.PARAGRAPH)
    other = doc.styles.add_style("Other", WD_STYLE_TYPE.PARAGRAPH)
    other.element.set(qn("w:default"), "invalid")
    default.font.strike = strike
    other.font.strike = strike
    document, result = _verify(doc, tmp_path / "agreed.docx")
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == ("ambiguous-style-definition",)
    assert result.status is (CheckStatus.STRUCK_OUT if strike else CheckStatus.CONFIGURED)
    assert document.blocks[0].runs[0].effective_strike is (strike is True)


def test_whole_document_defaults_with_unrelated_formatting_limit_affected_table(tmp_path):
    doc = Docx()
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "ALARM"
    styles = doc.styles.element
    defaults = styles.find(qn("w:docDefaults"))
    template = "<w:docDefaults><w:rPrDefault><w:rPr>{}</w:rPr></w:rPrDefault></w:docDefaults>"
    markup = _alternate(template.format("<w:b/>"), template.format("<w:i/>"))
    styles.replace(defaults, parse_xml(markup))
    document, result = _verify(doc, tmp_path / "formatting-only.docx")
    assert document.coverage is Coverage.LIMITED
    assert document.limited_table_indices == {0}
    assert not document.blocks[0].text_gaps
    assert result.status is CheckStatus.CONFIGURED


def test_duplicate_style_ids_within_a_choice_do_not_hide_conflicting_strike(tmp_path):
    doc = Docx()
    doc.add_paragraph("ALARM")
    styles = doc.styles
    old = styles.default(WD_STYLE_TYPE.PARAGRAPH).element
    plain = '<w:style w:default="on" w:styleId="House"/>'
    deleted = '<w:style w:styleId="House"><w:rPr><w:strike/></w:rPr></w:style>'
    styles.element.replace(old, parse_xml(_alternate(plain + deleted, plain)))
    document, result = _verify(doc, tmp_path / "duplicate-in-choice.docx")
    assert result.resolution is Resolution.UNRESOLVED
    assert "ambiguous-style-definition" in document.warnings
    assert document.blocks[0].runs[0].effective_strike is None


@pytest.mark.parametrize("fallback", [None, "", '<w:style w:default="off"/>'])
def test_missing_default_in_one_branch_keeps_the_earlier_candidate(tmp_path, fallback):
    doc = Docx()
    doc.add_paragraph("ALARM")
    doc.styles.default(WD_STYLE_TYPE.PARAGRAPH).font.strike = True
    plain = '<w:style w:default="true"><w:rPr><w:strike w:val="0"/></w:rPr></w:style>'
    doc.styles.element.append(parse_xml(_alternate(plain, fallback)))
    document, result = _verify(doc, tmp_path / "last-in-choice.docx")
    assert document.coverage is Coverage.LIMITED
    assert document.blocks[0].runs[0].effective_strike is None
    assert result.resolution is Resolution.UNRESOLVED


@pytest.mark.parametrize(
    "note", ["", "<!-- note -->", "<?note value?>"], ids=["plain", "xml", "pi"]
)
def test_xml_metadata_in_run_properties_keeps_adjacent_evidence(tmp_path, note):
    doc = Docx()
    paragraph = doc.add_paragraph("AL")
    run = paragraph.add_run("ARM")
    choice = f"{note}<w:rPr><w:b/></w:rPr>"
    run._r.insert(0, parse_xml(_alternate(choice, "<w:rPr><w:i/></w:rPr>")))
    document, result = _verify(doc, tmp_path / "run-metadata.docx")
    assert not document.blocks[0].text_gaps
    assert document.coverage is Coverage.LIMITED
    assert result.status is CheckStatus.CONFIGURED
    (match,) = result.evidence
    assert match.matched_span == (0, 5)


@pytest.mark.parametrize(
    "note", ["", "<!-- note -->", "<?note value?>"], ids=["plain", "xml", "pi"]
)
def test_xml_metadata_in_paragraph_properties_preserves_gn_association(tmp_path, note):
    doc = Docx()
    doc.add_paragraph("GN36：ALARM")
    paragraph = doc.add_paragraph("Notes")
    fallback = _alternate("<w:pPr/>", f"<w:pPr><w:keepNext/></w:pPr>{note}")
    paragraph._p.insert(0, parse_xml(_alternate("<w:pPr/>", fallback)))
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = "Delay2s"
    document, result = _verify(doc, tmp_path / "paragraph-metadata.docx", expected="Delay2s")
    assert not document.blocks[1].text_gaps
    assert document.coverage is Coverage.LIMITED
    assert not document.limited_table_indices
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.SAME


def test_xml_metadata_does_not_hide_real_alternate_content(tmp_path):
    doc = Docx()
    run = doc.add_paragraph("AL").runs[0]
    choice = "<!-- note --><w:rPr/><w:t>X</w:t>"
    run._r.append(parse_xml(_alternate(choice, "<?note value?><w:rPr/>")))
    run.add_text("ARM")
    document, result = _verify(doc, tmp_path / "mixed-content.docx")
    assert document.blocks[0].text_gaps == (2,)
    assert document.coverage is Coverage.LIMITED
    assert result.status is CheckStatus.MISSING
    assert not result.evidence


@pytest.mark.parametrize("conflict", [False, True])
def test_style_warnings_follow_each_consulting_table_after_body_lookup(tmp_path, conflict):
    doc = Docx()
    style = doc.styles.add_style("Conditional", WD_STYLE_TYPE.CHARACTER)
    style.element.get_or_add_rPr().append(parse_xml(_alternate(_ON, _OFF if conflict else _ON)))
    doc.add_paragraph().add_run("ALARM", style=style)
    for text in ("first", "direct", "last"):
        run = doc.add_table(1, 1).cell(0, 0).paragraphs[0].add_run(text, style=style)
        if text == "direct":
            run.font.strike = False
            run.font.double_strike = False
    document, _ = _verify(doc, tmp_path / "shared-alternatives.docx")
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == ("alternate-content-excluded",)
    assert document.limited_table_indices == {0, 2}
    assert [block.text for block in document.blocks] == ["ALARM", "first", "direct", "last"]
    for index, block in enumerate(document.blocks):
        (source,) = block.runs
        if index == 2:
            assert source.effective_strike is False and source.strike_origin == "direct"
        elif conflict:
            assert source.effective_strike is None
            assert source.strike_reason == "ambiguous-strike-formatting"
        else:
            assert source.effective_strike is True and source.strike_origin == "character-style"
