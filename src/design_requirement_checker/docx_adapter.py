"""OOXML ingestion adapter: python-docx 1.2.0 + focused OOXML/XML access.

Strategy validated by the executed S1/S2 spike (docs/plan.md §4):
python-docx opens the package and provides paragraph/table/run structure,
while focused lxml access resolves what its API cannot see — the style
inheritance chain (``w:basedOn``), ``docDefaults``, merged-cell grid
geometry, tracked revisions, orphan style references and excluded
structures (content controls, text boxes, headers/footers, field codes,
footnote/endnote references, ``w:altChunk``, smart tags, nested hyperlinks).

Conservative policies enforced here (docs/constitution.md §5–§6):
- effective strike resolves run rPr -> character style chain -> paragraph
  style chain -> last enabled default paragraph style -> docDefaults ->
  default off;
- unresolvable formatting (invalid values, orphan references, broken chains,
  double strike pending a product decision) stays unknown with a reason and
  is never silently converted to False;
- runs inside hyperlinks are extracted in document order alongside explicit
  boundaries for excluded inline content;
- tracked revisions, excluded structures and hidden merged-cell continuation
  content produce explicit LIMITED warnings instead of silent loss;
- merged-cell masters are extracted exactly once at their master grid
  position; vMerge continuations are skipped.

This is the only module where python-docx objects exist. It reads the file
bytes once, never writes, and returns domain values only. Offsets are Python
code-point indices with half-open ``[start, end)`` ranges.
"""

import hashlib
import io
import zipfile
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from docx import Document as open_docx_package
from docx.exceptions import InvalidXmlError
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml import OxmlElement
from docx.oxml.exceptions import InvalidXmlError as OxmlInvalidXmlError
from docx.oxml.ns import qn
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml import etree  # type: ignore[import-untyped]

from design_requirement_checker.domain import (
    BlockType,
    Coverage,
    Document,
    DocumentBlock,
    DocumentLocation,
    Part,
    TableCellCoordinates,
    TextRun,
)

_ON = frozenset({"true", "1", "on"})
_OFF = frozenset({"false", "0", "off"})
_REVISION_TAGS = (
    qn("w:ins"),
    qn("w:del"),
    qn("w:moveFrom"),
    qn("w:moveTo"),
    qn("w14:conflictIns"),
    qn("w14:conflictDel"),
)
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ALTERNATE = _MC + "AlternateContent"
_BLOCK_WARNINGS = {
    _ALTERNATE: "alternate-content-excluded",
    qn("m:oMath"): "math-content-excluded",
    qn("m:oMathPara"): "math-content-excluded",
    qn("w:contentPart"): "content-part-excluded",
    qn("w:customXml"): "custom-xml-content-excluded",
    qn("w:sdt"): "content-control-content-excluded",
    **dict.fromkeys(_REVISION_TAGS, "tracked-revisions-unsupported"),
}
# OMML objects may occur directly in a Word paragraph without an oMath wrapper.
# Keep this to paragraph content, excluding properties such as w:rPr/w:oMath.
_MATH_CONTENT = tuple(
    qn(f"m:{name}")
    for name in (
        "acc bar borderBox box d eqArr f func groupChr limLow limUpp m nary "
        "oMath oMathPara phant r rad sPre sSub sSubSup sSup"
    ).split()
)
#: Paragraph-level structures that can hide visible text but stay outside the
#: supported extraction scope; each maps to one stable LIMITED warning token.
_STRUCTURE_WARNINGS: tuple[tuple[str, str], ...] = (
    (_ALTERNATE, _BLOCK_WARNINGS[_ALTERNATE]),
    (qn("w:ruby"), "ruby-content-excluded"),
    (qn("w:pgNum"), "generated-text-excluded"),
    (qn("w:dayLong"), "generated-text-excluded"),
    (qn("w:dayShort"), "generated-text-excluded"),
    (qn("w:monthLong"), "generated-text-excluded"),
    (qn("w:monthShort"), "generated-text-excluded"),
    (qn("w:yearLong"), "generated-text-excluded"),
    (qn("w:yearShort"), "generated-text-excluded"),
    (qn("w:sym"), "symbol-excluded"),
    (qn("w:drawing"), "drawing-content-excluded"),
    (qn("w:pict"), "drawing-content-excluded"),
    (qn("w:contentPart"), _BLOCK_WARNINGS[qn("w:contentPart")]),
    (qn("w:fldChar"), "field-code-content-excluded"),
    (qn("w:instrText"), "field-code-content-excluded"),
    # Keep the omission boundary even when the enclosing deletion is missing.
    (qn("w:delText"), "tracked-revisions-unsupported"),
    (qn("w:delInstrText"), "tracked-revisions-unsupported"),
    (qn("w:fldSimple"), "field-code-content-excluded"),
    (qn("w:footnoteReference"), "footnote-or-endnote-content-excluded"),
    (qn("w:endnoteReference"), "footnote-or-endnote-content-excluded"),
    (qn("w:subDoc"), "subdocument-content-excluded"),
    (qn("w:customXml"), _BLOCK_WARNINGS[qn("w:customXml")]),
    (qn("w:object"), "embedded-object-excluded"),
    (qn("w:smartTag"), "smart-tag-content-excluded"),
)
_INLINE_EXCLUSIONS = {
    *_REVISION_TAGS,
    *_MATH_CONTENT,
    qn("w:sdt"),
    *(tag for tag, _ in _STRUCTURE_WARNINGS),
}
_REVISION_PROPERTIES = {
    qn("w:numberingChange"),
    qn("w:rPrChange"),
    qn("w:pPrChange"),
    qn("w:sectPrChange"),
    qn("w:tblPrChange"),
    qn("w:tblGridChange"),
    qn("w:tblPrExChange"),
    qn("w:trPrChange"),
    qn("w:tcPrChange"),
}
_CELL_REVISION_TAGS = {qn("w:cellDel"), qn("w:cellIns"), qn("w:cellMerge")}
_SKIPPED_REGION_MARKERS = {
    *_INLINE_EXCLUSIONS,
    *_REVISION_PROPERTIES,
    *_CELL_REVISION_TAGS,
    qn("w:altChunk"),
    qn("w:noBreakHyphen"),
}
#: Known library-level failures of the package-open phase. lxml ships no type
#: stubs (see the type-ignore on its import); only XMLSyntaxError is used.
_OPEN_ERRORS: tuple[type[BaseException], ...] = (
    zipfile.BadZipFile,
    KeyError,
    PackageNotFoundError,
    InvalidXmlError,
    OxmlInvalidXmlError,
    etree.XMLSyntaxError,
)


class DocxReadError(Exception):
    """A .docx file could not be read into a document snapshot.

    ``reason`` is a stable token — "file-access-error" (the file could not be
    read), "invalid-or-unreadable-document" (known bad/unsupported package
    content, including the OLE container of password-protected documents) or
    "unexpected-parser-error" (an implementation bug still fails explicitly
    instead of crashing the caller); ``detail`` carries the diagnostic.
    """

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class _InvalidStrike:
    """Sentinel for ``w:strike`` values outside the ST_OnOff vocabulary."""


_INVALID_STRIKE = _InvalidStrike()
type _StyleEntry = tuple[bool | None | _InvalidStrike, str | None]
type _RunProperty = tuple[bool | None | _InvalidStrike, str, str]


class _AmbiguousFormatting(Exception):
    """The possible property declarations do not agree."""


def _alternate_members(alternate: Any) -> Iterator[Any]:
    """Inspect the same markup level across branches, including nested alternatives."""
    for branch in alternate.iterchildren(_MC + "Choice", _MC + "Fallback"):
        for child in branch:
            if child.tag in (etree.Comment, etree.ProcessingInstruction):
                continue  # XML metadata contributes no Word content.
            if child.tag == _ALTERNATE:
                yield from _alternate_members(child)
            else:
                yield child


def _has_current_alternatives(properties: Any) -> bool:
    """Include nested layout choices, excluding prior property snapshots."""
    return any(
        not any(a.tag in _REVISION_PROPERTIES for a in alternate.iterancestors())
        for alternate in properties.iter(_ALTERNATE)
    )


def _style_id(element: Any) -> str:
    return str(element.get(qn("w:val"), ""))


def _paragraph_defaults(parent: Any) -> list[Any]:
    """Last enabled default in each possible branch (ISO 29500-1 §17.7.4.17).

    An omitted type means paragraph. Keep the declaration itself since styleId
    is optional. None means a branch leaves the preceding default in force.
    """
    defaults: list[Any] = [None]
    for child in parent.iterchildren(qn("w:style"), _ALTERNATE):
        if child.tag == _ALTERNATE:
            options = [
                style
                for branch in child.iterchildren(_MC + "Choice", _MC + "Fallback")
                for style in _paragraph_defaults(branch)
            ]
            if None not in options and child.find(_MC + "Fallback") is not None:
                defaults.clear()
            defaults.extend(style for style in options if style is not None)
        elif child.get(qn("w:type"), "paragraph") == "paragraph":
            marker = child.get(qn("w:default"), "0")
            if marker in _ON:
                defaults = [child]
            elif marker not in _OFF:
                # A malformed marker might select this style or leave the prior one.
                defaults.append(child)
    return defaults


def _parse_on_off_element(element: Any) -> bool | _InvalidStrike:
    """Compare ST_OnOff values by meaning, including bare elements."""
    val = element.get(qn("w:val"))
    if val is None:
        return True  # a bare element means on
    if val in _ON:
        return True
    if val in _OFF:
        return False
    return _INVALID_STRIKE


class _StyleResolver:
    """Style-table lookups for effective-strike chain resolution."""

    def __init__(self, doc: Any, warnings: list[str]) -> None:
        styles_element = doc.styles.element
        self.styles = styles_element
        self.warnings = warnings
        self.default_styles = _paragraph_defaults(styles_element)
        self.style_map: dict[str, Any] = {}
        self.duplicate_ids: set[str] = set()
        self.wrapped_ids: set[str] = set()
        self.wrapped_doc_defaults = False
        self._index_styles(styles_element)
        self._inherited: dict[
            tuple[str, str | None, str], tuple[_RunProperty | None, tuple[str, ...]]
        ] = {}

    def _index_styles(self, parent: Any) -> set[str]:
        """Only declarations that can coexist can have duplicate identifiers."""
        seen: set[str] = set()
        for child in parent.iterchildren(qn("w:style"), qn("w:docDefaults"), _ALTERNATE):
            if child.tag == _ALTERNATE:
                ids = {
                    style_id
                    for branch in child.iterchildren(_MC + "Choice", _MC + "Fallback")
                    for style_id in self._index_styles(branch)
                }
                self.wrapped_ids.update(ids)
            elif child.tag == qn("w:docDefaults"):
                if parent.tag != qn("w:styles"):
                    self.wrapped_doc_defaults = True
                continue
            elif style_id := child.get(qn("w:styleId")):
                self.style_map[style_id] = child
                ids = {style_id}
            else:
                continue
            self.duplicate_ids.update(seen & ids)
            seen.update(ids)
        return seen

    def property_value[T](
        self, parent: Any, path: tuple[str, ...], decode: Callable[[Any], T]
    ) -> T | None:
        """Follow only the current property path, never prior revision snapshots.

        A consumer may select any supported Choice or use the fallback. Accept
        an explicit setting only when every branch declares the same value.
        Absence throughout still permits the next layer of inheritance.
        """
        # Only the consulted style or defaults affect coverage. Include
        # paragraph metadata outside the run property path, but never use
        # historical declarations to resolve current formatting.
        if parent.tag in (qn("w:style"), qn("w:docDefaults")):
            if next(parent.iter(*_REVISION_PROPERTIES, *_REVISION_TAGS), None) is not None:
                self.warnings.append("tracked-revisions-unsupported")
            if _has_current_alternatives(parent):
                self.warnings.append(_BLOCK_WARNINGS[_ALTERNATE])
        value = None
        for child in parent.iterchildren(path[0], _ALTERNATE):
            if child.tag == _ALTERNATE:
                values = {
                    self.property_value(branch, path, decode)
                    for branch in child.iterchildren(_MC + "Choice", _MC + "Fallback")
                }
                if child.find(_MC + "Fallback") is None:
                    values.add(None)
                # Skip unrelated definitions in the styles registry. Within a
                # used style, warn even if the alternatives affect only bold etc.
                if values == {None} and parent.tag in (
                    qn("w:styles"),
                    _MC + "Choice",
                    _MC + "Fallback",
                ):
                    continue
                self.warnings.append(_BLOCK_WARNINGS[_ALTERNATE])
                if len(values) > 1:
                    raise _AmbiguousFormatting
                current = next(iter(values), None)
            elif len(path) > 1:
                current = self.property_value(child, path[1:], decode)
            else:
                current = decode(child)
            if current is not None:
                if value is not None and current != value:
                    raise _AmbiguousFormatting
                value = current
        return value

    def _declaration(self, style: Any, tag: str) -> _StyleEntry:
        value = self.property_value(style, (qn("w:rPr"), tag), _parse_on_off_element)
        if value is not None:
            return value, None
        return None, self.property_value(style, (qn("w:basedOn"),), _style_id)

    def _style_entry(self, style_id: str, tag: str) -> _StyleEntry | None:
        """Resolve the requested style's declaration or the next style in the chain."""

        def read(style: Any) -> _StyleEntry | None:
            if style.get(qn("w:styleId")) != style_id:
                return None
            return self._declaration(style, tag)

        if style_id in self.duplicate_ids:
            self.warnings.append("ambiguous-style-definition")
        if style_id in self.wrapped_ids or style_id in self.duplicate_ids:
            return self.property_value(self.styles, (qn("w:style"),), read)
        style = self.style_map.get(style_id)
        return read(style) if style is not None else None

    def default_property(self, tag: str) -> tuple[bool | None | _InvalidStrike, str]:
        """Compare only the property still needed at the default paragraph layer."""
        declarations: set[_StyleEntry | None] = set()
        for style in self.default_styles:
            if style is None:
                declarations.add((None, None))
                continue
            if style.getparent().tag != qn("w:styles"):
                self.warnings.append(_BLOCK_WARNINGS[_ALTERNATE])
            if style.get(qn("w:default")) not in _ON:
                self.warnings.append("ambiguous-style-definition")
            style_id = style.get(qn("w:styleId"))
            if style_id in self.duplicate_ids:
                declarations.add(self._style_entry(style_id, tag))
            else:
                declarations.add(self._declaration(style, tag))
        if len(declarations) != 1 or (entry := declarations.pop()) is None:
            raise _AmbiguousFormatting
        value, based_on = entry
        if based_on is None:
            return value, ""
        value, reason = self.chain_property(based_on, tag)
        return value, "broken-style-chain" if reason == "orphan-style-reference" else reason

    def chain_property(self, style_id: str, tag: str) -> tuple[bool | None | _InvalidStrike, str]:
        """Walk a basedOn chain; returns (value, "") or (None, unknown_reason)."""
        visited: set[str] = set()
        while style_id not in visited:
            entry = self._style_entry(style_id, tag)
            if entry is None:
                return None, "broken-style-chain" if visited else "orphan-style-reference"
            visited.add(style_id)
            value, based_on = entry
            if based_on is None:
                return value, ""
            style_id = based_on
        return None, "style-chain-cycle"

    def inherited_property(
        self, tag: str, style_id: str | None = None, origin: str = "paragraph-style"
    ) -> _RunProperty:
        """Reuse only document-owned declarations, after direct overrides are checked."""
        key = tag, style_id, origin
        cached = self._inherited.get(key)
        if cached is None:
            start = len(self.warnings)
            try:
                result = self._read_inherited(tag, style_id, origin)
            except _AmbiguousFormatting:
                # Keep ambiguity distinct from an absent declaration. Never retain
                # an exception traceback and the XML nodes reachable through it.
                result = None
            self._inherited[key] = result, tuple(dict.fromkeys(self.warnings[start:]))
        else:
            result, warnings = cached
            # _collect_body detects a limited table by its new warnings, even
            # when a previous table or body paragraph used the same style.
            self.warnings.extend(warnings)
        if result is None:
            raise _AmbiguousFormatting
        return result

    def _read_inherited(self, tag: str, style_id: str | None, origin: str) -> _RunProperty:
        if style_id is not None:
            value, reason = self.chain_property(style_id, tag)
            return value, origin, reason
        value, reason = self.default_property(tag)
        if value is not None or reason:
            return value, origin, reason
        if self.wrapped_doc_defaults:
            self.warnings.append(_BLOCK_WARNINGS[_ALTERNATE])
        defaults = self.property_value(
            self.styles,
            (qn("w:docDefaults"), qn("w:rPrDefault"), qn("w:rPr"), tag),
            _parse_on_off_element,
        )
        return defaults, "doc-defaults" if defaults is not None else "default-off", ""


def _resolve_run_property(
    run: Run, paragraph: Paragraph, resolver: _StyleResolver, tag: str
) -> _RunProperty:
    direct = resolver.property_value(run._r, (qn("w:rPr"), tag), _parse_on_off_element)
    if direct is not None:
        return direct, "direct", ""

    def style_layers() -> Iterator[tuple[str, str]]:
        character = resolver.property_value(run._r, (qn("w:rPr"), qn("w:rStyle")), _style_id)
        if character is not None:
            yield character, "character-style"
        explicit = resolver.property_value(paragraph._p, (qn("w:pPr"), qn("w:pStyle")), _style_id)
        if explicit is not None:
            yield explicit, "paragraph-style"

    for style_id, origin in style_layers():
        result = resolver.inherited_property(tag, style_id, origin)
        value, _, reason = result
        if value is not None or reason:
            return result
    return resolver.inherited_property(tag)


def _resolve_strike(
    run: Run, paragraph: Paragraph, resolver: _StyleResolver
) -> tuple[bool | None, str, str, bool | None]:
    """Return effective strike, origin, uncertainty reason and double-strike state."""
    try:
        single, origin, reason = _resolve_run_property(run, paragraph, resolver, qn("w:strike"))
        double, double_origin, double_reason = _resolve_run_property(
            run, paragraph, resolver, qn("w:dstrike")
        )
    except _AmbiguousFormatting:
        return None, "ambiguous-formatting", "ambiguous-strike-formatting", None
    if isinstance(single, _InvalidStrike):
        reason = "invalid-strike-value"
    if reason:
        return None, origin, reason, double if isinstance(double, bool) else None
    if isinstance(double, _InvalidStrike):
        return None, double_origin, "invalid-double-strike-value", None
    if double_reason:
        return None, double_origin, double_reason, None
    if double is True and single is not True:
        return None, double_origin, "double-strike", double
    return single is True, origin, "", double


def _only_properties(alternate: Any, tag: str) -> bool:
    """A choice of property sets affects formatting without omitting any text."""
    return {child.tag for child in _alternate_members(alternate)} == {tag}


def _iter_paragraph_content(
    element: Any, paragraph: Paragraph, *, in_hyperlink: bool = False
) -> Iterator[tuple[Run, str] | None]:
    """Yield supported runs and boundaries where source content was skipped."""
    for child in element:
        if child.tag == qn("w:r"):
            # A run can itself contain a field boundary or excluded drawing.
            # Split it into visible pieces without changing formatting or text order.
            run = Run(child, paragraph)
            if not any(part.tag in _INLINE_EXCLUSIONS for part in child):
                yield run, run.text
                continue
            visible_parts: list[Any] = []
            for part in child:
                if part.tag in _INLINE_EXCLUSIONS:
                    if part.tag == _ALTERNATE and _only_properties(part, qn("w:rPr")):
                        continue
                    if visible_parts:
                        yield run, _run_fragment(run, visible_parts)
                        visible_parts = []
                    yield None
                elif part.tag != qn("w:rPr"):
                    visible_parts.append(part)
            if visible_parts:
                yield run, _run_fragment(run, visible_parts)
        elif child.tag == _ALTERNATE and _only_properties(child, qn("w:pPr")):
            continue
        elif child.tag in (qn("w:dir"), qn("w:bdo")):
            # Direction affects display. Keep logical source order and link ancestry.
            yield from _iter_paragraph_content(child, paragraph, in_hyperlink=in_hyperlink)
        elif child.tag == qn("w:hyperlink") and not in_hyperlink:
            yield from _iter_paragraph_content(child, paragraph, in_hyperlink=True)
        elif child.tag in _INLINE_EXCLUSIONS or child.tag == qn("w:hyperlink"):
            yield None


def _run_fragment(run: Run, parts: list[Any]) -> str:
    """Extract only visible text. Formatting always comes from the original run."""
    fragment = OxmlElement("w:r")
    fragment.extend(deepcopy(part) for part in parts)
    return Run(fragment, run._parent).text


def _block_id(
    part: Part, cell: TableCellCoordinates | None, ancestor_path: tuple[TableCellCoordinates, ...]
) -> str:
    cells = [*ancestor_path]
    if cell is not None:
        cells.append(cell)
    prefix = ">".join(f"t{c.table_index}r{c.row_index}c{c.column_index}" for c in cells)
    return f"{prefix + ':' if prefix else ''}{part}:p"


def _detect_paragraph_exclusions(p_el: Any, warnings: list[str]) -> None:
    """Warn about paragraph content that stays outside the supported scope."""
    if next(p_el.iter(*_REVISION_TAGS, *_REVISION_PROPERTIES), None) is not None:
        warnings.append("tracked-revisions-unsupported")
    if p_el.findall(f".//{qn('w:txbxContent')}"):
        warnings.append("textbox-content-excluded")
    if p_el.findall(f".//{qn('w:sdt')}"):
        warnings.append("content-control-content-excluded")
    if next(p_el.iter(*_MATH_CONTENT), None) is not None:
        warnings.append("math-content-excluded")
    for tag, token in _STRUCTURE_WARNINGS:
        if p_el.findall(f".//{tag}"):
            warnings.append(token)
    if p_el.findall(f".//{qn('w:hyperlink')}//{qn('w:hyperlink')}"):
        # Invalid OOXML: a hyperlink nested inside another hyperlink. Its runs
        # are invisible to every python-docx run accessor; exclude explicitly.
        warnings.append("nested-hyperlink-content-excluded")


def _collect_paragraph(
    document_id: str,
    paragraph: Paragraph,
    part: Part,
    cell: TableCellCoordinates | None,
    ancestor_path: tuple[TableCellCoordinates, ...],
    paragraph_index: int,
    resolver: _StyleResolver,
    blocks: list[DocumentBlock],
    warnings: list[str],
) -> None:
    p_el: Any = paragraph._p
    _detect_paragraph_exclusions(p_el, warnings)
    runs: list[TextRun] = []
    offset = 0
    gaps: set[int] = set()
    for fragment in _iter_paragraph_content(p_el, paragraph):
        if fragment is None:
            gaps.add(offset)
            continue
        run, text = fragment
        if not text:
            continue  # e.g. w:fldChar / w:instrText carrier runs carry no text
        strike, origin, reason, double = _resolve_strike(run, paragraph, resolver)
        runs.append(
            TextRun(
                text=text,
                start_offset=offset,
                end_offset=offset + len(text),
                effective_strike=strike,
                strike_origin=origin,
                strike_reason=reason,
                double_strike=double,
            )
        )
        offset += len(text)
    block_type = BlockType.PARAGRAPH if part == "body" else BlockType.TABLE_CELL_PARAGRAPH
    block_id = _block_id(part, cell, ancestor_path) + str(paragraph_index)
    location = DocumentLocation(
        document_id=document_id,
        block_id=block_id,
        block_type=block_type,
        part=part,
        paragraph_index=paragraph_index,
        cell=cell,
        ancestor_path=ancestor_path,
    )
    blocks.append(
        DocumentBlock(
            block_id=block_id,
            block_type=block_type,
            text="".join(run.text for run in runs),
            runs=tuple(runs),
            location=location,
            text_gaps=tuple(sorted(gaps)),
        )
    )


def _has_excluded_content(element: Any) -> bool:
    """Count visible nontext and revisions, but not layout or ordinary formatting."""
    return any(
        node.tag != qn("w:t") or any(text.strip() for text in node.xpath("text()"))
        for node in element.iter(qn("w:t"), *_SKIPPED_REGION_MARKERS)
    )


def _alternate_extent(sizes: set[int], fallback: int, warnings: list[str]) -> int:
    """Count matching alternatives once. Use only fallback coordinates on disagreement."""
    if len(sizes) > 1:
        warnings.append("ambiguous-alternate-grid")
        return fallback
    return next(iter(sizes), fallback)


@dataclass
class _GridProperties:
    extent: int  # Columns skipped before a row or occupied by a cell.
    revised: bool = False
    horizontal: str | None = None
    vertical: str | None = None
    # Even a continuation in a non-selected branch rules out independent evidence.
    continuation: bool = False


def _grid_properties(unit: Any, warnings: list[str]) -> _GridProperties:
    """Read only the current row/cell properties, including wrapped property lists."""
    row = unit.tag == qn("w:tr")
    container = qn("w:trPr") if row else qn("w:tcPr")
    extent_tag = qn("w:gridBefore") if row else qn("w:gridSpan")
    revision_tags = _REVISION_TAGS if row else _CELL_REVISION_TAGS
    default = 0 if row else 1

    def collect(node: Any, grid: _GridProperties, inside: bool) -> None:
        container_seen = False
        extent_seen = False
        for child in node:
            tag = child.tag
            if tag == container:
                if container_seen:
                    # Retain the first coordinates, but inspect every possible exclusion.
                    warnings.append("invalid-table-grid")
                    duplicate = _GridProperties(default)
                    collect(child, duplicate, True)
                    grid.revised |= duplicate.revised
                    grid.continuation |= duplicate.continuation
                else:
                    collect(child, grid, True)
                    container_seen = True
            elif tag == _ALTERNATE:
                warnings.append("alternate-content-excluded")
                options: list[_GridProperties] = []
                # An omitted property leaves the row or cell itself in place.
                fallback = grid
                for branch in child:
                    if branch.tag not in (_MC + "Choice", _MC + "Fallback"):
                        continue
                    option = replace(grid)
                    collect(branch, option, inside)
                    options.append(option)
                    if branch.tag == _MC + "Fallback":
                        fallback = option
                grid.extent = _alternate_extent(
                    {o.extent for o in options}, fallback.extent, warnings
                )
                merges = {(o.horizontal, o.vertical) for o in options}
                if len(merges) > 1:
                    warnings.append("ambiguous-merged-cell")
                    grid.horizontal, grid.vertical = fallback.horizontal, fallback.vertical
                elif merges:
                    grid.horizontal, grid.vertical = merges.pop()
                grid.revised |= any(o.revised for o in options)
                grid.continuation |= any(o.continuation for o in options)
            elif inside and tag in revision_tags:
                warnings.append("tracked-revisions-unsupported")
                grid.revised = True
            elif tag in _BLOCK_WARNINGS or tag == qn("w:sdtContent"):
                if tag in _BLOCK_WARNINGS:
                    warnings.append(_BLOCK_WARNINGS[tag])
                collect(child, grid, inside)
            elif inside and tag == extent_tag:
                if extent_seen:
                    # Keep the first direct coordinate for inspection only.
                    warnings.append("invalid-table-grid")
                    continue
                extent_seen = True
                # Python int() also accepts underscores and non-ASCII decimal digits.
                value = child.get(qn("w:val"), "")
                try:
                    width = int(value) if value.isascii() and "_" not in value else -1
                except ValueError:
                    width = -1
                if width < default:
                    warnings.append("invalid-table-grid")
                else:
                    grid.extent = width
            elif inside and not row and tag in (qn("w:hMerge"), qn("w:vMerge")):
                mode = child.get(qn("w:val"), "continue")
                grid.continuation |= mode != "restart"
                previous = grid.horizontal if tag == qn("w:hMerge") else grid.vertical
                if previous is not None or mode not in ("restart", "continue"):
                    warnings.append("ambiguous-merged-cell")
                elif tag == qn("w:hMerge"):
                    grid.horizontal = mode
                else:
                    grid.vertical = mode

    result = _GridProperties(default)
    collect(unit, result, False)
    return result


def _common_merge_prefix(
    options: list[list[_GridProperties]], width: int, warnings: list[str]
) -> list[_GridProperties]:
    """Keep agreed continuation columns even when hidden cell boundaries differ."""
    prefixes: set[int] = set()
    vertical: set[str | None] = set()
    for option in options:
        prefix = 0
        for grid in option:
            if grid.horizontal != "continue":
                break
            prefix += grid.extent
            vertical.add(grid.vertical)
        prefixes.add(prefix)

    if len(prefixes) > 1 or len(vertical) > 1:
        warnings.append("ambiguous-merged-cell")
    if len(prefixes) > 1 or not vertical:
        return [_GridProperties(width)]
    prefix = prefixes.pop()
    cells = [
        _GridProperties(
            prefix,
            horizontal="continue",
            vertical=vertical.pop() if len(vertical) == 1 else None,
            continuation=True,
        )
    ]
    if prefix < width:
        cells.append(_GridProperties(width - prefix))
    return cells


def _excluded_units(element: Any, unit: str, warnings: list[str]) -> list[_GridProperties]:
    """Keep same-level geometry, including hidden continuations, but no searchable cells."""
    if element.tag in _BLOCK_WARNINGS:
        warnings.append(_BLOCK_WARNINGS[element.tag])
    if element.tag == _ALTERNATE:
        options: list[list[_GridProperties]] = []
        fallback: list[_GridProperties] = []
        for branch in element:
            if branch.tag in (_MC + "Choice", _MC + "Fallback"):
                option = _excluded_units(branch, unit, warnings)
                options.append(option)
                if branch.tag == _MC + "Fallback":
                    fallback = option
        if not options or all(option == options[0] for option in options):
            return options[0] if options else []
        sizes = {sum(grid.extent for grid in option) for option in options}
        if len(sizes) > 1:
            warnings.append("ambiguous-alternate-grid")
            return fallback
        return fallback or _common_merge_prefix(options, sizes.pop(), warnings)

    units: list[_GridProperties] = []
    for child in element:
        if child.tag == unit:
            units.append(
                _grid_properties(child, warnings) if unit == qn("w:tc") else _GridProperties(1)
            )
        elif child.tag in _BLOCK_WARNINGS or child.tag == qn("w:sdtContent"):
            units.extend(_excluded_units(child, unit, warnings))
    return units


def _row_cells(row: Any, warnings: list[str]) -> Iterator[tuple[Any, _GridProperties]]:
    for child in row:
        if child.tag in _BLOCK_WARNINGS:
            for grid in _excluded_units(child, qn("w:tc"), warnings):
                yield None, grid
        elif child.tag == qn("w:tc"):
            yield child, _grid_properties(child, warnings)


def _row_masters(
    row: Any, column: int, vertical: set[tuple[int, int]], warnings: list[str]
) -> tuple[int, list[tuple[Any, int, int]]]:
    """Return full width, including skipped cells, and completed master spans."""
    cells: list[tuple[Any, int, _GridProperties]] = []
    master: _GridProperties | None = None
    for tc, grid in _row_cells(row, warnings):
        if grid.continuation and tc is not None and _has_excluded_content(tc):
            warnings.append("merged-cell-continuation-content-excluded")
        if grid.horizontal == "continue":
            if master is None or master.vertical != grid.vertical:
                warnings.append("ambiguous-merged-cell")
            if master is not None:
                master.extent += grid.extent
        else:
            master = grid if grid.horizontal == "restart" else None
            cells.append((tc, column, grid))
        column += grid.extent

    current: set[tuple[int, int]] = set()
    masters: list[tuple[Any, int, int]] = []
    for tc, start, grid in cells:
        if grid.vertical:
            position = (start, grid.extent)
            if grid.vertical == "continue" and position not in vertical:
                warnings.append("ambiguous-merged-cell")
            current.add(position)
        if tc is not None and not grid.revised and not grid.continuation:
            masters.append((tc, start, grid.extent))
    vertical.clear()
    vertical.update(current)
    return column, masters


def _uncertain_grid_width(warnings: list[str]) -> bool:
    """Formatting and omitted content do not by themselves change the grid."""
    return "ambiguous-alternate-grid" in warnings or "invalid-table-grid" in warnings


def _grid_widths(parent: Any, tag: str) -> tuple[int, ...] | None:
    """Return widths of current grids, or unit widths of their columns.

    Only same-level declarations contribute. An old grid inside tblGridChange
    cannot enlarge the current grid. Disagreement leaves the bound unknown.
    """
    widths: list[int] = []
    for child in parent.iterchildren(tag, _ALTERNATE):
        if child.tag == _ALTERNATE:
            options = {
                _grid_widths(branch, tag)
                for branch in child.iterchildren(_MC + "Choice", _MC + "Fallback")
            }
            if len(options) != 1 or (agreed := options.pop()) is None:
                return None
            widths.extend(agreed)
        elif tag == qn("w:tblGrid"):
            columns = _grid_widths(child, qn("w:gridCol"))
            if columns is None:
                return None
            widths.append(len(columns))
        else:
            widths.append(1)
    return tuple(widths)


def _unchanged_grid_revision(change: Any) -> bool:
    """Recognize one plain grid with a trailing, identical prior snapshot."""
    if change.tag != qn("w:tblGridChange") or len(change) != 1:
        return False
    current, prior = change.getparent(), change[0]
    if (
        current.tag != qn("w:tblGrid")
        or current.getparent().tag != qn("w:tbl")
        or current[-1] is not change
        or prior.tag != current.tag
        or prior.attrib != current.attrib
        or not len(prior)
        or len(current) != len(prior) + 1
        or any(text.strip(" \t\r\n") for text in current.itertext())
    ):
        return False
    # Match ordered declarations, including widths, without interpreting any
    # extensions, alternatives or further history as grid columns.
    return all(
        live.tag == old.tag == qn("w:gridCol")
        and len(live) == len(old) == 0
        and live.attrib == old.attrib
        for live, old in zip(current[:-1], prior, strict=True)
    )


def _collect_table(
    table: Table,
    ancestor_path: tuple[TableCellCoordinates, ...],
    table_index: int,
    resolver: _StyleResolver,
    document_id: str,
    blocks: list[DocumentBlock],
    warnings: list[str],
) -> None:
    """Traverse ``w:tc`` elements directly (``row.cells`` duplicates merged cells).

    Extract each merged cell at its master position. Sum grid spans across
    legacy horizontal groups. Hidden content in either type of continuation
    limits coverage and cannot contribute independent matches.

    Content controls (``w:sdt``) can also wrap an entire table row (Word
    repeating-section controls) or a single cell. They stay outside the
    supported scope like body/cell-level content controls and must raise the
    same explicit warning — their text never vanishes silently.
    """
    # Include alternatives in tblGrid, tblPr and tblPrEx, even in nested tables.
    # Property markup limits the containing table without introducing a text gap.
    if not ancestor_path and next(table._tbl.iter(_ALTERNATE), None) is not None:
        warnings.append("alternate-content-excluded")
    # A direct gridBefore larger than the known grid is ignored.
    # Grid spans may expand it. Do not clamp fallback or inferred coordinates.
    grids = _grid_widths(table._tbl, qn("w:tblGrid"))
    grid_bound: int | None = None
    if grids and len(grids) > 1:
        warnings.append("invalid-table-grid")
    elif grids:
        grid_bound = grids[0] or None
    row_index = 0
    vertical: set[tuple[int, int]] = set()
    for tbl_child in table._tbl:
        if tbl_child.tag in _BLOCK_WARNINGS:
            warning_count = len(warnings)
            skipped = _excluded_units(tbl_child, qn("w:tr"), warnings)
            # Even a zero-row fallback can hide a branch that expands the grid.
            if skipped or _uncertain_grid_width(warnings[warning_count:]):
                grid_bound = None
            if skipped:
                vertical.clear()
                row_index += len(skipped)
            continue
        if tbl_child.tag != qn("w:tr"):
            continue
        warning_count = len(warnings)
        row = _grid_properties(tbl_child, warnings)
        if row.revised or _uncertain_grid_width(warnings[warning_count:]):
            grid_bound = None
        if (
            grid_bound is not None
            and row.extent > grid_bound
            and tbl_child.find(f"{qn('w:trPr')}/{qn('w:gridBefore')}") is not None
        ):
            warnings.append("invalid-table-grid")
            row.extent = 0
        if row.revised:
            vertical.clear()
            row_index += 1
            continue
        warning_count = len(warnings)
        width, masters = _row_masters(tbl_child, row.extent, vertical, warnings)
        # A short fallback may conceal a wider branch in an earlier row.
        if grid_bound is not None and (
            width > grid_bound or _uncertain_grid_width(warnings[warning_count:])
        ):
            grid_bound = None
        for tc, column_cursor, grid_span in masters:
            cell = TableCellCoordinates(
                table_index=table_index,
                row_index=row_index,
                column_index=column_cursor,
                column_span=grid_span,
            )
            cell_parent = _Cell(tc, table)
            paragraph_index = 0
            nested_index = 0
            for child in tc:
                if child.tag == qn("w:p"):
                    _collect_paragraph(
                        document_id,
                        Paragraph(child, cell_parent),
                        "table-cell",
                        cell,
                        ancestor_path,
                        paragraph_index,
                        resolver,
                        blocks,
                        warnings,
                    )
                    paragraph_index += 1
                elif child.tag == qn("w:tbl"):
                    _collect_table(
                        Table(child, cell_parent),
                        (*ancestor_path, cell),
                        nested_index,
                        resolver,
                        document_id,
                        blocks,
                        warnings,
                    )
                    nested_index += 1
                elif child.tag in _BLOCK_WARNINGS:
                    warnings.append(_BLOCK_WARNINGS[child.tag])
        row_index += 1


def _collect_body(
    doc: Any,
    document_id: str,
    resolver: _StyleResolver,
    blocks: list[DocumentBlock],
    warnings: list[str],
) -> tuple[frozenset[int], frozenset[int]]:
    body_gaps: set[int] = set()
    body = doc.element.body
    # Run.text reads only w:t.text. Join character data after XML metadata
    # in the private parse tree, retaining all Word elements and boundaries.
    etree.strip_tags(body, etree.Comment, etree.ProcessingInstruction)
    if next(body.iter(qn("w:sectPrChange")), None) is not None:
        warnings.append("tracked-revisions-unsupported")
    if body.findall(f".//{qn('w:altChunk')}"):
        # w:altChunk imports external content at render time; it is never
        # extracted and must not allow a silent COMPLETE result.
        warnings.append("alt-chunk-content-excluded")
    paragraph_index = 0
    table_index = 0
    limited_tables: set[int] = set()
    for child in body:
        if child.tag == qn("w:p"):
            _collect_paragraph(
                document_id,
                Paragraph(child, doc._body),
                "body",
                None,
                (),
                paragraph_index,
                resolver,
                blocks,
                warnings,
            )
            paragraph_index += 1
        elif child.tag == qn("w:tbl"):
            # Scan the entire top-level table, including nested tables and
            # skipped continuations. Even identical grids limit document coverage.
            revisions = list(child.iter(*_REVISION_PROPERTIES))
            if revisions:
                warnings.append("tracked-revisions-unsupported")
            warning_count = len(warnings)
            _collect_table(
                Table(child, doc._body), (), table_index, resolver, document_id, blocks, warnings
            )
            if (
                len(warnings) > warning_count
                or any(not _unchanged_grid_revision(change) for change in revisions)
                or child.find(f".//{qn('w:altChunk')}") is not None
            ):
                limited_tables.add(table_index)
            table_index += 1
        elif child.tag in _BLOCK_WARNINGS:
            if child.tag != _ALTERNATE or not _only_properties(child, qn("w:sectPr")):
                body_gaps.add(len(blocks))
            warnings.append(_BLOCK_WARNINGS[child.tag])
        elif child.tag == qn("w:altChunk"):
            body_gaps.add(len(blocks))
    return frozenset(limited_tables), frozenset(body_gaps)


def _section_children(parent: Any, *tags: str) -> Iterator[Any]:
    """Follow the current property path through same-level compatibility choices."""
    for child in parent.iterchildren(*tags, _ALTERNATE):
        if child.tag == _ALTERNATE:
            yield from (member for member in _alternate_members(child) if member.tag in tags)
        else:
            yield child


def _current_sections(container: Any) -> Iterator[Any]:
    """Find final and paragraph sections, without entering tables or prior revisions."""
    if container.tag == qn("w:body"):
        yield from _section_children(container, qn("w:sectPr"))
    for block in _section_children(container, qn("w:p"), qn("w:customXml"), qn("w:sdt")):
        if block.tag == qn("w:p"):
            for properties in _section_children(block, qn("w:pPr")):
                yield from _section_children(properties, qn("w:sectPr"))
        elif block.tag == qn("w:sdt"):
            for content in _section_children(block, qn("w:sdtContent")):
                yield from _current_sections(content)
        else:
            yield from _current_sections(block)


def _collect_header_footer_warnings(doc: Any, warnings: list[str]) -> None:
    """Check explicit references for all variants without creating linked parts."""
    header = qn("w:headerReference")
    footer = qn("w:footerReference")
    for section in _current_sections(doc.element.body):
        if _has_current_alternatives(section):
            warnings.append(_BLOCK_WARNINGS[_ALTERNATE])
        for ref in _section_children(section, header, footer):
            target = doc.part.related_parts.get(ref.get(qn("r:id")))
            # Only internal parts can be inspected. Never follow an external target.
            if not isinstance(target, (HeaderPart, FooterPart)) or _has_excluded_content(
                target.element
            ):
                side = "header" if ref.tag == header else "footer"
                warnings.append(f"{side}-content-not-checked")


def read_document(path: Path) -> Document:
    """Read a .docx file without modifying it; raise DocxReadError on failure."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise DocxReadError("file-access-error", f"{type(exc).__name__}: {exc}") from exc
    fingerprint = hashlib.sha256(data).hexdigest()
    document_id = f"sha256:{fingerprint}"
    try:
        package = open_docx_package(io.BytesIO(data))
    except _OPEN_ERRORS as exc:
        # BadZipFile also covers the OLE compound-file container Word produces
        # for password-protected documents (it is not a ZIP package).
        raise DocxReadError(
            "invalid-or-unreadable-document", f"{type(exc).__name__}: {exc}"[:200]
        ) from exc
    except Exception as exc:
        # Unexpected library failure at the open boundary: fail explicitly
        # instead of crashing the caller, under its own category.
        raise DocxReadError(
            "unexpected-parser-error", f"{type(exc).__name__}: {exc}"[:200]
        ) from exc
    try:
        warnings: list[str] = []
        blocks: list[DocumentBlock] = []
        resolver = _StyleResolver(package, warnings)
        limited_tables, body_gaps = _collect_body(package, document_id, resolver, blocks, warnings)
        _collect_header_footer_warnings(package, warnings)
    except Exception as exc:
        # Boundary guard: an implementation bug in collection must not crash
        # the UI, and it is not classified as an invalid document.
        raise DocxReadError(
            "unexpected-parser-error", f"{type(exc).__name__}: {exc}"[:200]
        ) from exc
    unique_warnings = sorted(set(warnings))
    coverage = Coverage.LIMITED if unique_warnings else Coverage.COMPLETE
    return Document(
        document_id=document_id,
        filename=path.name,
        content_fingerprint=fingerprint,
        blocks=tuple(blocks),
        coverage=coverage,
        warnings=tuple(unique_warnings),
        limited_table_indices=limited_tables,
        body_gaps=body_gaps,
    )
