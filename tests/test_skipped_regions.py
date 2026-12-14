"""Coverage in regions deliberately omitted from searchable body text."""

from copy import deepcopy

import fixture_factory as fixtures
import pytest
from docx import Document as Word
from docx.opc.constants import RELATIONSHIP_TYPE as RT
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


def _wrap_element(reference, *, nested=False):
    """Retain the real internal relationship, beyond python-docx's direct lookup."""
    alternative = parse_xml(
        "<mc:AlternateContent "
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
        '<mc:Choice Requires="w14"/><mc:Fallback/></mc:AlternateContent>'
    )
    reference.getparent().replace(reference, alternative)
    alternative[0].append(deepcopy(reference))
    if nested:
        alternative[1].append(deepcopy(alternative))
    else:
        alternative[1].append(reference)
    return alternative


def _wrap_reference(section, side, *, nested=False):
    return _wrap_element(section.find(qn(f"w:{side}Reference")), nested=nested)


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("placement", ["final", "paragraph", "properties"])
def test_current_section_across_compatibility_paths(tmp_path, part, placement):
    path = fixtures.build_skipped_part(tmp_path / "section.docx", part, "hyphen")
    doc = Word(path)
    if placement != "final":
        doc.add_section()
    section = doc.sections[0]._sectPr
    wrapped = _wrap_element(section.getparent() if placement == "properties" else section)
    # Only one branch has an internal reference. Both are still property-only.
    side = part.split("_")[-1]
    ref = wrapped[0].find(f".//{qn(f'w:{side}Reference')}")
    ref.getparent().remove(ref)
    _wrap_element(wrapped)
    doc.save(path)
    document, alarm = _review(path)
    assert document.coverage is Coverage.LIMITED
    assert set(document.warnings) == {"alternate-content-excluded", f"{side}-content-not-checked"}
    assert not document.limited_table_indices and not document.body_gaps
    assert all(not block.text_gaps for block in document.blocks)
    assert alarm.status is CheckStatus.CONFIGURED
    assert alarm.comparison_state is ComparisonState.SAME


def test_mixed_section_and_body_content_is_still_an_omission(tmp_path):
    path = fixtures.build_skipped_part(tmp_path / "mixed.docx", "header", "empty")
    doc = Word(path)
    wrapped = _wrap_element(doc.sections[0]._sectPr)
    wrapped[0].insert(0, doc.add_paragraph("HIDDEN")._p)
    doc.save(path)
    document, alarm = _review(path)
    assert document.warnings == ("alternate-content-excluded",)
    assert document.body_gaps == {len(document.blocks)}
    assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("external", [True, False])
def test_unavailable_part_is_reported_without_following_the_reference(tmp_path, external):
    path = fixtures.build_skipped_part(tmp_path / "unavailable.docx", "header", "empty")
    doc = Word(path)
    ref = doc.sections[0]._sectPr.find(qn("w:headerReference"))
    rid = (
        doc.part.relate_to("https://example.invalid/no-fetch", RT.HEADER, is_external=True)
        if external
        else "missing"
    )
    ref.set(qn("r:id"), rid)
    _wrap_element(ref)
    doc.save(path)
    document, alarm = _review(path)
    assert document.warnings == ("alternate-content-excluded", "header-content-not-checked")
    assert not document.body_gaps
    assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("content", ["chunk", "hyphen", "layout"])
def test_compatible_section_references_are_reported_without_a_body_gap(tmp_path, part, content):
    path = fixtures.build_skipped_part(tmp_path / "refs.docx", part, content)
    doc = Word(path)
    side = part.split("_")[-1]
    _wrap_reference(doc.element.body.sectPr, side, nested=content == "hyphen")
    doc.save(path)
    document, alarm = _review(path)
    assert document.coverage is Coverage.LIMITED
    expected = {"alternate-content-excluded"}
    if content != "layout":
        expected.add(f"{side}-content-not-checked")
    assert set(document.warnings) == expected
    assert not document.limited_table_indices and not document.body_gaps
    assert alarm.status is CheckStatus.CONFIGURED
    assert alarm.comparison_state is ComparisonState.SAME


def test_historical_header_reference_does_not_report_current_header_content(tmp_path):
    path = fixtures.build_skipped_part(tmp_path / "prior.docx", "header", "chunk")
    doc = Word(path)
    section = doc.element.body.sectPr
    alternate = _wrap_reference(section, "header")
    change = parse_xml(
        f'<w:sectPrChange {fixtures.NSDECL} w:id="7" w:author="A"><w:sectPr/></w:sectPrChange>'
    )
    change[0].append(alternate)
    section.append(change)
    doc.save(path)
    document, alarm = _review(path)
    assert document.warnings == ("tracked-revisions-unsupported",)
    assert not document.body_gaps and not document.limited_table_indices
    assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("container", ["control", "custom", "nested"])
def test_current_section_in_an_excluded_block_still_reports_its_parts(tmp_path, part, container):
    path = fixtures.build_skipped_part(tmp_path / "block.docx", part, "chunk")
    doc = Word(path)
    doc.add_section()
    paragraph = doc.sections[0]._sectPr.getparent().getparent()
    block = parse_xml(f"<w:customXml {fixtures.NSDECL} w:element='Note'/>")
    if container != "control":
        block.append(paragraph)
    if container != "custom":
        control = parse_xml(f"<w:sdt {fixtures.NSDECL}><w:sdtContent/></w:sdt>")
        control[0].append(paragraph if container == "control" else block)
        block = control
    if container == "nested":
        _wrap_element(paragraph)
    doc.element.body.insert(0, block)
    doc.save(path)
    document, alarm = _review(path)
    assert document.coverage is Coverage.LIMITED
    assert f"{part.split('_')[-1]}-content-not-checked" in document.warnings
    assert document.body_gaps == {0} and not document.limited_table_indices
    assert alarm.status is CheckStatus.CONFIGURED
    assert alarm.comparison_state is ComparisonState.SAME


def test_table_paragraph_is_not_a_current_section_break(tmp_path):
    path = fixtures.build_skipped_part(tmp_path / "cell.docx", "header", "hyphen")
    doc = Word(path)
    # Word ignores a section break in a table. It must not become a body section.
    doc.tables[0].cell(1, 1).paragraphs[0]._p.get_or_add_pPr().append(doc.sections[0]._sectPr)
    doc.save(path)
    document, alarm = _review(path)
    assert "header-content-not-checked" not in document.warnings
    assert alarm.comparison_state is ComparisonState.SAME


@pytest.mark.parametrize("place", ["final", "paragraph", "prior"])
@pytest.mark.parametrize("wrapped", [False, True])
def test_section_column_choices_limit_only_current_coverage(tmp_path, place, wrapped):
    path = fixtures.build_skipped_part(tmp_path / "columns.docx", "continuation", "empty")
    doc = Word(path)
    if place == "paragraph":
        doc.add_section()
    section = doc.sections[0]._sectPr
    if place == "prior":
        history = parse_xml(
            f'<w:sectPrChange {fixtures.NSDECL} w:id="7" w:author="A">'
            "<w:sectPr><w:cols/></w:sectPr></w:sectPrChange>"
        )
        section.append(history)
        section = history[0]
    columns = section.find(qn("w:cols"))
    columns.set(qn("w:equalWidth"), "0")
    first = parse_xml(f'<w:col {fixtures.NSDECL} w:w="3600" w:space="720"/>')
    columns.append(first)
    columns.append(parse_xml(f'<w:col {fixtures.NSDECL} w:w="4320"/>'))
    if wrapped:
        _wrap_element(first, nested=True)
    doc.save(path)
    document, alarm = _review(path)
    if place == "prior":
        assert document.warnings == ("tracked-revisions-unsupported",)
    elif wrapped:
        assert document.warnings == ("alternate-content-excluded",)
    else:
        assert document.coverage is Coverage.COMPLETE
    assert not document.body_gaps and not document.limited_table_indices
    assert not any(b.text_gaps for b in document.blocks)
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


@pytest.mark.parametrize("location", ["body", "description", "continuation", *PARTS])
@pytest.mark.parametrize("revised", [True, False])
def test_numbering_revision_is_metadata_not_a_text_gap(tmp_path, location, revised):
    region = location if location in PARTS else "continuation"
    path = fixtures.build_skipped_part(tmp_path / "numbered.docx", region, "empty")
    doc = Word(path)
    if location == "body":
        paragraph = doc.paragraphs[0]._p
    elif location == "description":
        paragraph = doc.tables[0].cell(1, 1).paragraphs[0]._p
    elif location == "continuation":
        paragraph = doc.tables[0].rows[2]._tr.tc_lst[0].find(qn("w:p"))
    else:
        paragraph = getattr(doc.sections[0], location).paragraphs[0]._p
    previous = '<w:numberingChange w:id="6" w:author="A" w:original="%1:1:0:."/>'
    paragraph.get_or_add_pPr().append(
        parse_xml(
            f'<w:numPr {fixtures.NSDECL}><w:ilvl w:val="0"/><w:numId w:val="1"/>'
            f"{previous if revised else ''}</w:numPr>"
        )
    )
    doc.save(path)
    document, alarm = _review(path)
    assert document.coverage is (Coverage.LIMITED if revised else Coverage.COMPLETE)
    assert not document.body_gaps and all(not b.text_gaps for b in document.blocks)
    if revised:
        if location in PARTS:
            assert document.warnings == (f"{location.split('_')[-1]}-content-not-checked",)
        else:
            assert "tracked-revisions-unsupported" in document.warnings
        if location == "continuation":
            assert "merged-cell-continuation-content-excluded" in document.warnings
    if revised and location in ("description", "continuation"):
        assert document.limited_table_indices == {0}
        _uncertain(alarm)
    else:
        assert not document.limited_table_indices
        assert alarm.status is CheckStatus.CONFIGURED
        assert alarm.comparison_state is ComparisonState.SAME
