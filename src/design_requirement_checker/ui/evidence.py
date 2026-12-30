"""Group immutable evidence once per result and browse it in bounded pages."""

from __future__ import annotations

import html

from design_requirement_checker.domain import (
    CheckResult,
    ComparisonState,
    DocumentLocation,
    MatchEvidence,
    MatchType,
    StrikeCoverage,
)
from design_requirement_checker.ui import style

_PAGE_SIZE = 12

MATCH_TYPE_LABELS = {
    MatchType.EXACT: "精确匹配",
    MatchType.NORMALIZED: "规范化匹配",
    MatchType.ALIAS: "别名匹配",
    MatchType.FUNCTION_NAME: "功能名称匹配",
    MatchType.EXPECTED_DESCRIPTION: "预期要求匹配",
    MatchType.TABLE_DESCRIPTION: "功能描述表格关联",
}


def cell_path_text(location: DocumentLocation) -> str:
    """One-based table-cell path of a location, without the paragraph index."""
    cells = [*location.ancestor_path]
    if location.cell is not None:
        cells.append(location.cell)
    return " › ".join(
        f"表{c.table_index + 1} · 行{c.row_index + 1} · 单元格{c.column_index + 1}" for c in cells
    )


def format_location(location: DocumentLocation) -> str:
    """Human-readable one-based location; domain coordinates are zero-based."""
    if location.part == "body":
        return f"正文 · 段{location.paragraph_index + 1}"
    return f"{cell_path_text(location)} · 段{location.paragraph_index + 1}"


def _evidence_location_groups(evidence: tuple[MatchEvidence, ...]) -> list[list[int]]:
    """Group overlapping source spans and hits within a linked description cell."""
    cell_anchors: dict[str, int] = {}
    for index, entry in enumerate(evidence):
        if entry.match_type is MatchType.TABLE_DESCRIPTION:
            cell_anchors[entry.block_id] = index
            for paragraph in entry.additional_cell_paragraphs:
                cell_anchors[paragraph.block_id] = index
    groups: dict[int, list[int]] = {}
    previous_block = ""
    group_start = 0
    group_end = 0
    for index, entry in enumerate(evidence):
        anchor = cell_anchors.get(entry.block_id)
        if anchor is None:
            start, end = entry.requirement_span
            if entry.block_id != previous_block or start >= group_end:
                previous_block, group_start, group_end = entry.block_id, index, end
            else:
                group_end = max(group_end, end)
            anchor = group_start
        groups.setdefault(anchor, []).append(index)
    return list(groups.values())


def occurrence_comparison(entry: MatchEvidence) -> str:
    if entry.comparison_state is ComparisonState.SAME:
        return "完整匹配"
    if entry.comparison_state is ComparisonState.DIFFERENT:
        return "描述有差异"
    if entry.comparison_blocker == "no-associated-requirement-content":
        return "描述不足"
    return "未比较描述"


_OCCURRENCE_STRIKE_LABELS = {
    StrikeCoverage.NONE: "有效",
    StrikeCoverage.FULL: "已划除",
    StrikeCoverage.PARTIAL: "部分划线",
    StrikeCoverage.UNKNOWN: "划线格式未知",
}


class EvidenceLocations:
    """Index display order without changing the absolute indices into the result."""

    def __init__(self, result: CheckResult) -> None:
        self.result = result
        evidence = result.evidence
        self.primary = next(
            (i for i, hit in enumerate(evidence) if hit.evidence_id == result.primary_evidence_id),
            0,
        )
        groups = _evidence_location_groups(evidence)
        representatives = [
            max(
                group,
                key=lambda i: (
                    evidence[i].match_type is MatchType.TABLE_DESCRIPTION,
                    evidence[i].comparison_state is ComparisonState.SAME,
                    evidence[i].comparison_state is ComparisonState.DIFFERENT,
                    evidence[i].match_type is not MatchType.EXPECTED_DESCRIPTION,
                ),
            )
            for group in groups
        ]
        locations: list[tuple[list[int], int]] = []
        locator_hits: list[tuple[list[int], int]] = []
        for group, index in zip(groups, representatives, strict=True):
            entry = evidence[index]
            if (
                entry.match_type is MatchType.EXPECTED_DESCRIPTION
                or entry.comparison_blocker == "function-table-locator"
            ):
                locator_hits.append((group, index))
            else:
                locations.append((group, index))
        entries = [evidence[i] for _, i in locations]
        totals = (
            ("完整匹配", sum(e.comparison_state is ComparisonState.SAME for e in entries)),
            ("描述有差异", sum(e.comparison_state is ComparisonState.DIFFERENT for e in entries)),
            ("已划除", sum(e.strike_coverage is StrikeCoverage.FULL for e in entries)),
        )
        if "function-summary-only" in result.review_reasons:
            count = sum(
                evidence[i].match_type is not MatchType.EXPECTED_DESCRIPTION
                for _, i in locator_hits
            )
            summary = [f"汇总表位置 {count} 处"]
        else:
            summary = [f"相关位置 {len(locations)} 处"]
        summary.extend(f"{label} {count} 处" for label, count in totals if count)
        if locator_hits and len(locations) >= _PAGE_SIZE:
            summary.append(f"另有 {len(locator_hits)} 处定位与候选")
        self.summary = " · ".join(summary)
        self.requirement_count = len(locations)
        self.rows = locations + locator_hits
        self.positions = [(0, 0)] * len(evidence)
        for row, (group, _) in enumerate(self.rows):
            for position, index in enumerate(group):
                self.positions[index] = row, position


def _navigation(scheme: str, label: str, page: int, total: int, selected: int) -> str:
    if total <= _PAGE_SIZE:
        return ""
    start = page * _PAGE_SIZE
    end = min(start + _PAGE_SIZE, total)
    last_page = (total - 1) // _PAGE_SIZE
    shown = str(end) if start + 1 == end else f"{start + 1}–{end}"
    links = [f"{label} {shown} / {total}"]
    if page > 1:
        links.append(f'<a href="{scheme}:0">首页</a>')
    if page:
        links.append(f'<a href="{scheme}:{page - 1}">上一页</a>')
    if page < last_page:
        links.append(f'<a href="{scheme}:{page + 1}">下一页</a>')
    if page + 1 < last_page:
        links.append(f'<a href="{scheme}:{last_page}">末页</a>')
    if selected // _PAGE_SIZE != page:
        links.append(f'<a href="{scheme}:{selected // _PAGE_SIZE}">返回所选</a>')
    return " · ".join(links)


class EvidencePage:
    """The current selection is independent of browsing either list of links."""

    def __init__(self, locations: EvidenceLocations) -> None:
        self.locations = locations
        self.expanded = False
        self._select(locations.primary)

    def _select(self, index: int) -> None:
        self.index = index
        row, position = self.locations.positions[index]
        self.page = row // _PAGE_SIZE
        self.hit_page = position // _PAGE_SIZE

    def follow(self, link: str) -> bool:
        """Apply a local link. Return whether the location table needs an edit."""
        row, _ = self.locations.positions[self.index]
        group, _ = self.locations.rows[row]
        if link == "evidence-details:toggle":
            if len(group) < 2 or self.page != row // _PAGE_SIZE:
                return False
            self.expanded = not self.expanded
            self._select(self.index)
            return True
        scheme, _, value = link.partition(":")
        if not value.isascii() or not value.isdecimal() or len(value) > 10:
            return False
        number = int(value)
        if scheme == "evidence-page":
            if number * _PAGE_SIZE >= len(self.locations.rows) or number == self.page:
                return False
            self.page = number
        elif scheme == "evidence-hit-page":
            if (
                not self.expanded
                or self.page != row // _PAGE_SIZE
                or number * _PAGE_SIZE >= len(group)
                or number == self.hit_page
            ):
                return False
            self.hit_page = number
        elif scheme in ("evidence", "evidence-location"):
            if number >= len(self.locations.positions):
                return False
            collapse = scheme == "evidence-location" and self.expanded
            if number == self.index and not collapse and self.page == row // _PAGE_SIZE:
                return False
            if collapse:
                self.expanded = False
            self._select(number)
        else:
            return False
        return True

    def _hits_html(self, group: list[int]) -> str:
        toggle = "收起本处命中记录" if self.expanded else f"展开本处 {len(group)} 条命中记录"
        details = f'<a href="evidence-details:toggle">{toggle}</a>'
        if not self.expanded:
            return details
        _, position = self.locations.positions[self.index]
        nav = _navigation("evidence-hit-page", "命中", self.hit_page, len(group), position)
        if nav:
            details += f"<br>{nav}"
        start = self.hit_page * _PAGE_SIZE
        links = []
        for n, i in enumerate(group[start : start + _PAGE_SIZE], start + 1):
            method = MATCH_TYPE_LABELS[self.locations.result.evidence[i].match_type]
            label = f"{n}. {method}"
            if i == self.index:
                label = f"<b>{label}</b>"
            links.append(f'<a href="evidence:{i}">{label}</a>')
        return details + "<br>" + " · ".join(links)

    def html(self) -> str:
        locations = self.locations
        evidence = locations.result.evidence
        selected_row, _ = locations.positions[self.index]
        start = self.page * _PAGE_SIZE
        nav = _navigation("evidence-page", "位置", self.page, len(locations.rows), selected_row)
        rows = ["<tr><th>位置</th><th>原文状态</th><th>本处比较</th></tr>"]
        page = locations.rows[start : start + _PAGE_SIZE]
        for row_index, (group, index) in enumerate(page, start):
            if row_index == max(start, locations.requirement_count):
                count = len(locations.rows) - locations.requirement_count
                rows.append(f'<tr><th colspan="3">定位与候选 {count} 处</th></tr>')
            entry = evidence[index]
            location = html.escape(format_location(entry.location))
            strike = _OCCURRENCE_STRIKE_LABELS[entry.strike_coverage]
            if entry.strike_coverage is StrikeCoverage.NONE:
                if entry.ambiguous or entry.match_type is MatchType.EXPECTED_DESCRIPTION:
                    strike = "待确认归属"
                elif entry.comparison_blocker == "function-table-locator":
                    strike = "仅用于定位"
            comparison = occurrence_comparison(entry)
            if entry.conflicting_parameters:
                values = html.escape("、".join(entry.conflicting_parameters))
                comparison += f"<br>参数不一致（{values}）"
            current = row_index == selected_row
            row_style = f' bgcolor="{style.CONTEXT_CURRENT}"' if current else ""
            rows.append(
                f"<tr{row_style}>"
                f'<td><a href="evidence-location:{index}">{location}</a></td>'
                f"<td>{strike}</td><td>{comparison}</td></tr>"
            )
            if current and len(group) > 1:
                rows.append(f'<tr><td colspan="3">{self._hits_html(group)}</td></tr>')
        return (
            (f"<p>{nav}</p>" if nav else "")
            + '<table width="100%" cellspacing="0" cellpadding="5" border="1">'
            + "".join(rows)
            + "</table>"
        )
