"""Compatibility markup in formatting must not turn deleted text into live evidence."""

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
from tests import fixture_factory as fixtures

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


def _verify(doc, path):
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    (result,) = verify_document(document, (CheckItem("a", "A", "AlarmName", "ALARM"),)).results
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
