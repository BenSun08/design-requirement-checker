"""Synthetic run containers that python-docx cannot create with its public API."""

import pytest
from docx import Document as WordDocument
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from fixture_factory import NSDECL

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
from design_requirement_checker.ui.main_window import MainWindow

_SYMBOL = '<w:sym w:font="Wingdings" w:char="F0FC"/>'
_MARKERS = (
    '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
    '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
)


def _run(text):
    return f"<w:r><w:t>{text}</w:t></w:r>"


def _direction(tag, contents):
    return f'<w:{tag} w:val="ltr">{contents}</w:{tag}>'


def _link(contents):
    return f'<w:hyperlink w:anchor="target">{contents}</w:hyperlink>'


def _verify(tmp_path, contents, *, in_cell=False, expected=""):
    doc = WordDocument()
    paragraph = (
        doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0] if in_cell else doc.add_paragraph()
    )
    runs = parse_xml(
        f"<w:p {NSDECL} "
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        f"{contents}</w:p>"
    )
    paragraph._p.extend(list(runs))
    return _check_document(tmp_path, doc, expected)


def _check_document(tmp_path, doc, expected=""):
    path = tmp_path / "inline.docx"
    doc.save(path)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    item = CheckItem("alarm", "A", "Alert", "ALARM", expected_description=expected)
    (result,) = verify_document(document, (item,)).results
    assert path.read_bytes() == original
    return document, result


@pytest.mark.parametrize("tag", ["dir", "bdo"])
@pytest.mark.parametrize(
    ("contents", "warning"),
    [
        (f"<w:r>{_SYMBOL}</w:r>", "symbol-excluded"),
        (_MARKERS, "field-code-content-excluded"),
        (f'<w:customXml w:element="x">{_run("X")}</w:customXml>', "custom-xml-content-excluded"),
        (
            f"<w:sdt><w:sdtContent>{_run('X')}</w:sdtContent></w:sdt>",
            "content-control-content-excluded",
        ),
        (
            '<mc:AlternateContent><mc:Choice Requires="w14"><w:r><w:t>X</w:t></w:r>'
            "</mc:Choice><mc:Fallback><w:r><w:t>Y</w:t></w:r></mc:Fallback></mc:AlternateContent>",
            "alternate-content-excluded",
        ),
    ],
    ids=["symbol", "field-markers", "custom-xml", "control", "alternatives"],
)
def test_directional_omission_breaks_identity(tmp_path, tag, contents, warning):
    text = _run("AL") + _direction(tag, contents) + _run("ARM")
    doc, result = _verify(tmp_path, text)
    assert result.resolution is Resolution.RESOLVED
    assert result.status is CheckStatus.MISSING and not result.evidence
    assert doc.coverage is Coverage.LIMITED and doc.warnings == (warning,)
    (block,) = doc.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (2,))


@pytest.mark.parametrize("tag", ["delText", "delInstrText"])
@pytest.mark.parametrize("layout", ["same-run", "linked-cell", "revision"])
def test_deleted_run_content_cannot_join_evidence_without_a_revision_container(
    tmp_path, tag, layout
):
    # Include malformed producers that omit w:del. No accepted text can be inferred.
    marker = f"<w:{tag}>X</w:{tag}>"
    if layout == "same-run":
        markup = f"<w:r><w:t>AL</w:t>{marker}<w:t>ARM</w:t></w:r>"
    else:
        content = f"<w:r>{marker}</w:r>"
        if layout == "revision":
            content = f'<w:del w:id="5" w:author="A">{content}</w:del>'
        markup = _link(_direction("dir", _run("AL") + content + _run("ARM")))
    document, result = _verify(tmp_path, markup, in_cell=layout == "linked-cell")
    assert result.status is CheckStatus.MISSING and not result.evidence
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == ("tracked-revisions-unsupported",)
    assert document.limited_table_indices == ({0} if layout == "linked-cell" else set())
    (block,) = document.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (2,))


@pytest.mark.parametrize("tag", ["dir", "bdo"])
def test_directional_runs_and_first_level_links_retain_source_order(tmp_path, tag):
    contents = _run("AL") + _direction(tag, _run("X")) + _run("ARM。")
    contents += _direction(tag, _link(_run("ALARM"))) + _link(_direction(tag, _run("ALARM")))
    contents += _run("AL") + f'<w:{tag} w:val="rtl">{_run("ARM")}</w:{tag}>'
    doc, result = _verify(tmp_path, contents, in_cell=True)
    assert doc.coverage is Coverage.COMPLETE and not doc.warnings
    (block,) = doc.blocks
    assert block.text == "ALXARM。ALARMALARMALARM"
    assert not block.text_gaps
    assert result.status is CheckStatus.CONFIGURED
    assert [e.matched_span for e in result.evidence] == [(7, 12), (12, 17), (17, 22)]


def test_directional_wrapper_does_not_reenable_a_nested_hyperlink(tmp_path):
    nested = _direction("dir", _link(_run("ALARM")))
    doc, result = _verify(tmp_path, _link(_run("AL") + nested + _run("ARM")), in_cell=True)
    assert result.status is CheckStatus.MISSING and not result.evidence
    assert doc.warnings == ("nested-hyperlink-content-excluded",)
    assert doc.limited_table_indices == {0}
    assert doc.blocks[0].text_gaps == (2,)


def test_directional_field_keeps_only_visible_result(tmp_path):
    field = (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        "<w:r><w:instrText>DOCPROPERTY ALARM</w:instrText></w:r>"
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        "<w:r><w:t>ALARM</w:t></w:r>"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )
    doc, result = _verify(tmp_path, _link(_direction("bdo", field)), in_cell=True)
    assert doc.warnings == ("field-code-content-excluded",)
    assert doc.limited_table_indices == {0}
    (block,) = doc.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (0, 5))
    assert result.status is CheckStatus.CONFIGURED
    (hit,) = result.evidence
    assert (hit.block_id, hit.matched_span) == ("t0r0c0:table-cell:p0", (0, 5))


@pytest.mark.parametrize("suffix", ["2s", "3s"])
def test_directional_gap_prevents_description_comparison(tmp_path, suffix):
    gap = _direction("dir", _direction("bdo", f"<w:r>{_SYMBOL}</w:r>"))
    doc, result = _verify(tmp_path, _run("ALARM") + gap + _run(suffix), expected="ALARM2s")
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert doc.blocks[0].text_gaps == (5,)
    (hit,) = result.evidence
    assert hit.matched_span == hit.requirement_span == (0, 5)


def test_directional_split_run_keeps_strike_and_omissions_after_verification(tmp_path, qapp):
    run = (
        f"<w:r><w:rPr><w:strike/></w:rPr>{_SYMBOL}<w:t>ALARM。AL</w:t>"
        f"{_SYMBOL}{_SYMBOL}<w:t>ARM。ALARM</w:t>{_SYMBOL}</w:r>"
    )
    doc, result = _verify(tmp_path, _link(_direction("dir", _direction("bdo", run))), in_cell=True)
    assert result.status is CheckStatus.STRUCK_OUT
    assert doc.limited_table_indices == {0}
    (block,) = doc.blocks
    assert block.text_gaps == (0, 8, 17)
    assert [(r.start_offset, r.end_offset, r.effective_strike) for r in block.runs] == [
        (0, 8, True),
        (8, 17, True),
    ]
    assert [(e.matched_span, e.strike_coverage) for e in result.evidence] == [
        ((0, 5), StrikeCoverage.FULL),
        ((12, 17), StrikeCoverage.FULL),
    ]
    window = MainWindow()
    try:
        window.show_import_outcome(doc)
        assert window.complete_verification(window.start_verification(), (result,))
        for index in (0, 1):
            window._select_evidence(index)
            excerpt = window._detail_view.document()
            assert (
                "〔有内容未检查〕ALARM。AL〔有内容未检查〕ARM。ALARM〔有内容未检查〕"
                in excerpt.toPlainText()
            )
            assert excerpt.find("ARM。ALARM").charFormat().fontStrikeOut()
    finally:
        window.close()


def _revision(tag, contents):
    return f'<{tag} w:id="42" w:author="Fixture">{contents}</{tag}>'


@pytest.mark.parametrize("tag", ["w14:conflictIns", "w14:conflictDel", "w:ins", "w:del"])
def test_conflict_revision_never_joins_or_supplies_identity(tmp_path, tag):
    payload = _run("X") + _run("ALARM")
    doc, result = _verify(tmp_path, _run("AL") + _revision(tag, payload) + _run("ARM"))
    assert result.status is CheckStatus.MISSING and not result.evidence
    assert doc.coverage is Coverage.LIMITED
    assert doc.warnings == ("tracked-revisions-unsupported",)
    (block,) = doc.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (2,))


@pytest.mark.parametrize("tag", ["w14:conflictIns", "w14:conflictDel"])
@pytest.mark.parametrize("suffix", ["2s", "3s"])
def test_conflict_revision_breaks_comparison_even_inside_directional_link(tmp_path, tag, suffix):
    payload = _run("X") if tag == "w14:conflictIns" else "<w:r><w:delText>X</w:delText></w:r>"
    gap = _revision(tag, payload)
    content = _link(_run("ALARM") + _direction("bdo", gap) + _run(suffix))
    doc, result = _verify(tmp_path, content, in_cell=True, expected="ALARM2s")
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert doc.limited_table_indices == {0}
    assert doc.blocks[0].text_gaps == (5,)
    (hit,) = result.evidence
    assert hit.matched_span == hit.requirement_span == (0, 5)


@pytest.mark.parametrize("tag", ["w14:conflictIns", "w14:conflictDel"])
def test_conflict_revision_preserves_independent_contradictory_hits(tmp_path, tag):
    gap = _revision(tag, f"<w:sdt><w:sdtContent><w:r>{_SYMBOL}</w:r></w:sdtContent></w:sdt>")
    struck = "<w:r><w:rPr><w:strike/></w:rPr><w:t>ALARM。AL</w:t></w:r>"
    doc, result = _verify(tmp_path, _link(struck + gap + _run("ARM。ALARM")), in_cell=True)
    assert result.resolution is Resolution.UNRESOLVED and result.status is None
    assert doc.limited_table_indices == {0}
    assert set(doc.warnings) == {
        "tracked-revisions-unsupported",
        "content-control-content-excluded",
        "symbol-excluded",
    }
    (block,) = doc.blocks
    assert block.text_gaps == (8,)
    assert [(e.matched_span, e.strike_coverage) for e in result.evidence] == [
        ((0, 5), StrikeCoverage.FULL),
        ((12, 17), StrikeCoverage.NONE),
    ]


@pytest.mark.parametrize("wrapped", [False, True])
def test_subdocument_reference_stays_external_and_breaks_identity(tmp_path, wrapped):
    chapter = WordDocument()
    chapter.add_paragraph("ALARM")
    target = tmp_path / "chapter.docx"
    chapter.save(target)
    original = target.read_bytes()
    master = WordDocument()
    # A subdocument anchor refers to another file through an external relationship.
    relation = master.part.relate_to(
        target.name,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/subDocument",
        is_external=True,
    )
    paragraph = master.add_paragraph("AL")
    anchor = f'<w:subDoc {nsdecls("w", "r")} r:id="{relation}"/>'
    if wrapped:
        anchor = f'<w:dir {NSDECL} w:val="ltr">{anchor}</w:dir>'
    paragraph._p.append(parse_xml(anchor))
    paragraph.add_run("ARM")
    doc, result = _check_document(tmp_path, master)
    assert result.status is CheckStatus.MISSING and not result.evidence
    assert doc.coverage is Coverage.LIMITED and doc.warnings == ("subdocument-content-excluded",)
    (block,) = doc.blocks
    assert (block.text, block.text_gaps) == ("ALARM", (2,))
    assert target.read_bytes() == original
