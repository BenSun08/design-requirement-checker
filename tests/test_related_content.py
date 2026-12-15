"""Word content-part references and Office Math remain outside searchable text."""

import fixture_factory as fixtures
import pytest
from docx import Document as Word
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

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
)


def _content_part(part):
    # Use an internal custom XML relationship owned by the actual containing part.
    math = b'<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>HIDDEN</mi></math>'
    target = Part(PackURI("/word/math1.xml"), "text/xml", math, part.package)
    reference = OxmlElement("w:contentPart")
    reference.set(qn("r:id"), part.relate_to(target, RT.CUSTOM_XML))
    return reference


_MATH_RUN = "<m:r><m:t>HIDDEN</m:t></m:r>"
_ARGUMENT = f"<m:e>{_MATH_RUN}</m:e>"
_SUB = f"<m:sub>{_MATH_RUN}</m:sub>"
_SUP = f"<m:sup>{_MATH_RUN}</m:sup>"
# Direct math children allowed in a paragraph, including objects outside m:oMath.
_MATH = {
    **dict.fromkeys(
        ("acc", "bar", "borderBox", "box", "d", "eqArr", "groupChr", "phant"), _ARGUMENT
    ),
    "f": f"<m:num>{_MATH_RUN}</m:num><m:den>{_MATH_RUN}</m:den>",
    "func": f"<m:fName>{_MATH_RUN}</m:fName>{_ARGUMENT}",
    "limLow": f"{_ARGUMENT}<m:lim>{_MATH_RUN}</m:lim>",
    "limUpp": f"{_ARGUMENT}<m:lim>{_MATH_RUN}</m:lim>",
    "m": f"<m:mr>{_ARGUMENT}</m:mr>",
    "nary": _SUB + _SUP + _ARGUMENT,
    "oMath": _MATH_RUN,
    "oMathPara": f"<m:oMath>{_MATH_RUN}</m:oMath>",
    "r": "<m:t>HIDDEN</m:t>",
    "rad": f"<m:deg>{_MATH_RUN}</m:deg>{_ARGUMENT}",
    "sPre": _SUB + _SUP + _ARGUMENT,
    "sSub": _ARGUMENT + _SUB,
    "sSubSup": _ARGUMENT + _SUB + _SUP,
    "sSup": _ARGUMENT + _SUP,
}


def _omission(part, kind):
    if kind == "contentPart":
        return _content_part(part)
    return parse_xml(f"<m:{kind} {nsdecls('m')}>{_MATH[kind]}</m:{kind}>")


def _verify(tmp_path, doc):
    path = tmp_path / "related.docx"
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    alarm, hidden = verify_document(
        document,
        (
            CheckItem("a", "A", "Alert", "ALARM", expected_description="Delay2s"),
            CheckItem("h", "H", "HiddenName", "HIDDEN"),
        ),
    ).results
    assert path.read_bytes() == original
    assert hidden.status is CheckStatus.MISSING and not hidden.evidence
    return document, alarm


@pytest.mark.parametrize("kind", ["contentPart", *_MATH])
def test_direct_content_interruption_breaks_identity(tmp_path, kind):
    doc = Word()
    paragraph = doc.add_paragraph("AL")
    paragraph._p.append(_omission(doc.part, kind))
    paragraph.add_run("ARM")
    document, alarm = _verify(tmp_path, doc)
    assert alarm.status is CheckStatus.MISSING and not alarm.evidence
    assert document.coverage is Coverage.LIMITED
    warning = "content-part-excluded" if kind == "contentPart" else "math-content-excluded"
    assert document.warnings == (warning,)
    (block,) = document.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (2,))


def test_content_part_in_struck_run_keeps_real_hits_and_gaps(tmp_path):
    doc = Word()
    run = doc.add_paragraph().add_run("ALARM。AL")
    run.font.strike = True
    run._r.append(_content_part(doc.part))
    run.add_text("ARM。ALARM")
    document, alarm = _verify(tmp_path, doc)
    assert document.coverage is Coverage.LIMITED
    assert document.blocks[0].text_gaps == (8,)
    assert alarm.status is CheckStatus.STRUCK_OUT
    assert [(e.matched_span, e.strike_coverage) for e in alarm.evidence] == [
        ((0, 5), StrikeCoverage.FULL),
        ((12, 17), StrikeCoverage.FULL),
    ]


@pytest.mark.parametrize("kind", ["contentPart", "r", "f"])
@pytest.mark.parametrize("location", ["hidden-prefix", "description", "continuation", "footer"])
def test_related_content_only_blocks_affected_gn_association(tmp_path, kind, location):
    doc = Word(fixtures.build_skipped_part(tmp_path / "gn.docx", "continuation", "empty"))
    table = doc.tables[0]
    if location == "footer":
        footer = doc.sections[0].even_page_footer
        footer.paragraphs[0]._p.append(_omission(footer.part, kind))
    elif location == "continuation":
        table.rows[2]._tr.tc_lst[0].find(qn("w:p")).append(_omission(doc.part, kind))
    elif location == "hidden-prefix":
        paragraph = doc.add_paragraph("GN")
        paragraph._p.append(_omission(doc.part, kind))
        paragraph.add_run("：Other section")
        table._tbl.addprevious(paragraph._p)
    else:
        paragraph = table.cell(1, 1).paragraphs[0]
        paragraph.text = "Delay"
        link = parse_xml(
            f'<w:hyperlink {fixtures.NSDECL} w:anchor="target"><w:bdo w:val="rtl"/></w:hyperlink>'
        )
        link[0].append(_omission(doc.part, kind))
        paragraph._p.append(link)
        paragraph.add_run("2s")
    document, alarm = _verify(tmp_path, doc)
    assert document.coverage is Coverage.LIMITED
    if location == "footer":
        assert document.warnings == ("footer-content-not-checked",)
        assert not document.limited_table_indices
        assert alarm.status is CheckStatus.CONFIGURED
        assert alarm.comparison_state is ComparisonState.SAME
        return
    assert alarm.resolution is Resolution.UNRESOLVED and alarm.status is None
    assert alarm.comparison_state is ComparisonState.NOT_COMPARED
    assert alarm.review_reasons == ("uncertain-function-table",)
    assert document.limited_table_indices == (set() if location == "hidden-prefix" else {0})
    expected = [(MatchType.EXACT, "body:p0", (5, 10))]
    if location == "description":
        block = next(b for b in document.blocks if b.text == "Delay2s")
        assert block.text_gaps == (5,)
    else:
        expected.append((MatchType.EXPECTED_DESCRIPTION, "t0r1c1:table-cell:p0", (0, 7)))
    assert [(e.match_type, e.block_id, e.matched_span) for e in alarm.evidence] == expected


@pytest.mark.parametrize("kind", ["contentPart", "oMath", "oMathPara"])
@pytest.mark.parametrize("placement", ["body", "table", "row", "cell", "nested"])
def test_block_exclusion_does_not_shift_sibling_positions(tmp_path, placement, kind):
    doc = Word(fixtures.build_skipped_part(tmp_path / "gn.docx", "continuation", "empty"))
    table = doc.tables[0]
    if placement == "nested":
        nested = table.cell(1, 0).add_table(1, 1)
        following = nested.cell(0, 0).paragraphs[0]._p
    else:
        following = {
            "body": table._tbl,
            "table": table.rows[1]._tr,
            "row": table.cell(1, 1)._tc,
            "cell": table.cell(1, 1).paragraphs[0]._p,
        }[placement]
    following.addprevious(_omission(doc.part, kind))
    document, alarm = _verify(tmp_path, doc)
    assert document.coverage is Coverage.LIMITED
    warning = "content-part-excluded" if kind == "contentPart" else "math-content-excluded"
    assert document.warnings == (warning,)
    assert document.body_gaps == ({1} if placement == "body" else set())
    assert document.limited_table_indices == (set() if placement == "body" else {0})
    assert alarm.resolution is Resolution.UNRESOLVED and alarm.status is None
    assert alarm.comparison_state is ComparisonState.NOT_COMPARED
    assert alarm.review_reasons == ("uncertain-function-table",)
    assert [(e.match_type, e.block_id) for e in alarm.evidence] == [
        (MatchType.EXACT, "body:p0"),
        (MatchType.EXPECTED_DESCRIPTION, "t0r1c1:table-cell:p0"),
    ]


@pytest.mark.parametrize("kind", ["oMath", "oMathPara"])
@pytest.mark.parametrize("before", [True, False])
def test_block_math_outside_gn_scope_preserves_association(tmp_path, before, kind):
    doc = Word(fixtures.build_skipped_part(tmp_path / "gn.docx", "continuation", "empty"))
    omitted = _omission(doc.part, kind)
    if before:
        doc.paragraphs[0]._p.addprevious(omitted)
    else:
        doc.tables[0]._tbl.addnext(omitted)
    document, alarm = _verify(tmp_path, doc)
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == ("math-content-excluded",)
    assert document.body_gaps == {0 if before else len(document.blocks)}
    assert not document.limited_table_indices
    assert alarm.status is CheckStatus.CONFIGURED
    assert alarm.comparison_state is ComparisonState.SAME


def test_math_run_property_is_only_formatting(tmp_path):
    doc = Word()
    paragraph = doc.add_paragraph("AL")
    paragraph.add_run("ARM")._r.get_or_add_rPr().append(OxmlElement("w:oMath"))
    doc.sections[0].header.paragraphs[0].add_run()._r.get_or_add_rPr().append(
        OxmlElement("w:oMath")
    )
    document, alarm = _verify(tmp_path, doc)
    assert document.coverage is Coverage.COMPLETE and not document.warnings
    assert not document.blocks[0].text_gaps
    assert alarm.status is CheckStatus.CONFIGURED
    (hit,) = alarm.evidence
    assert hit.matched_span == (0, 5)


_XML_METADATA = ["<!--HIDDEN-->", "<?note HIDDEN?>", "<!--one--><?note two?>"]


@pytest.mark.parametrize("metadata", _XML_METADATA)
@pytest.mark.parametrize("split", [False, True])
def test_xml_metadata_preserves_all_character_data_in_struck_text(tmp_path, metadata, split):
    doc = Word()
    paragraph = doc.add_paragraph()
    run = paragraph.add_run()
    run.font.strike = True
    run._r.append(parse_xml(f"<w:t {fixtures.NSDECL}>AL{metadata}X</w:t>"))
    run.add_text("ARM。")
    if split:
        run._r.append(OxmlElement("w:sym"))
    run._r.append(parse_xml(f"<w:t {fixtures.NSDECL}>AL{metadata}ARM</w:t>"))
    link = parse_xml(
        f'<w:hyperlink {fixtures.NSDECL} w:anchor="target"><w:dir w:val="ltr"/></w:hyperlink>'
    )
    link[0].append(run._r)
    paragraph._p.append(link)
    document, alarm = _verify(tmp_path, doc)
    (block,) = document.blocks
    assert block.text == "ALXARM。ALARM"
    assert block.text_gaps == ((7,) if split else ())
    assert document.warnings == (("symbol-excluded",) if split else ())
    assert document.coverage is (Coverage.LIMITED if split else Coverage.COMPLETE)
    assert alarm.status is CheckStatus.STRUCK_OUT
    (hit,) = alarm.evidence
    assert hit.matched_span == (7, 12) and hit.strike_coverage is StrikeCoverage.FULL


@pytest.mark.parametrize("metadata", _XML_METADATA)
def test_xml_metadata_before_a_visible_heading_preserves_the_new_scope(tmp_path, metadata):
    doc = Word()
    doc.add_paragraph("GN36：ALARM")
    doc.add_paragraph().add_run()._r.append(
        parse_xml(f"<w:t {fixtures.NSDECL}>{metadata}GN37：Other</w:t>")
    )
    table = doc.add_table(2, 1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = "Delay2s"
    document, alarm = _verify(tmp_path, doc)
    assert document.blocks[1].text == "GN37：Other"
    assert document.coverage is Coverage.COMPLETE and not document.body_gaps
    assert alarm.comparison_state is ComparisonState.NOT_COMPARED
    assert [(e.match_type, e.block_id) for e in alarm.evidence] == [
        (MatchType.EXACT, "body:p0"),
        (MatchType.EXPECTED_DESCRIPTION, "t0r1c0:table-cell:p0"),
    ]


@pytest.mark.parametrize("part", ["header", "footer", "continuation"])
@pytest.mark.parametrize("tail", ["HIDDEN", " "])
def test_skipped_region_character_data_after_xml_metadata(tmp_path, part, tail):
    doc = Word(fixtures.build_skipped_part(tmp_path / "gn.docx", part, "empty"))
    if part == "continuation":
        paragraph = doc.tables[0].rows[2]._tr.tc_lst[0].find(qn("w:p"))
        warning = "merged-cell-continuation-content-excluded"
    else:
        paragraph = getattr(doc.sections[0], part).paragraphs[0]._p
        warning = f"{part}-content-not-checked"
    paragraph.append(
        parse_xml(f"<w:r {fixtures.NSDECL}><w:t><!--HIDDEN--><?note other?>{tail}</w:t></w:r>")
    )
    document, alarm = _verify(tmp_path, doc)
    assert document.warnings == ((warning,) if tail.strip() else ())
    if part == "continuation" and tail.strip():
        assert document.limited_table_indices == {0}
        assert alarm.resolution is Resolution.UNRESOLVED
    else:
        assert not document.limited_table_indices
        assert alarm.comparison_state is ComparisonState.SAME
