"""Deterministic synthetic DOCX fixtures for the S1/S2 technical spike.

Each builder writes a fixed-content fixture to ``path``. Expected outcomes for
these fixtures are hand-written as independent labels inside the spike test
files; do not derive expectations from probe output.

Cases that python-docx cannot generate through its public API are created by
small, documented raw-OOXML patches (double strike, invalid strike value,
orphan style reference, docDefaults strike, tracked revisions, content
controls, text boxes, hidden vertically-merged-cell content).
"""

from pathlib import Path
from typing import Literal

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches

NSDECL = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _raw(xml: str):  # type: ignore[no-untyped-def]
    return parse_xml(xml)


def build_normal(path: Path) -> Path:
    """Body paragraphs, split runs, adjacent same-format runs, whitespace, empty paragraph."""
    doc = Document()
    doc.add_paragraph("plain body paragraph one")
    p1 = doc.add_paragraph()
    p1.add_run("Hello ")
    bold = p1.add_run("bold")
    bold.bold = True
    p1.add_run(" world")
    p2 = doc.add_paragraph()
    p2.add_run("Alpha")
    p2.add_run("Beta")
    doc.add_paragraph("A  B\tC")
    doc.add_paragraph("")
    doc.save(path)
    return path


def build_table(path: Path) -> Path:
    """One body paragraph, a 2x2 table (one cell with two paragraphs), one trailing paragraph."""
    doc = Document()
    doc.add_paragraph("intro")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "r0c0"
    table.cell(0, 1).text = "r0c1"
    table.cell(1, 0).text = "r1c0"
    cell = table.cell(1, 1)
    cell.text = "cell para A"
    cell.add_paragraph("cell para B")
    doc.add_paragraph("outro")
    doc.save(path)
    return path


def build_gn_requirements(
    path: Path,
    rows: tuple[tuple[str, bool], ...],
    *,
    description_header: str = "功能描述",
    extra_paragraphs: tuple[tuple[str, bool | None], ...] = (),
) -> Path:
    """GN headings, editable description rows, and an exact hit in the next section."""
    doc = Document()
    doc.add_paragraph("GN36：票机延时退电功能")
    table = doc.add_table(rows=1, cols=3)
    table.cell(0, 0).text = "序号"
    table.cell(0, 1).text = "名称"
    table.cell(0, 2).text = description_header
    for number, (description, struck) in enumerate(rows, 1):
        serial, name, content = table.add_row().cells
        serial.text = str(number)
        name.paragraphs[0].add_run("票机延时").font.strike = struck
        content.paragraphs[0].add_run(description).font.strike = struck
    for description, struck in extra_paragraphs:
        run = table.cell(1, 2).add_paragraph().add_run(description)
        if struck is None:
            run._r.get_or_add_rPr().append(_raw(f'<w:strike {NSDECL} w:val="unknown"/>'))
        else:
            run.font.strike = struck

    doc.add_paragraph("GN37：车外灯检查功能")
    next_table = doc.add_table(rows=2, cols=2)
    next_table.cell(0, 0).text = "名称"
    next_table.cell(0, 1).text = "功能描述"
    next_table.cell(1, 0).text = "车外灯检查"
    next_table.cell(1, 1).text = "采集ON信号，延时30min；停止驱动（D30）"
    doc.save(path)
    return path


def build_gn_description_runs(
    path: Path,
    *rows: tuple[tuple[str, bool], ...],
    heading_struck: bool | None = False,
    row_name: str = "票机延时",
    next_section_rows: tuple[tuple[tuple[str, bool], ...], ...] = (),
) -> Path:
    """GN description rows with independently styled Word runs."""
    doc = Document()
    sections = [("GN36", rows)]
    if next_section_rows:
        sections.append(("GN37", next_section_rows))
    for code, section_rows in sections:
        heading = doc.add_paragraph(f"{code}：")
        heading_run = heading.add_run("票机延时退电功能")
        if heading_struck is None:
            heading_run._r.get_or_add_rPr().append(_raw(f'<w:strike {NSDECL} w:val="unknown"/>'))
        else:
            heading_run.font.strike = heading_struck
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "名称"
        table.cell(0, 1).text = "功能描述"
        for runs in section_rows:
            name, description = table.add_row().cells
            name.text = row_name
            for text, struck in runs:
                description.paragraphs[0].add_run(text).font.strike = struck
    doc.save(path)
    return path


def build_gn_grid_table(
    path: Path,
    layout: Literal[
        "leading-omission", "custom-cell", "excluded-cell", "merged-header", "nested-description"
    ],
) -> Path:
    """A description column whose Word grid position can differ from cell order."""
    doc = Document()
    doc.add_paragraph("GN36：票机延时退电功能")
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "名称"
    table.cell(0, 1).text = "功能描述"
    table.cell(0, 2).text = "备注"
    table.cell(1, 0).text = "票机延时"
    table.cell(1, 1).text = "采集ON信号，延时30min；停止驱动（D30）"
    table.cell(1, 2).text = "应当保持为备注"
    if layout == "merged-header":
        table.cell(0, 1).merge(table.cell(0, 2)).text = "功能描述"
    elif layout == "nested-description":
        description = table.cell(1, 1)
        text = description.text
        description.text = ""
        description.add_table(rows=1, cols=1).cell(0, 0).text = text
    else:
        row = table.rows[1]._tr
        first_cell = row.tc_lst[0]
        if layout == "leading-omission":
            row.remove(first_cell)
            row.insert(0, _raw(f'<w:trPr {NSDECL}><w:gridBefore w:val="1"/></w:trPr>'))
        elif layout == "custom-cell":
            wrapper = _raw(f'<w:customXml {NSDECL} w:element="hidden"/>')
            row.replace(first_cell, wrapper)
            wrapper.append(first_cell)
        else:
            wrapper = _raw(f"<w:sdt {NSDECL}><w:sdtContent/></w:sdt>")
            row.replace(first_cell, wrapper)
            wrapper[0].append(first_cell)
    doc.save(path)
    return path


def build_table_content_controls(path: Path) -> Path:
    """A 2x2 table whose row-2 second cell is wrapped in a ``w:sdt`` content
    control, plus a whole extra row wrapped in a ``w:sdt`` at the table level
    (Word repeating-section layout). Word renders both; the declared supported
    scope excludes them, so they must raise an explicit warning instead of
    vanishing silently. The unwrapped cells must still be extracted."""
    doc = Document()
    doc.add_paragraph("intro")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "VISIBLE-A"
    table.cell(0, 1).text = "VISIBLE-B"
    table.cell(1, 0).text = "VISIBLE-C"
    tr = table.rows[1]._tr
    tc = tr.tc_lst[1]
    sdt_cell = _raw(
        f'<w:sdt {NSDECL}><w:sdtPr><w:id w:val="7"/></w:sdtPr><w:sdtContent>'
        "<w:tc><w:p><w:r><w:t>SDT-CELL</w:t></w:r></w:p></w:tc></w:sdtContent></w:sdt>"
    )
    tr.replace(tc, sdt_cell)
    table._tbl.append(
        _raw(
            f'<w:sdt {NSDECL}><w:sdtPr><w:id w:val="8"/></w:sdtPr><w:sdtContent>'
            "<w:tr><w:tc><w:p><w:r><w:t>SDT-ROW-A</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>SDT-ROW-B</w:t></w:r></w:p></w:tc></w:tr>"
            "</w:sdtContent></w:sdt>"
        )
    )
    doc.save(path)
    return path


def build_table_long_cell(path: Path) -> Path:
    """One body paragraph and a 1x2 table whose second cell carries a long
    multi-paragraph 功能描述 — the real-document pattern where requirement
    text lives inside table cells and must stay visible in the document
    inspection view."""
    doc = Document()
    doc.add_paragraph("功能要求汇总")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "延时上电"
    long_line = (
        "KL30电后延时3s输出，检测到电压小于9V时立即关闭输出；"
        "具有过压保护功能，过压阈值为16V，过压后延时500ms恢复。"
    )
    cell = table.cell(0, 1)
    cell.text = long_line
    cell.add_paragraph("输出具有短路保护功能，短路解除后自动恢复。")
    doc.save(path)
    return path


def build_nested_merged(path: Path) -> Path:
    """3x3 grid with a gridSpan master, a vMerge master, patched hidden continuation
    content, and a nested table inside a cell."""
    doc = Document()
    table = doc.add_table(rows=3, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 0).text = "H-MERGE"
    table.cell(0, 2).text = "r0c2"
    table.cell(1, 0).text = "r1c0"
    table.cell(1, 1).text = "r1c1"
    table.cell(1, 2).merge(table.cell(2, 2))
    table.cell(1, 2).text = "V-MERGE"
    table.cell(2, 0).text = "r2c0"
    outer = table.cell(2, 1)
    outer.text = "outer-para"
    nested = outer.add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "NESTED-CELL"
    # Raw patch: the vertically merged continuation cell at (row 2, grid col 2)
    # contains text that Word does not display. Word requires each tc to end
    # with a paragraph; the continuation tc keeps an empty w:p which we fill.
    continuation_tc = table.rows[2]._tr.tc_lst[2]
    continuation_p = continuation_tc.find(qn("w:p"))
    continuation_p.append(_raw(f"<w:r {NSDECL}><w:t>HIDDEN-CONT</w:t></w:r>"))
    doc.save(path)
    return path


def build_strike_matrix(path: Path) -> Path:
    """S1 formatting matrix in one document."""
    doc = Document()
    doc.add_paragraph().add_run("direct strike").font.strike = True
    doc.add_paragraph().add_run("explicit false").font.strike = False
    p2 = doc.add_paragraph()
    p2.add_run("keep ")
    p2.add_run("gone ").font.strike = True
    p2.add_run("tail")
    struck = doc.styles.add_style("StruckStyle", WD_STYLE_TYPE.PARAGRAPH)
    struck.base_style = doc.styles["Normal"]
    struck.font.strike = True
    doc.add_paragraph("inherited", style=struck)
    p4 = doc.add_paragraph(style=struck)
    p4.add_run("override").font.strike = False
    # Raw patch: double strikethrough (python-docx cannot set dstrike via font).
    p5 = doc.add_paragraph()
    r5 = p5.add_run("dbl")
    r5._r.get_or_add_rPr().append(_raw(f"<w:dstrike {NSDECL}/>"))
    # Raw patch: invalid strike value, outside the ST_OnOff vocabulary.
    p6 = doc.add_paragraph()
    r6 = p6.add_run("maybe")
    r6._r.get_or_add_rPr().append(_raw(f'<w:strike {NSDECL} w:val="maybe"/>'))
    # Raw patch: character style reference to a style that does not exist.
    p7 = doc.add_paragraph()
    r7 = p7.add_run("orphan")
    r7._r.get_or_add_rPr().append(_raw(f'<w:rStyle {NSDECL} w:val="MissingStyle"/>'))
    doc.save(path)
    return path


def build_docdefaults_strike(path: Path) -> Path:
    """docDefaults-level strike; one plain paragraph, one explicit-false override."""
    doc = Document()
    doc_defaults_rpr = (
        doc.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    )  # type: ignore[union-attr]
    doc_defaults_rpr.append(_raw(f"<w:strike {NSDECL}/>"))
    doc.add_paragraph("plain")
    p1 = doc.add_paragraph()
    p1.add_run("off").font.strike = False
    doc.save(path)
    return path


def build_tracked_revisions(path: Path) -> Path:
    """One paragraph with tracked insert/delete plus one clean paragraph."""
    doc = Document()
    p0 = doc.add_paragraph()
    p0.add_run("kept ")
    # Raw patch: tracked insertion and deletion (python-docx has no revision API).
    p0._p.append(
        _raw(
            f'<w:ins {NSDECL} w:id="1" w:author="spike" w:date="2026-01-01T00:00:00Z">'
            "<w:r><w:t>INSERTED</w:t></w:r></w:ins>"
        )
    )
    p0._p.append(
        _raw(
            f'<w:del {NSDECL} w:id="2" w:author="spike" w:date="2026-01-01T00:00:00Z">'
            "<w:r><w:delText>REMOVED</w:delText></w:r></w:del>"
        )
    )
    doc.add_paragraph("clean paragraph")
    doc.save(path)
    return path


def build_excluded_parts(path: Path) -> Path:
    """Header/footer text, a body-level content-control paragraph, and a text box."""
    doc = Document()
    doc.add_paragraph("visible body")
    section = doc.sections[0]
    section.header.paragraphs[0].text = "HEADER TEXT"
    section.footer.paragraphs[0].text = "FOOTER TEXT"
    # Raw patch: body-level content control (w:sdt) holding a paragraph.
    # Inserted before sectPr to keep the required body element order.
    sect_pr = doc.element.body.find(qn("w:sectPr"))
    sect_pr.addprevious(
        _raw(
            f'<w:sdt {NSDECL}><w:sdtPr><w:id w:val="1"/></w:sdtPr>'
            "<w:sdtContent><w:p><w:r><w:t>SDT PARA</w:t></w:r></w:p></w:sdtContent></w:sdt>"
        )
    )
    # Raw patch: minimal text box (drawing/txbxContent) inside a body paragraph run.
    p1 = doc.add_paragraph()
    p1.add_run("host ")
    textbox_run = p1.add_run()
    textbox_run._r.append(
        _raw(
            "<mc:AlternateContent "
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            '<mc:Choice Requires="wps">'
            "<w:drawing "
            'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" {NSDECL}>'
            '<wp:inline><a:graphic><a:graphicData uri="wordprocessingShape">'
            "<wps:wsp><wps:txbx><w:txbxContent>"
            "<w:p><w:r><w:t>TEXTBOX TEXT</w:t></w:r></w:p>"
            "</w:txbxContent></wps:txbx></wps:wsp>"
            "</a:graphicData></a:graphic></wp:inline></w:drawing>"
            "</mc:Choice></mc:AlternateContent>"
        )
    )
    doc.save(path)
    return path


def build_hyperlink(path: Path) -> Path:
    """Hyperlink-wrapped runs (w:anchor links need no relationships):
    prefix/link/suffix order with a struck link run, a multi-run link, a link
    inside a table cell, and an invalid nested hyperlink whose inner run is
    invisible to paragraph.runs, iter_inner_content and Hyperlink.runs."""
    doc = Document()
    p0 = doc.add_paragraph()
    p0.add_run("Prefix ")
    p0._p.append(
        _raw(
            f'<w:hyperlink {NSDECL} w:anchor="bm1">'
            "<w:r><w:rPr><w:strike/></w:rPr><w:t>hyperlink text</w:t></w:r>"
            "</w:hyperlink>"
        )
    )
    p0.add_run(" suffix")
    p1 = doc.add_paragraph()
    p1._p.append(
        _raw(
            f'<w:hyperlink {NSDECL} w:anchor="bm2">'
            "<w:r><w:t>linkA</w:t></w:r>"
            "<w:r><w:rPr><w:strike/></w:rPr><w:t>linkB</w:t></w:r>"
            "</w:hyperlink>"
        )
    )
    cell_paragraph = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    cell_paragraph._p.append(
        _raw(f'<w:hyperlink {NSDECL} w:anchor="bm3"><w:r><w:t>cell link</w:t></w:r></w:hyperlink>')
    )
    p2 = doc.add_paragraph()
    p2._p.append(
        _raw(
            f'<w:hyperlink {NSDECL} w:anchor="bm4">'
            "<w:r><w:t>outer</w:t></w:r>"
            f'<w:hyperlink {NSDECL} w:anchor="bm5"><w:r><w:t>nested</w:t></w:r></w:hyperlink>'
            "</w:hyperlink>"
        )
    )
    doc.save(path)
    return path


def build_header_variants(path: Path) -> Path:
    """Default and first-page headers with paragraph text, plus an even-page
    footer whose only meaningful content is a table cell."""
    doc = Document()
    doc.add_paragraph("visible body")
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    doc.settings.odd_and_even_pages_header_footer = True
    section.header.paragraphs[0].add_run("DEFAULT HEADER")
    section.first_page_header.paragraphs[0].add_run("FIRST PAGE HEADER")
    even_footer = section.even_page_footer
    footer_table = even_footer.add_table(1, 1, Inches(2))
    footer_table.cell(0, 0).paragraphs[0].add_run("EVEN FOOTER TABLE CELL")
    doc.save(path)
    return path


def build_custom_default_style(path: Path) -> Path:
    """The default paragraph style is 'CorpBody' (w:default='1'), not 'Normal';
    'Normal' keeps no strike while CorpBody carries one, so paragraphs without
    an explicit pStyle must resolve strike through CorpBody."""
    doc = Document()
    styles = doc.styles.element
    normal = next(
        style for style in styles.findall(qn("w:style")) if style.get(qn("w:styleId")) == "Normal"
    )
    normal.attrib.pop(qn("w:default"), None)
    styles.append(
        _raw(
            f'<w:style {NSDECL} w:type="paragraph" w:default="1" w:styleId="CorpBody">'
            '<w:name w:val="CorpBody"/><w:qFormat/>'
            "<w:rPr><w:strike/></w:rPr>"
            "</w:style>"
        )
    )
    doc.add_paragraph("plain inherits CorpBody strike")
    p1 = doc.add_paragraph()
    p1.add_run("explicit off").font.strike = False
    doc.save(path)
    return path


def build_unsupported_structures(path: Path) -> Path:
    """Field codes (complex w:instrText and simple w:fldSimple), footnote and
    endnote references, a body-level w:altChunk and a w:smartTag wrapping a
    run — content that stays outside the supported scope and must never allow
    a silent COMPLETE result."""
    doc = Document()
    doc.add_paragraph("intro")
    p_field = doc.add_paragraph()
    for fragment in (
        f'<w:r {NSDECL}><w:fldChar w:fldCharType="begin"/></w:r>',
        f'<w:r {NSDECL}><w:instrText xml:space="preserve"> REF _Ref1 \\h </w:instrText></w:r>',
        f'<w:r {NSDECL}><w:fldChar w:fldCharType="separate"/></w:r>',
        f"<w:r {NSDECL}><w:t>field result text</w:t></w:r>",
        f'<w:r {NSDECL}><w:fldChar w:fldCharType="end"/></w:r>',
    ):
        p_field._p.append(_raw(fragment))
    p_simple = doc.add_paragraph()
    p_simple._p.append(
        _raw(
            f'<w:fldSimple {NSDECL} w:instr=" REF _Ref2 \\h ">'
            "<w:r><w:t>fldSimple cached result</w:t></w:r>"
            "</w:fldSimple>"
        )
    )
    p_note = doc.add_paragraph()
    p_note.add_run("body with footnote")
    p_note._p.append(_raw(f'<w:r {NSDECL}><w:footnoteReference w:id="2"/></w:r>'))
    p_end = doc.add_paragraph()
    p_end.add_run("body with endnote")
    p_end._p.append(_raw(f'<w:r {NSDECL}><w:endnoteReference w:id="2"/></w:r>'))
    p_tag = doc.add_paragraph()
    p_tag._p.append(
        _raw(
            f'<w:smartTag {NSDECL} w:element="city">'
            "<w:r><w:t>smart tag text</w:t></w:r>"
            "</w:smartTag>"
        )
    )
    p_tag.add_run(" tail")
    # altChunk at body level, before sectPr, referencing an absent relationship
    # (the package opens fine; only the reference is kept for detection).
    sect_pr = doc.element.body.find(qn("w:sectPr"))
    sect_pr.addprevious(
        _raw(
            f'<w:altChunk {NSDECL} r:id="rId100" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
        )
    )
    doc.add_paragraph("clean paragraph")
    doc.save(path)
    return path


def build_ole_container(path: Path) -> Path:
    """The 512-byte OLE compound-file header Word produces for password-
    protected documents (signature D0 CF 11 E0 A1 B1 1A E1). Not a ZIP/OOXML
    package; exercises the container-format failure path only — not a full
    encrypted-document validation."""
    header = bytearray(512)
    header[0:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    header[24:26] = (0x003E).to_bytes(2, "little")  # minor version
    header[26:28] = (0x0003).to_bytes(2, "little")  # major version
    header[28:30] = (0xFFFE).to_bytes(2, "little")  # little-endian byte order
    header[30:32] = (0x0009).to_bytes(2, "little")  # 512-byte sectors
    header[32:34] = (0x0006).to_bytes(2, "little")  # 64-byte mini sectors
    path.write_bytes(bytes(header))
    return path


def build_requirement_strike(path: Path) -> Path:
    """S6 composition fixture: three requirement sentences, one per strike row.

    p0 fully active (CONFIGURED row), p1 with only the value part struck
    (partial-strike row), p2 fully struck (STRUCK_OUT row). Detection phrases
    differ per paragraph so each S6 item matches exactly one paragraph.
    """
    doc = Document()
    doc.add_paragraph("A功能增加延时3s")
    p1 = doc.add_paragraph()
    p1.add_run("B功能增加延时")
    struck = p1.add_run("3s")
    struck.font.strike = True
    p2 = doc.add_paragraph("C功能增加延时2s")
    for run in p2.runs:
        run.font.strike = True
    doc.save(path)
    return path


def build_empty(path: Path) -> Path:
    """A valid document with no paragraphs and no tables."""
    doc = Document()
    doc.save(path)
    return path


def build_malformed(path: Path) -> Path:
    """Bytes that are not an OOXML package at all."""
    path.write_bytes(b"this is not a zip package")
    return path


def build_review_format_revision(path: Path, revision: str) -> Path:
    """Attach a prior property snapshot without changing the current visible text."""
    doc = Document()
    paragraph = doc.add_paragraph("可见正文")
    table = doc.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "可见表格"
    if revision == "rPrChange":
        properties = paragraph.runs[0]._r.get_or_add_rPr()
        old_properties = "<w:rPr><w:strike/></w:rPr>"
    elif revision == "pPrChange":
        properties = paragraph._p.get_or_add_pPr()
        old_properties = '<w:pPr><w:jc w:val="right"/></w:pPr>'
    elif revision == "tblPrChange":
        properties = table._tbl.tblPr
        old_properties = '<w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr>'
    else:
        raise ValueError(revision)
    properties.append(
        _raw(f'<w:{revision} {NSDECL} w:id="1" w:author="Fixture">{old_properties}</w:{revision}>')
    )
    doc.save(path)
    return path


def build_review_revision(path: Path, revision: str, placement: str) -> Path:
    """Revision markup has no python-docx authoring API."""
    doc = Document()
    table = doc.add_table(rows=2, cols=1)
    table.cell(1, 0).text = "正常行"
    marker = _raw(f'<w:{revision} {NSDECL} w:id="1"/>')
    if placement == "row-properties":
        table.cell(0, 0).text = "开启高压输出"
        table.rows[0]._tr.get_or_add_trPr().append(marker)
    else:
        paragraph = doc.add_paragraph("开启高压输出")
        if placement == "body":
            paragraph._p.addprevious(marker)
        else:
            table.cell(0, 0)._tc.append(marker)
        marker.append(paragraph._p)
    doc.save(path)
    return path


def build_review_inline_control(
    path: Path, before: str, after: str, *, gn_heading: bool = False
) -> Path:
    """python-docx has no public authoring API for an inline content control."""
    doc = Document()
    paragraph = doc.add_paragraph(before)
    paragraph._p.append(
        _raw(
            f"<w:sdt {NSDECL}><w:sdtContent><w:r><w:t>或关闭备用输出</w:t></w:r>"
            "</w:sdtContent></w:sdt>"
        )
    )
    paragraph.add_run(after)
    if gn_heading:
        table = doc.add_table(rows=2, cols=1)
        table.cell(0, 0).text = "功能描述"
        table.cell(1, 0).text = "延时30min后允许输出"
    doc.save(path)
    return path


def build_review_header_footer_control(path: Path, variant: str) -> Path:
    doc = Document()
    part = getattr(doc.sections[0], variant)
    part.paragraphs[0]._p.addnext(
        _raw(
            f"<w:sdt {NSDECL}><w:sdtContent><w:p><w:r><w:t>页眉页脚文字</w:t></w:r></w:p>"
            "</w:sdtContent></w:sdt>"
        )
    )
    doc.add_paragraph("正文")
    doc.save(path)
    return path


def build_review_prohibition(path: Path, text: str = "禁止开启高压输出") -> Path:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(path)
    return path


def build_review_strike_inheritance(path: Path, layer: str, strike_tag: str, value: str) -> Path:
    """Build an explicit style chain and inject the chosen ST_OnOff value."""
    doc = Document()
    styles = doc.styles
    default_paragraph = styles.default(WD_STYLE_TYPE.PARAGRAPH)
    assert default_paragraph is not None
    explicit = styles.add_style("Explicit", WD_STYLE_TYPE.PARAGRAPH)
    paragraph_base = styles.add_style("ParagraphBase", WD_STYLE_TYPE.PARAGRAPH)
    explicit.base_style = paragraph_base
    character = styles.add_style("Character", WD_STYLE_TYPE.CHARACTER)
    character_base = styles.add_style("CharacterBase", WD_STYLE_TYPE.CHARACTER)
    character.base_style = character_base
    run = doc.add_paragraph(style=explicit).add_run("开启高压输出", style=character)
    defaults = styles.element.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}")
    targets = {
        "direct": run._r.get_or_add_rPr(),
        "character": character_base.element.get_or_add_rPr(),
        "paragraph": paragraph_base.element.get_or_add_rPr(),
        "default": default_paragraph.element.get_or_add_rPr(),
        "doc-defaults": defaults,
    }
    assert targets[layer] is not None
    targets[layer].append(_raw(f'<w:{strike_tag} {NSDECL} w:val="{value}"/>'))
    if value == "0":
        # The direct setting is an explicit override, including for dstrike.
        default_paragraph.element.get_or_add_rPr().append(
            _raw(f'<w:{strike_tag} {NSDECL} w:val="1"/>')
        )
    doc.save(path)
    return path


def build_review_segments(path: Path, segments: tuple[tuple[str, bool], ...]) -> Path:
    """Insert an excluded tracked revision between each pair of visible runs."""
    doc = Document()
    paragraph = doc.add_paragraph()
    for index, (text, struck) in enumerate(segments):
        if index:
            paragraph._p.append(
                _raw(
                    f'<w:ins {NSDECL} w:id="{index}" w:author="Fixture">'
                    "<w:r><w:t>未检查</w:t></w:r></w:ins>"
                )
            )
        paragraph.add_run(text).font.strike = struck
    doc.save(path)
    return path


def build_inline_omission(
    path: Path,
    kind: str,
    location: Literal["body", "hyperlink", "cell"],
    before: str,
    after: str,
) -> Path:
    """Patch inline markup unavailable through the public python-docx API."""
    doc = Document()
    paragraph = (
        doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
        if location == "cell"
        else doc.add_paragraph()
    )
    parent = paragraph._p
    if location == "hyperlink":
        link = _raw(f'<w:hyperlink {NSDECL} w:anchor="target"/>')
        parent.append(link)
        parent = link
    first = paragraph.add_run(before)
    parent.append(first._r)
    symbol = '<w:sym w:font="Wingdings" w:char="F0FC"/>'
    if kind == "same-run":
        first._r.append(_raw(f'<w:sym {NSDECL} w:font="Wingdings" w:char="F0FC"/>'))
        first.add_text(after)
        doc.save(path)
        return path
    if kind == "math":
        parent.append(
            _raw(
                '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>X</m:t></m:r></m:oMath>'
            )
        )
    elif kind == "ruby":
        parent.append(
            _raw(
                f"<w:r {NSDECL}><w:ruby><w:rubyPr/>"
                "<w:rt><w:r><w:t>Reading</w:t></w:r></w:rt>"
                "<w:rubyBase><w:r><w:t>X</w:t></w:r></w:rubyBase></w:ruby></w:r>"
            )
        )
    elif kind in ("markers", "field"):
        for marker in ("begin", "separate", "end"):
            parent.append(_raw(f'<w:r {NSDECL}><w:fldChar w:fldCharType="{marker}"/></w:r>'))
            if marker == "begin" and kind == "field":
                parent.append(_raw(f"<w:r {NSDECL}><w:instrText>PAGE</w:instrText></w:r>"))
    elif kind == "customXml":
        parent.append(
            _raw(
                f'<w:customXml {NSDECL} w:element="hidden">'
                "<w:r><w:t>OTHER</w:t></w:r></w:customXml>"
            )
        )
    else:
        part = symbol if kind == "sym" else f"<w:{kind}/>"
        parent.append(_raw(f"<w:r {NSDECL}>{part}</w:r>"))
    parent.append(paragraph.add_run(after)._r)
    doc.save(path)
    return path


def build_compatibility_gap(
    path: Path,
    kind: Literal["customXml", "object", "text", "direct-object"],
    location: Literal["body", "hyperlink", "cell"],
    before: str,
    after: str,
) -> Path:
    """Patch compatibility markup between runs or inside one run (objects)."""
    doc = Document()
    paragraph = (
        doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
        if location == "cell"
        else doc.add_paragraph()
    )

    def branch(label: str) -> str:
        if kind == "object":
            return "<w:object/>"
        run = f"<w:r><w:t>{label}</w:t></w:r>"
        if kind == "customXml":
            return f'<w:customXml w:element="test">{run}</w:customXml>'
        return run

    gap = (
        _raw(f"<w:object {NSDECL}/>")
        if kind == "direct-object"
        else _raw(
            f"<mc:AlternateContent {NSDECL} "
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
            f'<mc:Choice Requires="w14">{branch("CHOICE")}</mc:Choice>'
            f"<mc:Fallback>{branch('FALLBACK')}</mc:Fallback></mc:AlternateContent>"
        )
    )
    first = paragraph.add_run(before)
    if kind in ("object", "direct-object"):
        first._r.append(gap)
        first.add_text(after)
    else:
        paragraph._p.append(gap)
        paragraph.add_run(after)
    if location == "hyperlink":
        link = _raw(f'<w:hyperlink {NSDECL} w:anchor="target"/>')
        link.extend(list(paragraph._p))
        paragraph._p.append(link)
    doc.save(path)
    return path


def build_block_gap(path: Path, level: str, wrapper: str) -> Path:
    """Wrap a native block or grid unit without changing its contents."""
    doc = Document()
    if level == "body":
        target = doc.add_paragraph("ALARM")._p
        doc.add_paragraph("KEEP")
    else:
        table = doc.add_table(rows=2, cols=3)
        if level == "nested":
            table = table.cell(0, 0).add_table(rows=2, cols=3)
        first = table.cell(0, 0).merge(table.cell(0, 1))
        first.text = "ALARM"
        if level == "row":
            table.cell(1, 2).text = "KEEP"
            target = table.rows[0]._tr
        else:
            table.cell(0, 2).text = "KEEP"
            target = first.paragraphs[0]._p if level == "paragraph" else first._tc
    parent = target.getparent()
    if wrapper in ("alternate", "unequal"):
        from copy import deepcopy

        outer = _raw(
            f"<mc:AlternateContent {NSDECL} "
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
            '<mc:Choice Requires="w14"/><mc:Fallback/></mc:AlternateContent>'
        )
        outer[1].append(deepcopy(target))
        container = outer[0]
        if wrapper == "unequal":
            container.append(deepcopy(target))
    else:
        outer = _raw(f'<w:customXml {NSDECL} w:element="hidden"/>')
        container = outer
        if wrapper == "control":
            outer = _raw(f"<w:sdt {NSDECL}><w:sdtContent/></w:sdt>")
            outer[0].append(container)
        elif wrapper == "revision":
            outer = _raw(f'<w:ins {NSDECL} w:id="1" w:author="test"/>')
            outer.append(container)
    parent.replace(target, outer)
    container.append(target)
    doc.save(path)
    return path


def build_nontext_exclusion(path: Path, location: str, kind: str) -> Path:
    """Insert unsupported content without w:t in a part skipped by normal traversal."""
    doc = Document()
    if location == "header":
        paragraph = doc.sections[0].header.paragraphs[0]._p
    else:
        table = doc.add_table(rows=2, cols=1)
        table.cell(0, 0).merge(table.cell(1, 0)).text = "KEEP"
        paragraph = table.rows[1]._tr.tc_lst[0].find(qn("w:p"))
    part = '<w:sym w:font="Wingdings" w:char="F0FC"/>' if kind == "sym" else "<w:drawing/>"
    paragraph.append(_raw(f"<w:r {NSDECL}>{part}</w:r>"))
    doc.save(path)
    return path


def build_gn_body_gap(path: Path, position: str, wrapper: str) -> Path:
    """Place a hidden second heading around a valid GN section."""
    doc = Document(build_gn_grid_table(path, "leading-omission"))
    hidden = _raw(
        f"<w:{wrapper} {NSDECL}><w:p><w:r><w:t>GN37：Other</w:t></w:r></w:p></w:{wrapper}>"
    )
    if wrapper == "sdt":
        content = _raw(f"<w:sdtContent {NSDECL}/>")
        content.append(hidden[0])
        hidden.append(content)
    if position == "before":
        doc.paragraphs[0]._p.addprevious(hidden)
    elif position == "between":
        doc.paragraphs[0]._p.addnext(hidden)
    else:
        doc.tables[0]._tbl.addnext(hidden)
    doc.save(path)
    return path


def add_interrupted_paragraph(doc, left: str, omitted: str, right: str, wrapper: str):
    """Keep a real body paragraph, wrapping just its middle run in unsupported OOXML."""
    paragraph = doc.add_paragraph(left)
    run = f"<w:r><w:t>{omitted}</w:t></w:r>"
    if wrapper == "sdt":
        xml = f"<w:sdt {NSDECL}><w:sdtContent>{run}</w:sdtContent></w:sdt>"
    elif wrapper == "customXml":
        xml = f'<w:customXml {NSDECL} w:element="section">{run}</w:customXml>'
    elif wrapper == "alternate":
        xml = (
            f"<mc:AlternateContent {NSDECL} "
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
            f'<mc:Choice Requires="w14">{run}</mc:Choice>'
            f"<mc:Fallback>{run}</mc:Fallback></mc:AlternateContent>"
        )
    elif wrapper == "ins":
        xml = f'<w:ins {NSDECL} w:id="3" w:author="test">{run}</w:ins>'
    else:
        raise ValueError(wrapper)
    paragraph._p.append(_raw(xml))
    paragraph.add_run(right)
    return paragraph


def build_skipped_part(path: Path, location: str, content: str) -> Path:
    """Use an explicit section part or a real vMerge continuation with no w:t."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import OxmlElement

    doc = Document()
    doc.add_paragraph("GN36：ALARM")
    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 1).text = "功能描述"
    table.cell(1, 1).text = "Delay2s"
    table.cell(1, 0).merge(table.cell(2, 0)).text = "KEEP"
    if location == "continuation":
        container = table.rows[2]._tr.tc_lst[0]
        part = doc.part
    else:
        region = getattr(doc.sections[0], location)
        container = region._element
        part = region.part
    paragraph = container.find(qn("w:p"))
    if content == "chunk":
        # Add an internal Alternative Format Import Part, never a live URL.
        imported = Part(PackURI("/word/extra.html"), "text/html", b"<p>HIDDEN</p>", part.package)
        rid = part.relate_to(imported, RT.A_F_CHUNK)
        chunk = OxmlElement("w:altChunk")
        chunk.set(qn("r:id"), rid)
        container.insert(container.index(paragraph), chunk)
    elif content == "paragraph-change":
        paragraph.append(
            _raw(
                f'<w:pPr {NSDECL}><w:pPrChange w:id="2" w:author="A">'
                "<w:pPr><w:keepNext/></w:pPr></w:pPrChange></w:pPr>"
            )
        )
    elif content == "run-change":
        paragraph.append(
            _raw(
                f'<w:r {NSDECL}><w:rPr><w:rPrChange w:id="2" w:author="A">'
                "<w:rPr><w:strike/></w:rPr></w:rPrChange></w:rPr></w:r>"
            )
        )
    elif content == "hyphen":
        paragraph.append(_raw(f"<w:r {NSDECL}><w:noBreakHyphen/></w:r>"))
    elif content == "nested":
        paragraph.append(
            _raw(
                f"<w:sdt {NSDECL}><w:sdtContent><w:r><w:noBreakHyphen/></w:r>"
                "</w:sdtContent></w:sdt>"
            )
        )
    elif content == "layout":
        paragraph.append(_raw(f"<w:pPr {NSDECL}><w:keepNext/></w:pPr>"))
        paragraph.append(_raw(f'<w:bookmarkStart {NSDECL} w:id="2" w:name="b"/>'))
        paragraph.append(
            _raw(
                f"<w:r {NSDECL}><w:rPr><w:b/></w:rPr>"
                "<w:lastRenderedPageBreak/><w:softHyphen/></w:r>"
            )
        )
        paragraph.append(_raw(f'<w:bookmarkEnd {NSDECL} w:id="2"/>'))
    elif content != "empty":
        raise ValueError(content)
    doc.save(path)
    return path
