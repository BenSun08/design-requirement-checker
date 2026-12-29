"""Application-layer coordination tests (Task 2 import, Task 3 verification).

Expected behavior: import returns a domain Document snapshot or an explicit
ImportFailure — never an exception for bad input, never a silently empty
document — and never modifies the original file. Verification returns one
CheckResult per enabled item inside an outcome whose lifecycle distinguishes
completed, cancelled and failed runs (a cancelled run is never a completed
all-MISSING report).
"""

import hashlib

import fixture_factory as fixtures
import pytest

from design_requirement_checker.application import (
    ImportFailure,
    VerificationOutcome,
    VerificationState,
    import_document,
    verify_document,
)
from design_requirement_checker.domain import (
    BlockType,
    CheckItem,
    CheckResult,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    DocumentBlock,
    DocumentLocation,
    MatchType,
    Resolution,
    StrikeCoverage,
    TextRun,
)
from design_requirement_checker.matching import RULE_REVISION


class TestGNTableVerification:
    @staticmethod
    def _verify(
        path, expected_description: str = "采集ON信号，延时30min；停止驱动（D30）"
    ) -> CheckResult:  # type: ignore[no-untyped-def]
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description=expected_description,
        )
        (result,) = verify_document(document, (item,)).results
        return result

    @pytest.mark.parametrize(
        ("delay", "comparison"),
        [("30min", ComparisonState.SAME), ("15min", ComparisonState.DIFFERENT)],
    )
    def test_compares_full_description_in_own_section(self, tmp_path, delay, comparison) -> None:
        actual = f"采集ON信号，延时{delay}；停止驱动（D30）"
        path = fixtures.build_gn_requirements(tmp_path / "gn.docx", ((actual, False),))
        result = self._verify(path)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is comparison
        (evidence,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert evidence.block_id == "t0r1c2:table-cell:p0"
        assert evidence.raw_text == actual
        assert evidence.requirement_span == (0, len(actual))
        assert evidence.evidence_id == result.primary_evidence_id
        assert any(
            e.block_id == "t1r1c1:table-cell:p0" and e.match_type is MatchType.EXPECTED_DESCRIPTION
            for e in result.evidence
        )

    def test_missing_header_stops_at_next_gn_heading(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("延时15min", False),), description_header="说明"
        )
        result = self._verify(path)

        assert result.resolution is Resolution.UNRESOLVED
        assert result.status is None
        assert result.review_reasons == ("uncertain-function-table",)
        assert all(e.match_type is not MatchType.TABLE_DESCRIPTION for e in result.evidence)

    def test_struck_description_determines_status_with_active_heading(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(tmp_path / "gn.docx", (("延时30min", True),))
        result = self._verify(path)

        assert result.status is CheckStatus.STRUCK_OUT
        (evidence,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert evidence.strike_coverage is StrikeCoverage.FULL
        assert any(e.match_type is MatchType.FUNCTION_NAME for e in result.evidence)

    @pytest.mark.parametrize(
        ("delay", "comparison"),
        [("30min", ComparisonState.SAME), ("15min", ComparisonState.DIFFERENT)],
    )
    def test_complete_active_description_survives_struck_clause(
        self, tmp_path, delay, comparison
    ) -> None:
        leading = f"采集ON信号，延时{delay}；"
        old = "旧说明：等待45min再重试；"
        trailing = "停止驱动（D30）"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx", ((leading, False), (old, True), (trailing, False))
        )
        result = self._verify(path)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is comparison
        assert result.review_reasons == ("partial-strike-active-description",)
        (evidence,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert evidence.strike_coverage is StrikeCoverage.PARTIAL
        assert evidence.raw_text == leading + old + trailing
        assert evidence.active_description_spans == (
            (0, len(leading)),
            (len(leading + old), len(leading + old + trailing)),
        )

    @pytest.mark.parametrize("separator", ["；", "，"])
    def test_exact_description_survives_an_inline_struck_replacement(
        self, tmp_path, separator
    ) -> None:
        leading = f"收到启用信号后延时30min{separator}"
        old = "控制期间持续供电"
        current = "控制期间允许待机"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx", ((leading, False), (old, True), (current, False))
        )
        result = self._verify(path, leading + current)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
        assert result.review_reasons == ("partial-strike-active-description",)
        (evidence,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert evidence.raw_text == leading + old + current
        assert evidence.description_source_text == leading + current
        assert evidence.active_description_spans == (
            (0, len(leading)),
            (len(leading + old), len(leading + old + current)),
        )

    def test_inline_replacement_keeps_separately_struck_whitespace(self, tmp_path) -> None:
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (
                ("收到启用信号；", False),
                ("控制期间持续供电", True),
                (" ", False),
                (" ", True),
                ("控制期间允许待机", False),
            ),
        )
        result = self._verify(path, "收到启用信号； 控制期间允许待机")

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME

    @pytest.mark.parametrize(
        "runs",
        [
            (("采集", False), ("未", True), ("ON信号，延时30min；停止驱动（D30）", False)),
            (("未", True), ("采集ON信号，延时30min；停止驱动（D30）", False)),
            (("采集ON信号，延时3", False), (".", True), ("0min；停止驱动（D30）", False)),
            (("采集ON信号，延时", False), ("30min", True), ("；停止驱动（D30）", False)),
            (("采集ON信号，延时30min；停止驱动（", False), ("D30", True), ("）", False)),
            (
                ("采集ON信号，延时30min；", False),
                ("旧说明；", True),
                ("停止驱动（D31）", False),
            ),
        ],
    )
    def test_partial_strike_remains_unresolved_if_description_cannot_be_established(
        self, tmp_path, runs
    ) -> None:
        result = self._verify(fixtures.build_gn_description_runs(tmp_path / "gn.docx", runs))

        assert result.status is None
        assert result.resolution is Resolution.UNRESOLVED
        assert result.comparison_state is ComparisonState.NOT_COMPARED
        assert result.review_reasons == ("partial-strike",)

    def test_struck_whitespace_preserves_the_original_separator(self, tmp_path) -> None:
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("采集ON信号，延时30", False), (" ", True), ("min；停止驱动（D30）", False)),
        )
        expected = "采集ON信号，延时30 min；停止驱动（D30）"
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
        (evidence,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert evidence.description_source_text == expected
        assert evidence.strike_coverage is StrikeCoverage.PARTIAL

    def test_partial_strike_without_baseline_description_stays_unresolved(self, tmp_path) -> None:
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧说明；", True), ("采集ON信号，延时30min；停止驱动（D30）", False)),
        )
        result = self._verify(path, "")
        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("partial-strike",)

    @pytest.mark.parametrize(("struck", "number"), [("３．", "0"), ("3.", "０")])
    def test_mixed_width_decimal_point_does_not_split_a_quantity(
        self, tmp_path, struck, number
    ) -> None:
        active = f"{number}min；停止驱动"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx", ((struck, True), (active, False))
        )
        result = self._verify(path, active)

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("partial-strike",)

    def test_surviving_parameters_still_conflict_with_other_active_rows(self, tmp_path) -> None:
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧说明：延时15min；", True), ("采集ON信号，延时30min；停止驱动（D30）", False)),
            (("采集ON信号，延时15min；停止驱动（D30）", False),),
        )
        result = self._verify(path)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert "conflicting-key-parameters" in result.review_reasons

    def test_swapped_parameter_values_in_active_clauses_are_a_conflict(self, tmp_path) -> None:
        expected = "启动延时30min；关机延时15min"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧说明；", True), (expected, False)),
            (("启动延时15min；关机延时30min", False),),
        )
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert result.resolution is Resolution.RESOLVED
        assert "conflicting-key-parameters" in result.review_reasons
        first, second = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert first.conflicting_parameters == ("30min", "15min")
        assert second.conflicting_parameters == ("15min", "30min")

    def test_partial_description_cannot_restore_a_struck_heading_identity(self, tmp_path) -> None:
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧说明；", True), ("采集ON信号，延时30min；停止驱动（D30）", False)),
            heading_struck=True,
            row_name="无标识",
        )
        result = self._verify(path)

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("partial-strike",)

    def test_conflicting_table_rows_are_both_retained(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("延时30min", True), ("延时15min", False))
        )
        result = self._verify(path)

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("active-and-struck-coexist",)
        table_evidence = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert [e.strike_coverage for e in table_evidence] == [
            StrikeCoverage.FULL,
            StrikeCoverage.NONE,
        ]

    @pytest.mark.parametrize(
        ("delay", "comparison"),
        [("30min", ComparisonState.SAME), ("15min", ComparisonState.DIFFERENT)],
    )
    def test_complete_active_row_can_coexist_with_a_fully_struck_row(
        self, tmp_path, delay, comparison
    ) -> None:
        actual = f"采集ON信号，延时{delay}；停止驱动（D30）"
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("旧条款，延时60min", True), (actual, False))
        )
        result = self._verify(path)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is comparison
        assert result.review_reasons == ("struck-rows-with-active-description",)
        struck, active = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert struck.strike_coverage is StrikeCoverage.FULL
        assert active.description_source_text == actual
        assert result.primary_evidence_id == active.evidence_id

    def test_fully_struck_row_does_not_hide_conflicting_active_rows(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx",
            (
                ("旧条款，延时60min", True),
                ("采集ON信号，延时30min；停止驱动（D30）", False),
                ("采集ON信号，延时15min；停止驱动（D30）", False),
            ),
        )
        result = self._verify(path)

        assert result.resolution is Resolution.RESOLVED
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert "conflicting-key-parameters" in result.review_reasons

    def test_complete_match_with_struck_and_different_live_rows(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx",
            (
                ("旧条款，延时60min", True),
                ("采集ON信号，延时30min；停止驱动（D30）", False),
                ("采集ON信号，延时30min；停止驱动（D31）", False),
            ),
        )
        result = self._verify(path)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert result.review_reasons == ("struck-with-active-description",)

    def test_complete_match_with_struck_and_different_live_rows_across_tables(
        self, tmp_path
    ) -> None:
        expected = "延时30min后允许输出"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧条款", True),),
            ((expected, False),),
            next_section_rows=((("延时30min后禁止输出", False),),),
        )
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert result.review_reasons == ("struck-with-active-description",)

    def test_complete_active_cell_and_fully_struck_cell_in_different_tables(self, tmp_path) -> None:
        expected = "延时30min后允许输出"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("延时15min后允许输出", True),),
            next_section_rows=(((expected, False),),),
        )
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
        assert result.review_reasons == ("struck-with-active-description",)
        struck, active = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert struck.strike_coverage is StrikeCoverage.FULL
        assert struck.comparison_state is ComparisonState.NOT_COMPARED
        assert active.comparison_state is ComparisonState.SAME
        assert result.primary_evidence_id == active.evidence_id

    def test_different_conditions_do_not_create_a_parameter_conflict(self, tmp_path) -> None:
        expected = "点火后延时2s"
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("休眠后延时3s", False), (expected, False))
        )
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert "conflicting-key-parameters" not in result.review_reasons
        other, same = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert other.comparison_state is ComparisonState.DIFFERENT
        assert same.comparison_state is ComparisonState.SAME
        assert result.primary_evidence_id == same.evidence_id

    def test_struck_row_exception_requires_a_live_heading_identity(self, tmp_path) -> None:
        expected = "延时30min后允许输出"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("旧条款", True),),
            ((expected, False),),
            heading_struck=True,
            row_name="无标识",
        )
        result = self._verify(path, expected)

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("active-and-struck-coexist",)

    def test_struck_row_exception_requires_more_than_a_bare_identity(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("延时30min后关闭输出", True), ("票机延时", False))
        )
        result = self._verify(path, "票机延时")

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("active-and-struck-coexist",)

    @pytest.mark.parametrize(
        ("separator", "expected_signal", "comparison"),
        [
            ("\n", "D13", ComparisonState.SAME),
            (" ", "D13", ComparisonState.SAME),
            ("\n", "D14", ComparisonState.DIFFERENT),
            ("", "D13", ComparisonState.DIFFERENT),
        ],
    )
    def test_compares_all_paragraphs_in_one_description_cell(
        self, tmp_path, separator, expected_signal, comparison
    ) -> None:
        clauses = (
            "1. 采集伸出开关（D7）有效，发送按下信号；",
            "2. 采集伸出开关（D7）无效，发送未按下信号；",
            "3. 采集收回开关（D13）有效，发送按下信号；",
            "4. 采集收回开关（D13）无效，发送未按下信号。",
        )
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx",
            ((clauses[0], False),),
            extra_paragraphs=(
                (clauses[1], False),
                ("", False),
                (clauses[2], False),
                (clauses[3], False),
            ),
        )
        expected = separator.join(clauses).replace("D13", expected_signal)
        result = self._verify(path, expected)

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is comparison
        (cell,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert result.primary_evidence_id == cell.evidence_id
        assert cell.description_source_text == "\n".join((*clauses[:2], "", *clauses[2:]))
        assert cell.raw_text == clauses[0]
        assert cell.requirement_span == (0, len(clauses[0]))
        assert [block.block_id for block in cell.additional_cell_paragraphs] == [
            "t0r1c2:table-cell:p1",
            "t0r1c2:table-cell:p2",
            "t0r1c2:table-cell:p3",
            "t0r1c2:table-cell:p4",
        ]

    @pytest.mark.parametrize(
        ("first_struck", "second_struck", "coverage", "status", "reasons"),
        [
            (True, True, StrikeCoverage.FULL, CheckStatus.STRUCK_OUT, ()),
            (True, False, StrikeCoverage.PARTIAL, None, ("partial-strike",)),
            (False, None, StrikeCoverage.UNKNOWN, None, ("unknown-strike-formatting",)),
        ],
    )
    def test_multi_paragraph_cell_retains_strike_evidence(
        self, tmp_path, first_struck, second_struck, coverage, status, reasons
    ) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx",
            (("延时30min；", first_struck),),
            extra_paragraphs=(("停止驱动D30", second_struck),),
        )
        result = self._verify(path)

        assert result.status is status
        assert result.review_reasons == reasons
        assert result.comparison_state is ComparisonState.NOT_COMPARED
        (cell,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert cell.strike_coverage is coverage
        assert cell.description_source_text == "延时30min；\n停止驱动D30"
        (second,) = cell.additional_cell_paragraphs
        assert second.runs[0].effective_strike is second_struck

    def test_description_never_joins_cells_in_separate_rows(self, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", (("延时30min；", False), ("停止驱动D30", False))
        )
        result = self._verify(path, "延时30min；\n停止驱动D30")

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert [
            evidence.description_source_text
            for evidence in result.evidence
            if evidence.match_type is MatchType.TABLE_DESCRIPTION
        ] == ["延时30min；", "停止驱动D30"]

    def test_grid_before_does_not_move_the_description_to_the_remarks(self, tmp_path) -> None:
        result = self._verify(
            fixtures.build_gn_grid_table(tmp_path / "gn.docx", "leading-omission")
        )

        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
        (description,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert description.block_id == "t0r1c1:table-cell:p0"
        assert description.raw_text == "采集ON信号，延时30min；停止驱动（D30）"

    @pytest.mark.parametrize("layout", ["excluded-cell", "custom-cell", "merged-header"])
    def test_ambiguous_description_grid_requires_review(self, tmp_path, layout) -> None:
        result = self._verify(fixtures.build_gn_grid_table(tmp_path / "gn.docx", layout))

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("uncertain-function-table",)
        assert all(e.match_type is not MatchType.TABLE_DESCRIPTION for e in result.evidence)
        (candidate,) = [
            e for e in result.evidence if e.match_type is MatchType.EXPECTED_DESCRIPTION
        ]
        assert candidate.block_id == "t0r1c1:table-cell:p0"

    def test_uncertain_description_location_does_not_report_a_local_match(self, tmp_path) -> None:
        result = self._verify(
            fixtures.build_gn_grid_table(tmp_path / "gn.docx", "nested-description")
        )

        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("uncertain-function-table",)
        (candidate,) = [e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION]
        assert candidate.comparison_state is ComparisonState.NOT_COMPARED
        assert candidate.comparison_blocker == "uncertain-function-table"


def _sha256(path) -> str:  # type: ignore[no-untyped-def]
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestImportDocument:
    def test_success_returns_domain_document(self, tmp_path) -> None:
        path = fixtures.build_normal(tmp_path / "normal.docx")
        outcome = import_document(path)
        assert isinstance(outcome, Document)
        assert outcome.filename == "normal.docx"
        assert outcome.coverage is Coverage.COMPLETE
        assert len(outcome.blocks) == 5

    def test_limited_document_carries_warnings(self, tmp_path) -> None:
        path = fixtures.build_excluded_parts(tmp_path / "excluded.docx")
        outcome = import_document(path)
        assert isinstance(outcome, Document)
        assert outcome.coverage is Coverage.LIMITED
        assert outcome.warnings

    def test_malformed_file_returns_explicit_failure(self, tmp_path) -> None:
        path = fixtures.build_malformed(tmp_path / "malformed.docx")
        outcome = import_document(path)
        assert isinstance(outcome, ImportFailure)
        assert outcome.filename == "malformed.docx"
        assert outcome.reason == "invalid-or-unreadable-document"
        assert outcome.detail

    def test_ole_container_returns_explicit_failure(self, tmp_path) -> None:
        # Password-protected Word documents arrive in an OLE compound-file
        # container; the import must fail explicitly, not open as empty.
        path = fixtures.build_ole_container(tmp_path / "protected.docx")
        outcome = import_document(path)
        assert isinstance(outcome, ImportFailure)
        assert outcome.filename == "protected.docx"
        assert outcome.reason == "invalid-or-unreadable-document"

    def test_missing_file_returns_access_failure(self, tmp_path) -> None:
        outcome = import_document(tmp_path / "does-not-exist.docx")
        assert isinstance(outcome, ImportFailure)
        assert outcome.reason == "file-access-error"
        assert outcome.filename == "does-not-exist.docx"

    def test_string_path_is_accepted(self, tmp_path) -> None:
        path = fixtures.build_normal(tmp_path / "normal.docx")
        outcome = import_document(str(path))
        assert isinstance(outcome, Document)

    def test_import_does_not_modify_the_original_file(self, tmp_path) -> None:
        path = fixtures.build_strike_matrix(tmp_path / "strike.docx")
        before = _sha256(path)
        import_document(path)
        assert _sha256(path) == before

    def test_repeated_import_yields_the_same_identity(self, tmp_path) -> None:
        path = fixtures.build_table(tmp_path / "table.docx")
        first = import_document(path)
        second = import_document(path)
        assert isinstance(first, Document)
        assert isinstance(second, Document)
        assert first.document_id == second.document_id
        assert first.content_fingerprint == second.content_fingerprint


def _run(text: str, strike: bool | None = False) -> TextRun:
    return TextRun(
        text=text,
        start_offset=0,
        end_offset=len(text),
        effective_strike=strike,
        strike_origin="run-direct" if strike is not None else "default-off",
        strike_reason="" if strike is not None else "test-unknown-formatting",
    )


def _block(block_id: str, text: str, strike: bool | None = False) -> DocumentBlock:
    location = DocumentLocation(
        document_id="doc-app",
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        part="body",
        paragraph_index=int(block_id.removeprefix("body:p")),
    )
    return DocumentBlock(
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        text=text,
        runs=(_run(text, strike),),
        location=location,
    )


def _document(*blocks: DocumentBlock) -> Document:
    return Document(
        document_id="doc-app",
        filename="app.docx",
        content_fingerprint="app-fingerprint",
        blocks=blocks,
        coverage=Coverage.COMPLETE,
    )


def _item(item_id: str, phrase: str, *, enabled: bool = True) -> CheckItem:
    return CheckItem(
        item_id=item_id,
        code=item_id.upper(),
        name=f"name-{item_id}",
        detection_phrase=phrase,
        aliases=(),
        enabled=enabled,
    )


class TestVerifyDocument:
    def test_completed_run_has_one_result_per_enabled_item(self) -> None:
        document = _document(_block("body:p0", "2门控制增加开关门延时3s功能"))
        items = (
            _item("a", "2门控制增加开关门延时"),
            _item("b", "不存在的功能"),
            _item("c", "2门控制增加开关门延时", enabled=False),
        )
        outcome = verify_document(document, items)
        assert isinstance(outcome, VerificationOutcome)
        assert outcome.state is VerificationState.COMPLETED
        assert [r.check_item.item_id for r in outcome.results] == ["a", "b"]  # disabled excluded
        assert outcome.results[0].status is CheckStatus.CONFIGURED
        assert outcome.results[1].status is CheckStatus.MISSING
        assert all(r.rule_revision == RULE_REVISION for r in outcome.results)

    def test_outcome_carries_document_identity_and_coverage(self) -> None:
        document = _document(_block("body:p0", "内容"))
        outcome = verify_document(document, (_item("a", "功能"),))
        assert outcome.document_id == "doc-app"
        assert outcome.coverage is Coverage.COMPLETE
        assert outcome.coverage_warnings == ()

    def test_limited_document_still_produces_results(self) -> None:
        document = Document(
            document_id="doc-app",
            filename="app.docx",
            content_fingerprint="app-fingerprint",
            blocks=(_block("body:p0", "2门控制增加开关门延时3s功能"),),
            coverage=Coverage.LIMITED,
            warnings=("tracked-revisions-unsupported",),
        )
        outcome = verify_document(document, (_item("a", "2门控制增加开关门延时"),))
        assert outcome.state is VerificationState.COMPLETED
        assert outcome.coverage is Coverage.LIMITED
        assert outcome.coverage_warnings == ("tracked-revisions-unsupported",)
        assert outcome.results[0].status is CheckStatus.CONFIGURED

    def test_cancellation_is_not_a_completed_run(self) -> None:
        document = _document(
            _block("body:p0", "内容一"), _block("body:p1", "内容二"), _block("body:p2", "内容三")
        )
        calls = {"n": 0}

        def cancel_after_two() -> bool:
            calls["n"] += 1
            return calls["n"] > 2

        outcome = verify_document(document, (_item("a", "功能"),), cancel_check=cancel_after_two)
        assert outcome.state is VerificationState.CANCELLED
        assert outcome.results == ()  # never a partial completed result set

    def test_cancel_at_each_stage_prevents_the_next_operation_and_publication(self, monkeypatch):
        from design_requirement_checker import matching

        document = _document(_block("body:p0", "开门"), _block("body:p1", "无关"))
        items = (_item("a", "开门"), _item("b", "开门"))
        events = []

        def observe(name):
            stage = getattr(matching, name)

            def record(*args):
                events.append(name)
                return stage(*args)

            monkeypatch.setattr(matching, name, record)

        scan, associate = "_collect_candidates", "_associate_candidates"
        table, classify = "_associate_table_descriptions", "_classify"
        for name in (scan, associate, table, classify):
            observe(name)
        stages = [scan, scan, associate] * 2 + [table, classify] * 2
        for stop in range(len(stages) + 1):
            events.clear()
            checks = 0

            def cancel():
                nonlocal checks
                checks += 1
                return checks == stop + 1

            outcome = verify_document(document, items, cancel)
            assert outcome.state is VerificationState.CANCELLED
            assert outcome.results == ()
            assert events == stages[:stop]
            assert checks == stop + 1

    def test_cancelled_run_is_distinct_from_all_missing(self) -> None:
        document = _document(_block("body:p0", "无关内容"))
        completed = verify_document(document, (_item("a", "功能"),))
        assert completed.state is VerificationState.COMPLETED
        assert completed.results[0].resolution is Resolution.RESOLVED
        assert completed.results[0].status is CheckStatus.MISSING

        def cancel_now() -> bool:
            return True

        cancelled = verify_document(document, (_item("a", "功能"),), cancel_check=cancel_now)
        assert cancelled.state is VerificationState.CANCELLED
        assert cancelled.results == ()

    def test_repeated_verification_is_deterministic(self) -> None:
        document = _document(
            _block("body:p0", "2门控制增加开关门延时3s功能"),
            _block("body:p1", "2门控制增加开关门延时3s功能"),
        )
        items = (_item("a", "2门控制增加开关门延时"), _item("b", "不存在"))
        first = verify_document(document, items)
        second = verify_document(document, items)
        assert first == second

    def test_composition_with_real_ingestion(self, tmp_path) -> None:
        # Task 2 -> Task 3: synthetic DOCX -> read_document -> verify_document.
        path = fixtures.build_requirement_strike(tmp_path / "requirement-strike.docx")
        document = import_document(path)
        assert isinstance(document, Document)
        items = (
            CheckItem(
                item_id="a",
                code="A",
                name="A功能",
                detection_phrase="A功能增加延时",
                expected_description="A功能增加延时2s",
                aliases=(),
                enabled=True,
            ),
            CheckItem(
                item_id="b",
                code="B",
                name="B功能",
                detection_phrase="B功能增加延时",
                expected_description="B功能增加延时2s",
                aliases=(),
                enabled=True,
            ),
            CheckItem(
                item_id="c",
                code="C",
                name="C功能",
                detection_phrase="C功能增加延时",
                expected_description="C功能增加延时2s",
                aliases=(),
                enabled=True,
            ),
        )
        outcome = verify_document(document, items)
        assert outcome.state is VerificationState.COMPLETED
        by_id = {r.check_item.item_id: r for r in outcome.results}
        assert by_id["a"].status is CheckStatus.CONFIGURED
        assert by_id["a"].comparison_state is ComparisonState.DIFFERENT
        assert by_id["b"].resolution is Resolution.UNRESOLVED
        assert "partial-strike" in by_id["b"].review_reasons
        assert by_id["c"].status is CheckStatus.STRUCK_OUT
        assert by_id["c"].comparison_reason == "evidence-struck"

    def test_empty_baseline_completes_with_no_results(self) -> None:
        document = _document(_block("body:p0", "内容"))
        outcome = verify_document(document, ())
        assert outcome.state is VerificationState.COMPLETED
        assert outcome.results == ()

    def test_outcome_rejects_results_without_completion(self) -> None:
        document = _document(_block("body:p0", "内容"))
        completed = verify_document(document, (_item("a", "功能"),))
        with pytest.raises(ValueError, match="completed"):
            VerificationOutcome(
                document_id="doc-app",
                coverage=Coverage.COMPLETE,
                coverage_warnings=(),
                state=VerificationState.CANCELLED,
                results=completed.results,
            )


# ---------------------------------------------------------------------------
# Task 5, T5.2 — Baseline cross-item validation
# ---------------------------------------------------------------------------


def _vitem(
    item_id: str,
    code: str,
    name: str,
    phrase: str,
    *,
    aliases: tuple = (),
    enabled: bool = True,
) -> CheckItem:
    from design_requirement_checker.domain import CheckItemAlias

    return CheckItem(
        item_id=item_id,
        code=code,
        name=name,
        detection_phrase=phrase,
        aliases=tuple(
            CheckItemAlias(alias_id=f"{item_id}-a{i}", text=t, notes="")
            for i, t in enumerate(aliases)
        ),
        enabled=enabled,
    )


class TestBaselineValidation:
    def test_unique_baseline_no_issues(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "功能A", "检测A"),
            _vitem("b", "B", "功能B", "检测B"),
        )
        result = validate_baseline(items)
        assert result.is_valid
        assert result.errors == ()
        assert result.warnings == ()

    def test_duplicate_code_error(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "DUP", "功能A", "检测A"),
            _vitem("b", "DUP", "功能B", "检测B"),
        )
        result = validate_baseline(items)
        assert not result.is_valid
        assert len(result.errors) == 1
        assert result.errors[0].kind == "duplicate-code"
        assert set(result.errors[0].item_ids) == {"a", "b"}

    def test_duplicate_name_warning(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "同名", "检测A"),
            _vitem("b", "B", "同名", "检测B"),
        )
        result = validate_baseline(items)
        assert result.is_valid  # warnings don't block
        names = [w.kind for w in result.warnings]
        assert "duplicate-name" in names

    def test_same_phrase_across_items_warning(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "功能A", "相同检测短语"),
            _vitem("b", "B", "功能B", "相同检测短语"),
        )
        result = validate_baseline(items)
        collision_kinds = [w.kind for w in result.warnings]
        assert "phrase-collision" in collision_kinds

    def test_alias_collides_with_other_detection_warning(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "功能A", "检测短语X"),
            _vitem("b", "B", "功能B", "检测短语B", aliases=("检测短语X",)),
        )
        result = validate_baseline(items)
        collision_kinds = [w.kind for w in result.warnings]
        assert "phrase-collision" in collision_kinds

    def test_substring_overlap_warning(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "功能A", "门控制延时"),
            _vitem("b", "B", "功能B", "2门控制增加门控制延时功能"),
        )
        result = validate_baseline(items)
        overlap_kinds = [w.kind for w in result.warnings]
        # Either phrase-collision (after normalize they overlap) or phrase-overlap.
        assert "phrase-overlap" in overlap_kinds or "phrase-collision" in overlap_kinds

    def test_normal_non_overlapping_phrases_no_warning(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "A", "功能A", "2门控制延时"),
            _vitem("b", "B", "功能B", "门锁状态反馈"),
        )
        result = validate_baseline(items)
        phrase_warnings = [
            w for w in result.warnings if w.kind in ("phrase-collision", "phrase-overlap")
        ]
        assert phrase_warnings == []

    def test_disabled_item_still_validated(self) -> None:
        """Disabled items are still part of the persisted baseline and must
        be validated for duplicate code / names / phrases."""
        from design_requirement_checker.application import validate_baseline

        items = (
            _vitem("a", "DUP", "功能A", "检测A", enabled=False),
            _vitem("b", "DUP", "功能B", "检测B", enabled=True),
        )
        result = validate_baseline(items)
        assert not result.is_valid
        assert len(result.errors) == 1
        assert result.errors[0].kind == "duplicate-code"

    def test_deterministic_stable_ordering(self) -> None:
        from design_requirement_checker.application import validate_baseline

        items_a = (
            _vitem("x", "SAME", "Z", "Z"),
            _vitem("y", "SAME", "Y", "Y"),
        )
        items_b = tuple(reversed(items_a))
        r1 = validate_baseline(items_a)
        r2 = validate_baseline(items_b)
        # Same errors/warnings regardless of input order.
        assert [(e.kind, e.item_ids) for e in r1.errors] == [
            (e.kind, e.item_ids) for e in r2.errors
        ]
        assert [(w.kind, w.item_ids) for w in r1.warnings] == [
            (w.kind, w.item_ids) for w in r2.warnings
        ]


class TestBaselineLifecycle:
    def _vitem(
        self,
        item_id: str,
        code: str,
        name: str,
        phrase: str,
        *,
        enabled: bool = True,
    ) -> CheckItem:
        return CheckItem(
            item_id=item_id,
            code=code,
            name=name,
            detection_phrase=phrase,
            aliases=(),
            enabled=enabled,
        )

    # --- Load ---

    def test_load_from_missing_file_is_not_a_failure(self, tmp_path) -> None:
        from design_requirement_checker.application import load_baseline_from

        result = load_baseline_from(tmp_path / "no_such.json")
        assert result.items == ()  # empty = normal first launch
        assert result.baseline_id == ""
        assert result.source == "no-baseline"
        assert result.error is None
        assert result.ok

    def test_load_from_corrupt_file_reports_error(self, tmp_path) -> None:
        from design_requirement_checker.application import load_baseline_from

        bad = tmp_path / "corrupt.json"
        bad.write_text("not json", encoding="utf-8")
        result = load_baseline_from(bad)
        assert not result.ok
        assert result.items is None
        assert result.error is not None

    def test_load_from_valid_roundtrip(self, tmp_path) -> None:
        from design_requirement_checker.application import (
            load_baseline_from,
            save_baseline_to,
        )

        items = (
            self._vitem("a", "A", "功能A", "检测A"),
            self._vitem("b", "B", "功能B", "检测B"),
        )
        path = tmp_path / "baseline.json"
        save_baseline_to(path, items, "bid-1")
        result = load_baseline_from(path)
        assert result.ok
        assert result.items == items
        assert result.baseline_id == "bid-1"
        assert result.source == "primary"

    # --- Save ---

    def test_save_returns_validation_with_warnings(self, tmp_path) -> None:
        from design_requirement_checker.application import save_baseline_to

        items = (
            self._vitem("a", "A", "同名", "检测A"),
            self._vitem("b", "B", "同名", "检测B"),
        )
        path = tmp_path / "baseline.json"
        result = save_baseline_to(path, items, "bid-2")
        assert result.is_valid
        assert len(result.warnings) == 1
        assert result.warnings[0].kind == "duplicate-name"
        # File actually written
        assert path.exists()

    def test_save_blocks_on_validation_errors(self, tmp_path) -> None:
        from design_requirement_checker.application import save_baseline_to

        items = (
            self._vitem("a", "DUP", "功能A", "检测A"),
            self._vitem("b", "DUP", "功能B", "检测B"),
        )
        path = tmp_path / "baseline.json"
        import pytest

        with pytest.raises(ValueError, match="validation errors block save"):
            save_baseline_to(path, items, "bid-3")
        # Nothing written
        assert not path.exists()

    def test_persistence_failure_preserves_no_baseline(self, tmp_path, monkeypatch) -> None:
        """If the atomic save fails, no baseline file is left behind."""
        import design_requirement_checker.baseline_store as bs
        from design_requirement_checker.application import save_baseline_to

        original = bs._phase_replace

        def _failing_replace(src, dst, *, phase):
            if phase == 2:
                raise OSError("disk full")
            return original(src, dst, phase=phase)

        monkeypatch.setattr(bs, "_phase_replace", _failing_replace)

        items = (self._vitem("a", "A", "功能A", "检测A"),)
        path = tmp_path / "baseline.json"
        import pytest

        with pytest.raises(OSError, match="disk full"):
            save_baseline_to(path, items, "bid-4")
        assert not path.exists()

    def test_save_then_load_preserves_stable_ids(self, tmp_path) -> None:
        from design_requirement_checker.application import (
            load_baseline_from,
            save_baseline_to,
        )

        items = (self._vitem("keep-me", "A", "功能A", "检测A"),)
        path = tmp_path / "baseline.json"
        save_baseline_to(path, items, "bid-5")
        result = load_baseline_from(path)
        assert result.items[0].item_id == "keep-me"


def test_f11_market_round_trip(tmp_path, monkeypatch):
    from dataclasses import replace

    from design_requirement_checker import application, baseline_store, domain
    from design_requirement_checker.domain import CheckItemAlias

    legacy = tmp_path / "baseline.json"
    monkeypatch.setattr(baseline_store, "default_path", lambda: legacy)
    uk, it = domain.Market.UK, domain.Market.IT
    uk_item = CheckItem(
        item_id="uk-item",
        code="GN-1",
        name="UK timing",
        detection_phrase="timing",
        expected_description="2s",
        aliases=(CheckItemAlias(alias_id="uk-alias", text="UK timing"),),
    )
    it_item = replace(
        uk_item,
        item_id="it-item",
        name="Italy timing",
        expected_description="3s",
        aliases=(CheckItemAlias(alias_id="it-alias", text="Italy timing"),),
    )
    for market in (uk, it):
        loaded = application.load_market_baseline(market)
        assert (loaded.source, loaded.baseline_id, loaded.items) == ("no-baseline", "", ())

    def fail_first_save(*args, **kwargs):
        raise OSError("controlled write failure")

    with monkeypatch.context() as patch:
        patch.setattr(baseline_store, "_phase_replace", fail_first_save)
        with pytest.raises(OSError, match="controlled write failure"):
            application.save_market_baseline(uk, (uk_item,))
    assert application.load_market_baseline(uk).source == "no-baseline"

    uk_id = application.save_market_baseline(uk, (uk_item,))
    it_id = application.save_market_baseline(it, (it_item,))
    assert uk_id and it_id and uk_id != it_id
    uk_path = tmp_path / "markets" / "UK" / "baseline.json"
    it_path = tmp_path / "markets" / "IT" / "baseline.json"
    uk_bytes = uk_path.read_bytes()
    assert application.load_market_baseline(uk).items == (uk_item,)
    assert application.load_market_baseline(it).items == (it_item,)
    updated = replace(it_item, expected_description="4s")
    assert application.save_market_baseline(it, (updated,)) == it_id
    assert application.load_market_baseline(it).items == (updated,)
    it_path.write_bytes(b"damaged")
    recovered = application.load_market_baseline(it)
    assert (recovered.source, recovered.baseline_id, recovered.items) == (
        "backup",
        it_id,
        (it_item,),
    )
    assert application.save_market_baseline(it, (updated,)) == it_id
    assert application.load_market_baseline(uk).baseline_id == uk_id
    assert uk_path.read_bytes() == uk_bytes
    assert not uk_path.with_suffix(".json.bak").exists()
    assert not legacy.exists()


@pytest.fixture
def f11_legacy_root(tmp_path, monkeypatch):
    from design_requirement_checker import baseline_store

    legacy = tmp_path / "baseline.json"
    monkeypatch.setattr(baseline_store, "default_path", lambda: legacy)
    raw = (
        b'{\r\n "items": [{ "notes": "keep", "aliases": [{"text": "alias", '
        b'"alias_id": "legacy-alias", "notes": ""}], "expected_description": "2s", '
        b'"category": "", "enabled": true, "detection_phrase": "timing", '
        b'"name": "Timing", "code": "GN-1", "item_id": "legacy-item" }],\r\n'
        b' "baselineId": "legacy-baseline", "schemaVersion": 1\r\n}\r\n'
    )
    backup = legacy.with_suffix(".json.bak")
    italy = tmp_path / "markets" / "IT" / "baseline.json"
    uk = tmp_path / "markets" / "UK" / "baseline.json"
    return legacy, backup, italy, uk, raw


def _pair_snapshot(primary):
    return tuple(
        path.read_bytes() if path.exists() else None
        for path in (primary, primary.with_suffix(".json.bak"))
    )


@pytest.mark.parametrize(
    ("legacy_case", "destination_case", "source", "outcome"),
    [
        ("absent", "unused", "no-baseline", None),
        ("primary", "unused", "primary", "completed"),
        ("backup", "unused", "backup", "completed"),
        ("damaged-primary", "unused", "backup", "completed"),
        ("damaged", "unused", "load-error", None),
        ("unsupported-primary", "unused", "unsupported-schema", None),
        ("unsupported-backup", "unused", "unsupported-schema", None),
        ("primary", "defer", "primary", None),
        ("primary", "empty", "primary", "conflict"),
        ("primary", "backup-only", "primary", "conflict"),
        ("primary", "damaged", "primary", "conflict"),
    ],
)
def test_f11_legacy_upgrade(f11_legacy_root, legacy_case, destination_case, source, outcome):
    from design_requirement_checker import application as app
    from design_requirement_checker.domain import Market

    legacy, backup, italy, uk, raw = f11_legacy_root
    unsupported = b'{"schemaVersion": 9, "baselineId": "future", "items": []}'
    if legacy_case == "primary":
        legacy.write_bytes(raw)
        backup.write_bytes(raw.replace(b"legacy-baseline", b"previous-baseline"))
    elif legacy_case in {"backup", "damaged-primary"}:
        if legacy_case == "damaged-primary":
            legacy.write_bytes(b"damaged")
        backup.write_bytes(raw)
    elif legacy_case == "damaged":
        legacy.write_bytes(b"damaged")
    elif legacy_case == "unsupported-primary":
        legacy.write_bytes(unsupported)
        backup.write_bytes(raw)
    elif legacy_case == "unsupported-backup":
        backup.write_bytes(unsupported)

    app.save_market_baseline(Market.UK, ())
    if destination_case == "empty":
        app.save_market_baseline(Market.IT, ())
    elif destination_case in {"backup-only", "damaged"}:
        italy.parent.mkdir()
        if destination_case == "backup-only":
            italy.with_suffix(".json.bak").write_bytes(raw)
        else:
            italy.write_bytes(b"damaged")

    legacy_before, italy_before, uk_before = map(_pair_snapshot, (legacy, italy, uk))
    inspection = app.inspect_legacy_baseline()
    assert inspection.source == source
    assert app.selected_market() is Market.UK
    if source in {"primary", "backup"}:
        assert inspection.item_count == 1
        assert inspection.baseline_id == "legacy-baseline"
        assert inspection.digest == hashlib.sha256(raw).hexdigest()
    elif source != "no-baseline":
        assert inspection.error
    if outcome is not None:
        result = app.assign_legacy_baseline(inspection, Market.IT)
        assert result.status.value == outcome
    if outcome == "completed":
        assert _pair_snapshot(italy) == (raw, None)
        assert app.selected_market() is Market.IT
        loaded = app.load_market_baseline(Market.IT)
        assert loaded.baseline_id == "legacy-baseline"
        (item,) = loaded.items
        assert (item.item_id, item.code, item.notes, item.expected_description) == (
            "legacy-item",
            "GN-1",
            "keep",
            "2s",
        )
        assert item.aliases[0].alias_id == "legacy-alias"
        assert app.recover_legacy_assignment().status.value == "completed"
    else:
        assert _pair_snapshot(italy) == italy_before
        assert app.selected_market() is Market.UK
        assert app.recover_legacy_assignment().status.value == "none"
    assert _pair_snapshot(legacy) == legacy_before
    assert _pair_snapshot(uk) == uk_before


def test_f11_ordinary_save_wins_before_install(f11_legacy_root):
    from design_requirement_checker import application as app
    from design_requirement_checker.domain import Market

    legacy, _, italy, _, raw = f11_legacy_root
    legacy.write_bytes(raw)
    candidate = app.inspect_legacy_baseline()
    app.save_market_baseline(Market.IT, ())
    app.save_market_baseline(Market.IT, ())
    committed = _pair_snapshot(italy)
    assert app.assign_legacy_baseline(candidate, Market.IT).status.value == "conflict"
    assert _pair_snapshot(italy) == committed


def test_f11_one_legacy_two_destinations(f11_legacy_root):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from design_requirement_checker import application as app
    from design_requirement_checker.domain import Market

    legacy, _, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    ready = Barrier(2, timeout=5)

    def confirm(market):
        candidate = app.inspect_legacy_baseline()
        ready.wait()
        return app.assign_legacy_baseline(candidate, market)

    with ThreadPoolExecutor(max_workers=2) as workers:
        uk_result, it_result = workers.map(confirm, (Market.UK, Market.IT))
    assert {uk_result.status.value, it_result.status.value} == {"completed", "conflict"}
    winner = Market.UK if uk_result.status.value == "completed" else Market.IT
    won, lost = (uk, italy) if winner is Market.UK else (italy, uk)
    assert _pair_snapshot(won) == (raw, None)
    assert _pair_snapshot(lost) == (None, None)
    assert _pair_snapshot(legacy) == (raw, None)
    assert app.recover_legacy_assignment().destination is winner


class _SimulatedInterruption(BaseException):
    pass


@pytest.mark.parametrize("retry", ["defer", "complete", "changed-source", "occupied"])
def test_f11_restart_before_install(f11_legacy_root, monkeypatch, retry):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.domain import Market

    legacy, _, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    candidate = app.inspect_legacy_baseline()

    def interrupt(*args):
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, Market.IT)
    assert app.recover_legacy_assignment().status.value == "pending"
    assert _pair_snapshot(italy) == (None, None)
    assert app.selected_market() is Market.UK
    if retry == "complete":
        receipt = app.assign_legacy_baseline(candidate, Market.IT)
        assert receipt.status.value == "completed", receipt.detail
        assert _pair_snapshot(italy) == (raw, None)
    elif retry == "changed-source":
        changed = raw.replace(b"keep", b"revised")
        legacy.write_bytes(changed)
        assert app.assign_legacy_baseline(candidate, Market.IT).status.value == "conflict"
        assert _pair_snapshot(italy) == (None, None)
        receipt = app.assign_legacy_baseline(app.inspect_legacy_baseline(), Market.IT)
        assert receipt.status.value == "completed", receipt.detail
        assert _pair_snapshot(italy) == (changed, None)
    elif retry == "occupied":
        app.save_market_baseline(Market.IT, ())
        before = _pair_snapshot(italy)
        assert app.recover_legacy_assignment().status.value == "none"
        assert _pair_snapshot(italy) == before
    else:
        assert app.recover_legacy_assignment().status.value == "pending"
        assert _pair_snapshot(italy) == (None, None)
    assert _pair_snapshot(uk) == (None, None)
    if retry != "changed-source":
        assert _pair_snapshot(legacy) == (raw, None)


@pytest.mark.parametrize("replacement", [False, True])
def test_windows_legacy_retry_tolerates_tunneled_creation_time_only_for_original_file(
    f11_legacy_root, monkeypatch, replacement
):
    """NTFS can restore the previous name's creation time during a retry rename."""
    from pathlib import Path
    from types import SimpleNamespace

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, backup, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    backup.write_bytes(raw.replace(b"keep", b"prior"))
    original = _pair_snapshot(legacy)
    candidate = app.inspect_legacy_baseline()
    app.initialize_market_catalog()
    stage = italy.with_name(".legacy-copy")

    def interrupt(*args):
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, "IT")

    rename = store._rename_durably
    lstat = Path.lstat
    platform = store.sys
    renamed = False

    def rename_with_tunneling(source, destination, *, replace_existing):
        nonlocal renamed
        with monkeypatch.context() as patch:
            patch.setattr(store, "sys", platform)
            rename(source, destination, replace_existing=replace_existing)
        if destination == stage:
            renamed = True
            if replacement:
                stage.rename(stage.with_name("original"))
                stage.write_bytes(raw)

    def metadata(path):
        entry = lstat(path)
        if path == stage and renamed:
            return SimpleNamespace(
                st_mode=entry.st_mode,
                st_nlink=entry.st_nlink,
                st_dev=entry.st_dev,
                st_ino=entry.st_ino,
                st_birthtime_ns=1,
            )
        return entry

    with store.market_transaction(), monkeypatch.context() as patch:
        patch.setattr(store, "sys", SimpleNamespace(platform="win32"))
        patch.setattr(store, "_rename_durably", rename_with_tunneling)
        patch.setattr(Path, "lstat", metadata)
        result = store.assign_legacy_copy(legacy, candidate, "IT")
    assert renamed and _pair_snapshot(legacy) == original and _pair_snapshot(uk) == (None, None)
    if replacement:
        assert result.status.value == "error" and not italy.exists()
        assert stage.read_bytes() == raw and not stage.samefile(stage.with_name("original"))
        assert app.current_market_catalog().legacy_assignment.status.value == "pending"
    else:
        assert result.status.value == "completed", result.detail
        assert app.recover_legacy_assignment() == result
        assert _pair_snapshot(italy) == (raw, None) and not stage.exists()


@pytest.mark.parametrize("damage", ["none", "target", "intent"])
def test_f11_restart_after_install(f11_legacy_root, monkeypatch, damage):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.domain import Market

    legacy, _, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    candidate = app.inspect_legacy_baseline()
    publish = store._publish_legacy_copy

    def interrupt(*args):
        publish(*args)
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, Market.IT)
    assert _pair_snapshot(italy) == (raw, None)
    assert app.selected_market() is Market.UK
    if damage == "target":
        italy.write_bytes(raw.replace(b"keep", b"modified"))
    elif damage == "intent":
        (italy.parent.parent / "workspace.json").write_bytes(b"damaged")
    before = _pair_snapshot(italy)

    def fail_publication(*args):
        pytest.fail("recovery must not publish a second time")

    monkeypatch.setattr(store, "_publish_legacy_copy", fail_publication)
    recovered = app.recover_legacy_assignment()
    assert (
        recovered.status.value
        == {"none": "completed", "target": "conflict", "intent": "error"}[damage]
    )
    assert _pair_snapshot(italy) == before
    assert _pair_snapshot(legacy) == (raw, None)
    assert _pair_snapshot(uk) == (None, None)
    if damage == "none":
        assert app.selected_market() is Market.IT
        assert app.save_market_baseline(Market.IT, ()) == "legacy-baseline"
        app.select_market(Market.UK)
        assert app.recover_legacy_assignment().status.value == "completed"
        assert app.selected_market() is Market.UK


@pytest.mark.parametrize("legacy_state", ["absent", "deferred", "pending", "completed"])
def test_f12_adopts_f11_catalog(f11_legacy_root, monkeypatch, legacy_state):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.domain import Market

    legacy, _, italy, uk, raw = f11_legacy_root
    if legacy_state != "absent":
        legacy.write_bytes(raw)
        app.select_market(Market.IT)
    if legacy_state == "pending":

        def interrupt(*args):
            raise _SimulatedInterruption

        with monkeypatch.context() as patch:
            patch.setattr(store, "_publish_legacy_copy", interrupt)
            with pytest.raises(_SimulatedInterruption):
                app.assign_legacy_baseline(app.inspect_legacy_baseline(), Market.UK)
    if legacy_state == "completed":
        assert app.assign_legacy_baseline(
            app.inspect_legacy_baseline(), Market.IT
        ).status.value == ("completed")
    workspace = italy.parent.parent / "workspace.json"
    before = tuple(map(_pair_snapshot, (legacy, italy, uk, workspace)))
    catalog = app.initialize_market_catalog()
    assert [(m.market_id, m.display_name) for m in catalog.active_markets] == [
        ("UK", "英国"),
        ("IT", "意大利"),
    ]
    assert catalog.selected_market == ("UK" if legacy_state == "absent" else "IT")
    assert catalog.retired_markets == ()
    assert app.current_market_catalog() == catalog
    assert tuple(map(_pair_snapshot, (legacy, italy, uk, workspace))) == before
    receipt = catalog.legacy_assignment
    if legacy_state in {"pending", "completed"}:
        assert receipt.status.value == legacy_state
        assert receipt.destination == ("UK" if legacy_state == "pending" else "IT")
        assert receipt.candidate.digest == hashlib.sha256(raw).hexdigest()
        if legacy_state == "completed":
            assert receipt.destination_name == "意大利"
    else:
        assert receipt is None


@pytest.mark.parametrize("before_publication", [False, True])
def test_f12_adoption_interruption(f11_legacy_root, monkeypatch, before_publication):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.domain import Market

    _, _, italy, _, _ = f11_legacy_root
    app.select_market(Market.IT)
    publish = store._publish_market_catalog

    def interrupt(*args):
        if not before_publication:
            publish(*args)
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_market_catalog", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.initialize_market_catalog()
    index = italy.parent.parent / "catalog" / "index.json"
    assert index.exists() is not before_publication
    assert app.initialize_market_catalog().selected_market == "IT"
    assert index.exists()


@pytest.mark.parametrize("damage", ["missing", "invalid", "unsupported", "retired-selected"])
def test_f12_published_catalog_never_falls_back(f11_legacy_root, damage):
    import json

    from design_requirement_checker import application as app
    from design_requirement_checker.domain import Market

    _, _, italy, uk, _ = f11_legacy_root
    app.save_market_baseline(Market.UK, ())
    app.select_market(Market.IT)
    app.initialize_market_catalog()
    index = italy.parent.parent / "catalog" / "index.json"
    data = json.loads(index.read_bytes())
    if damage == "missing":
        index.unlink()
    elif damage == "invalid":
        index.write_text("invalid", encoding="utf-8")
    else:
        if damage == "unsupported":
            data["schemaVersion"] = 2
        else:
            data["retiredMarkets"] = [{"marketId": "IT", "cleanupState": "complete"}]
        index.write_text(json.dumps(data), encoding="utf-8")
    snapshot = _pair_snapshot(index)
    uk_before = _pair_snapshot(uk)
    with pytest.raises((OSError, ValueError), match="catalog"):
        app.initialize_market_catalog()
    assert app.load_market_baseline(Market.UK).source in {"load-error", "unsupported-schema"}
    with pytest.raises((OSError, ValueError), match="catalog"):
        app.save_market_baseline(Market.UK, ())
    assert _pair_snapshot(index) == snapshot
    assert _pair_snapshot(uk) == uk_before


@pytest.mark.parametrize("raw", [b"invalid", b'{"schemaVersion":2}'])
def test_f12_bad_f11_metadata_blocks_adoption(f11_legacy_root, raw):
    from design_requirement_checker import application as app

    _, _, italy, _, _ = f11_legacy_root
    workspace = italy.parent.parent / "workspace.json"
    workspace.parent.mkdir()
    workspace.write_bytes(raw)
    with pytest.raises(ValueError):
        app.initialize_market_catalog()
    assert not (workspace.parent / "catalog").exists()
    assert workspace.read_bytes() == raw


def test_f12_add_and_rename_keep_identity(f11_legacy_root):
    from uuid import UUID

    from design_requirement_checker import application as app

    legacy, _, italy, _, raw = f11_legacy_root
    legacy.write_bytes(raw)
    app.initialize_market_catalog()
    for invalid in ("  ", " 英国 "):
        with pytest.raises(ValueError):
            app.add_market(invalid)
    created = app.add_market("  France  ")
    fr = created.active_markets[-1]
    assert fr.display_name == "France"
    assert UUID(fr.market_id).version == 4
    assert created.selected_market == "UK"
    assert app.load_market_baseline(fr.market_id).source == "no-baseline"
    assert not (italy.parent.parent / fr.market_id).exists()
    with pytest.raises(ValueError):
        app.add_market("fRaNcE")
    copy = app.assign_legacy_baseline(app.inspect_legacy_baseline(), fr.market_id)
    assert copy.status.value == "completed"
    path = italy.parent.parent / fr.market_id / "baseline.json"
    assert path.read_bytes() == raw
    renamed = app.rename_market(fr.market_id, "French market")
    assert renamed.active_markets[-1].market_id == fr.market_id
    assert renamed.active_markets[-1].display_name == "French market"
    assert renamed.selected_market == fr.market_id
    assert renamed.legacy_assignment.destination_name == "France"
    assert app.current_market_catalog() == app.initialize_market_catalog() == renamed
    assert app.load_market_baseline(fr.market_id).baseline_id == "legacy-baseline"
    assert path.read_bytes() == legacy.read_bytes() == raw


def test_f12_adoption_recovers_an_installed_f11_intent(f11_legacy_root, monkeypatch):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.domain import Market

    legacy, _, italy, _, raw = f11_legacy_root
    legacy.write_bytes(raw)
    publish = store._publish_legacy_copy

    def interrupt(*args):
        publish(*args)
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(app.inspect_legacy_baseline(), Market.IT)
    intent_path = italy.parent.parent / "workspace.json"
    intent = intent_path.read_bytes()
    adopted = app.initialize_market_catalog()
    assert adopted.selected_market == "UK"
    assert adopted.legacy_assignment.status.value == "pending"
    assert app.recover_legacy_assignment().status.value == "completed"
    recovered = app.current_market_catalog()
    assert recovered.selected_market == "IT"
    assert recovered.legacy_assignment.destination_name == "意大利"
    assert _pair_snapshot(italy) == (raw, None)
    assert intent_path.read_bytes() == intent


def test_f12_adoption_falls_back_from_unavailable_f11_preference(f11_legacy_root):
    from design_requirement_checker import application as app

    _, _, italy, _, _ = f11_legacy_root
    workspace = italy.parent.parent / "workspace.json"
    workspace.parent.mkdir()
    original = b'{"schemaVersion":1,"selectedMarketId":"unavailable","legacyAssignment":null}'
    workspace.write_bytes(original)
    assert app.initialize_market_catalog().selected_market == "UK"
    assert workspace.read_bytes() == original


@pytest.fixture
def f12_retirement(f11_legacy_root):
    from design_requirement_checker import application as app
    from design_requirement_checker.domain import Market

    legacy, _, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    app.initialize_market_catalog()
    assert app.assign_legacy_baseline(app.inspect_legacy_baseline(), Market.IT).status.value == (
        "completed"
    )
    item = CheckItem("new-it", "GN-2", "New Italy", "Italy")
    app.save_market_baseline(Market.IT, (item,))
    app.save_market_baseline(Market.UK, ())
    return legacy, italy, uk, item


@pytest.mark.parametrize("phase", ["before-retirement", "after-retirement", "primary", "backup"])
def test_f12_restartable_market_retirement(f12_retirement, monkeypatch, phase):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, italy, uk, _ = f12_retirement
    original_catalog = app.current_market_catalog()
    legacy_before, italy_before, uk_before = map(_pair_snapshot, (legacy, italy, uk))
    confirmation = app.prepare_market_deletion("IT")
    assert confirmation.target.display_name == "意大利"
    assert confirmation.replacement.display_name == "英国"
    assert confirmation.saved_item_count == 1
    publish = store._rename_durably
    remove = store._remove_retired_file

    def fail_commit(source, destination, **kwargs):
        if destination.name == "index.json":
            raise OSError("before retirement")
        publish(source, destination, **kwargs)

    def interrupted_remove(path):
        if phase == "after-retirement":
            raise _SimulatedInterruption
        remove(path)
        if (phase == "primary" and path == italy) or (
            phase == "backup" and path == italy.with_suffix(".json.bak")
        ):
            raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_remove_retired_file", interrupted_remove)
        if phase == "before-retirement":
            patch.setattr(store, "_rename_durably", fail_commit)
            with pytest.raises(OSError, match="before retirement"):
                app.delete_market(confirmation)
            assert app.current_market_catalog() == original_catalog
            assert _pair_snapshot(italy) == italy_before
            return
        with pytest.raises(_SimulatedInterruption):
            app.delete_market(confirmation)
    after_interruption = app.current_market_catalog()
    assert after_interruption.selected_market == "UK"
    assert [market.market_id for market in after_interruption.active_markets] == ["UK"]
    assert after_interruption.retired_markets[0].cleanup_state == "pending"
    assert (
        _pair_snapshot(italy)
        == {
            "after-retirement": italy_before,
            "primary": (None, italy_before[1]),
            "backup": (None, None),
        }[phase]
    )
    assert not app.load_market_baseline("IT").ok
    with pytest.raises(ValueError, match="not active"):
        app.save_market_baseline("IT", ())
    resumed = app.retry_market_cleanup()
    assert not resumed.cleanup_errors
    assert resumed.catalog.retired_markets[0].cleanup_state == "complete"
    assert app.retry_market_cleanup().catalog == resumed.catalog
    assert _pair_snapshot(italy) == (None, None)
    assert _pair_snapshot(legacy) == legacy_before
    assert _pair_snapshot(uk) == uk_before
    historical = app.recover_legacy_assignment()
    assert historical.status.value == "completed"
    assert historical.destination == "IT"
    assert historical.destination_name == "意大利"
    restored_name = app.add_market("意大利").active_markets[-1]
    assert restored_name.market_id != "IT"
    assert app.load_market_baseline(restored_name.market_id).source == "no-baseline"
    assert (
        app.assign_legacy_baseline(
            app.inspect_legacy_baseline(), restored_name.market_id
        ).status.value
        == "conflict"
    )


def test_f12_retirement_cleanup_error_leaves_market_retired(f12_retirement, monkeypatch):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, italy, _, _ = f12_retirement
    original = _pair_snapshot(italy)
    confirmation = app.prepare_market_deletion("IT")

    def fail_unlink(path):
        raise PermissionError("controlled permission failure")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_remove_retired_file", fail_unlink)
        deletion = app.delete_market(confirmation)
        assert (
            deletion.cleanup_errors
            and "controlled permission failure" in deletion.cleanup_errors[0]
        )
        assert deletion.catalog.selected_market == "UK"
        assert _pair_snapshot(italy) == original
    assert not app.retry_market_cleanup().cleanup_errors
    assert _pair_snapshot(italy) == (None, None)


def test_f12_concurrent_save_invalidates_delete_confirmation(f12_retirement, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from threading import Event

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, italy, _, item = f12_retirement
    confirmation = app.prepare_market_deletion("IT")
    entered, release, attempted = Event(), Event(), Event()
    phase_replace = store._phase_replace

    def controlled_save(*args, phase):
        if phase == 2:
            entered.set()
            assert release.wait(5)
        phase_replace(*args, phase=phase)

    def confirm():
        attempted.set()
        return app.delete_market(confirmation)

    monkeypatch.setattr(store, "_phase_replace", controlled_save)
    with ThreadPoolExecutor(max_workers=2) as workers:
        saving = workers.submit(app.save_market_baseline, "IT", (replace(item, notes="edited"),))
        try:
            assert entered.wait(5)
            deleting = workers.submit(confirm)
            assert attempted.wait(5)
        finally:
            release.set()
        assert saving.result(timeout=5)
        with pytest.raises(ValueError, match="confirmation"):
            deleting.result(timeout=5)
    assert app.current_market_catalog().selected_market == "IT"
    assert app.load_market_baseline("IT").items[0].notes == "edited"
    assert all(content is not None for content in _pair_snapshot(italy))


def test_f12_retirement_guards_current_draft_last_market_and_pending(f11_legacy_root, monkeypatch):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, _, _, _, raw = f11_legacy_root
    app.initialize_market_catalog()
    legacy.write_bytes(raw)
    confirmation = app.prepare_market_deletion("UK")
    with pytest.raises(ValueError, match="draft"):
        app.delete_market(confirmation, has_pending_draft=True)

    def interrupt(*args):
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(app.inspect_legacy_baseline(), "UK")
    with pytest.raises(ValueError, match="pending legacy"):
        app.delete_market(confirmation)
    with pytest.raises(ValueError, match="pending legacy"):
        app.prepare_market_deletion("UK")
    app.delete_market(app.prepare_market_deletion("IT"))
    with pytest.raises(ValueError, match="last market"):
        app.prepare_market_deletion("UK")
    assert app.current_market_catalog().selected_market == "UK"


def test_f12_cleanup_refuses_redirected_pair(f12_retirement, monkeypatch, tmp_path):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, italy, uk, _ = f12_retirement
    confirmation = app.prepare_market_deletion("IT")
    original = _pair_snapshot(uk)

    def interrupt(*args):
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_remove_retired_file", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.delete_market(confirmation)
    italy.parent.rename(tmp_path / "retained")
    try:
        italy.parent.symlink_to(uk.parent, target_is_directory=True)
    except OSError:
        pytest.skip("creating a directory symlink requires privileges on this host")
    result = app.retry_market_cleanup()
    assert result.cleanup_errors and "redirect" in result.cleanup_errors[0].lower()
    assert result.catalog.retired_markets[0].cleanup_state == "pending"
    assert _pair_snapshot(uk) == original
    assert (tmp_path / "retained" / italy.name).is_file()


def test_f12_uncertain_retirement_blocks_cleanup_until_synced(f12_retirement, monkeypatch):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, italy, _, _ = f12_retirement
    confirmation = app.prepare_market_deletion("IT")
    original = _pair_snapshot(italy)
    rename = store._rename_durably
    sync = store._sync_directory
    fail_after_replace = False

    def replace_then_fail(source, destination, *, replace_existing):
        nonlocal fail_after_replace
        if destination.name == "index.json":
            fail_after_replace = True
        rename(source, destination, replace_existing=replace_existing)
        if fail_after_replace:
            raise OSError("catalog sync unavailable")

    def fail_sync(path):
        if fail_after_replace and path.name == "catalog":
            raise OSError("catalog sync unavailable")
        sync(path)

    with monkeypatch.context() as patch:
        patch.setattr(store, "_rename_durably", replace_then_fail)
        patch.setattr(store, "_sync_directory", fail_sync)
        with pytest.raises(OSError, match="catalog sync unavailable"):
            app.delete_market(confirmation)
        assert _pair_snapshot(italy) == original
        with pytest.raises(ValueError, match="catalog sync unavailable"):
            app.retry_market_cleanup()
        with pytest.raises(ValueError, match="catalog sync unavailable"):
            app.save_market_baseline("UK", ())
        assert _pair_snapshot(italy) == original
    result = app.retry_market_cleanup()
    assert not result.cleanup_errors
    assert result.catalog.selected_market == "UK"
    assert _pair_snapshot(italy) == (None, None)


def test_f11_concurrent_first_saves_share_the_market_baseline_identity(
    f11_legacy_root, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, _, italy, uk, _ = f11_legacy_root
    first, second = (
        CheckItem("first", "GN-1", "First edit", "first"),
        CheckItem("second", "GN-2", "Second edit", "second"),
    )
    first_publishing, release_first, second_attempting = Event(), Event(), Event()
    replace_file = store._phase_replace

    def held_first(*args, phase):
        if phase == 2 and not first_publishing.is_set():
            first_publishing.set()
            assert release_first.wait(5)
        replace_file(*args, phase=phase)

    def second_save():
        second_attempting.set()
        return app.save_market_baseline("IT", (second,))

    monkeypatch.setattr(store, "_phase_replace", held_first)
    with ThreadPoolExecutor(max_workers=2) as workers:
        saving_first = workers.submit(app.save_market_baseline, "IT", (first,))
        try:
            assert first_publishing.wait(5)
            saving_second = workers.submit(second_save)
            assert second_attempting.wait(5)
        finally:
            release_first.set()
        first_id = saving_first.result(timeout=5)
        assert saving_second.result(timeout=5) == first_id
    assert app.load_market_baseline("IT").items == (second,)
    archived = app.load_baseline_from(italy.with_suffix(".json.bak"))
    assert archived.baseline_id == first_id
    assert archived.items == (first,)
    assert _pair_snapshot(uk) == (None, None)


@pytest.mark.parametrize("role", ["primary", "backup"])
@pytest.mark.parametrize("fault", [PermissionError, OSError, FileNotFoundError])
def test_market_save_refuses_unreadable_member(f11_legacy_root, monkeypatch, role, fault):
    from pathlib import Path

    from design_requirement_checker import application as app

    _, _, _, primary, raw = f11_legacy_root
    app.initialize_market_catalog()
    app.save_market_baseline("UK", ())
    backup = primary.with_suffix(".json.bak")
    backup.write_bytes(raw)
    protected = primary if role == "primary" else backup
    original = _pair_snapshot(primary)
    read = Path.read_bytes

    def deny(path):
        if path == protected:
            raise fault("read denied")
        return read(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", deny)
        with pytest.raises(OSError, match="read denied"):
            app.save_market_baseline("UK", (), replace_damaged=True)
    assert _pair_snapshot(primary) == original
    assert app.save_market_baseline("UK", ())
    assert backup.read_bytes() == original[0]


def test_market_save_preserves_backup_with_unsupported_schema(f11_legacy_root):
    from design_requirement_checker import application as app
    from design_requirement_checker.baseline_store import UnsupportedBaselineSchemaError

    legacy, _, _, primary, raw = f11_legacy_root
    app.initialize_market_catalog()
    app.save_market_baseline("UK", ())
    backup = primary.with_suffix(".json.bak")
    future_backup = raw.replace(b'"schemaVersion": 1', b'"schemaVersion": 2')
    backup.write_bytes(future_backup)
    saved = app.load_market_baseline("UK")
    assert saved.source == "primary"
    original_primary = primary.read_bytes()
    replacement = CheckItem("new-item", "GN-2", "Cooling", "Enable cooling")

    with pytest.raises(UnsupportedBaselineSchemaError, match="unsupported schemaVersion: 2"):
        app.save_market_baseline("UK", (replacement,), expected=saved)

    assert primary.read_bytes() == original_primary
    assert backup.read_bytes() == future_backup
    assert not legacy.exists()


def test_f11_damaged_market_save_requires_same_files(f11_legacy_root):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    path = store.market_baseline_path(store.default_path(), "IT")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"damaged")
    previous = app.load_market_baseline("IT")
    assert previous.source == "load-error"
    path.write_bytes(b"different damage")
    with pytest.raises(app.MarketBaselineConflict):
        app.save_market_baseline("IT", (), replace_damaged=True, expected=previous)
    assert path.read_bytes() == b"different damage"
    assert not path.with_suffix(".json.bak").exists()

    current = app.load_market_baseline("IT")
    assert app.save_market_baseline("IT", (), replace_damaged=True, expected=current)
    assert app.load_market_baseline("IT").source == "primary"


def _market_process_worker(connection, legacy, operation, payload, role):
    import errno
    import os
    import sys
    from contextlib import contextmanager

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    store.default_path = lambda: legacy
    if role == "holder":
        transaction = store.market_transaction

        @contextmanager
        def hold_transaction():
            with transaction() as path:
                connection.send("locked")
                assert connection.poll(15), "Parent did not release the holder"
                assert connection.recv() == "proceed"
                if operation == "crash":
                    os._exit(17)  # Leave the OS to release the lock, without context cleanup.
                yield path

        store.market_transaction = hold_transaction
    else:
        # Prove the independent process reaches the real OS lock while it is
        # held. Only then announce contention and make the normal blocking call.
        def probe(acquire):
            try:
                acquire()
            except OSError as exc:
                assert exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK), exc
            else:
                raise AssertionError("A second process acquired the held market lock")
            connection.send("contended")

        if sys.platform == "win32":
            import msvcrt

            locking = msvcrt.locking

            def contend_windows(handle, mode, length):
                assert mode == msvcrt.LK_LOCK
                probe(lambda: locking(handle, msvcrt.LK_NBLCK, length))
                locking(handle, mode, length)

            msvcrt.locking = contend_windows
        else:
            import fcntl

            flock = fcntl.flock

            def contend_posix(handle, flags):
                assert flags == fcntl.LOCK_EX
                probe(lambda: flock(handle, flags | fcntl.LOCK_NB))
                flock(handle, flags)

            fcntl.flock = contend_posix

    try:
        if operation == "save":
            result = app.save_market_baseline("IT", payload)
        elif operation == "save-draft":
            items, expected = payload
            result = app.save_market_baseline("IT", items, expected=expected)
        elif operation == "delete":
            result = app.delete_market(payload)
        else:
            result = app.current_market_catalog()
    except ValueError as exc:
        connection.send(("rejected", str(exc)))
    else:
        connection.send(("ok", result))
    finally:
        connection.close()


@pytest.fixture
def market_process():
    import multiprocessing
    from contextlib import contextmanager

    # Spawn on all platforms to exercise independent interpreters and locks.
    context = multiprocessing.get_context("spawn")

    @contextmanager
    def start(legacy, operation, payload=None, *, role):
        parent, child = context.Pipe()
        process = context.Process(
            target=_market_process_worker,
            args=(child, legacy, operation, payload, role),
        )
        try:
            process.start()
            child.close()
            yield process, parent
        finally:
            parent.close()
            child.close()
            if process.pid is not None:
                if process.is_alive():
                    process.kill()
                process.join(5)
                assert not process.is_alive()
                process.close()

    return start


def _market_process_receive(connection):
    assert connection.poll(15), "Timed out waiting for market process"
    return connection.recv()


@pytest.mark.parametrize("race", ["save-first", "retire-first", "holder-exits"])
def test_f12_market_lock_across_processes(f12_retirement, market_process, race):
    from dataclasses import replace

    from design_requirement_checker import application as app

    legacy, italy, uk, item = f12_retirement
    before = _pair_snapshot(italy)
    unrelated = _pair_snapshot(uk), legacy.read_bytes()
    catalog = app.current_market_catalog()
    confirmation = app.prepare_market_deletion("IT")
    loaded = app.load_market_baseline("IT")
    edited = (replace(item, notes="saved in another process"),)
    if race == "save-first":
        holder_args = "save", edited
        contender_args = "delete", confirmation
    elif race == "retire-first":
        holder_args = "delete", confirmation
        contender_args = "save-draft", (edited, loaded)
    else:
        holder_args = "crash", None
        contender_args = "read", None

    with market_process(legacy, *holder_args, role="holder") as (holder, holder_pipe):
        assert _market_process_receive(holder_pipe) == "locked"
        with market_process(legacy, *contender_args, role="contender") as (contender, pipe):
            assert _market_process_receive(pipe) == "contended"
            holder_pipe.send("proceed")
            if race != "holder-exits":
                status, result = _market_process_receive(holder_pipe)
                assert status == "ok", result
            holder.join(15)
            assert holder.exitcode == (17 if race == "holder-exits" else 0)
            status, outcome = _market_process_receive(pipe)
            contender.join(15)
            assert contender.exitcode == 0

    if race == "save-first":
        assert status == "rejected" and "fresh confirmation" in outcome
        assert app.current_market_catalog() == catalog
        assert app.load_market_baseline("IT").items == edited
        primary, backup = _pair_snapshot(italy)
        assert primary != before[0] and backup == before[0]
    elif race == "retire-first":
        assert status == "rejected" and "Market is not active: IT" in outcome
        assert result.cleanup_errors == ()
        reopened = app.current_market_catalog()
        assert reopened.selected_market == "UK"
        assert [entry.market_id for entry in reopened.active_markets] == ["UK"]
        assert [(entry.market_id, entry.cleanup_state) for entry in reopened.retired_markets] == [
            ("IT", "complete")
        ]
        assert _pair_snapshot(italy) == (None, None)
    else:
        assert status == "ok" and outcome == catalog
        assert app.current_market_catalog() == catalog
        assert _pair_snapshot(italy) == before

    assert (_pair_snapshot(uk), legacy.read_bytes()) == unrelated


def _high_voltage_item() -> CheckItem:
    return CheckItem(
        item_id="hv",
        code="HV",
        name="高压控制",
        detection_phrase="开启",
        expected_description="开启高压输出",
    )


@pytest.mark.parametrize(
    ("revision", "placement"),
    [
        ("del", "row-properties"),
        ("ins", "row-properties"),
        ("moveFrom", "body"),
        ("del", "cell"),
        ("moveTo", "cell"),
    ],
)
def test_review_revision_only_hit_is_excluded(tmp_path, revision, placement) -> None:
    path = fixtures.build_review_revision(tmp_path / "tracked.docx", revision, placement)
    source = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    (result,) = verify_document(document, (_high_voltage_item(),)).results
    assert document.coverage is Coverage.LIMITED
    assert "tracked-revisions-unsupported" in document.warnings
    assert document.limited_table_indices == (frozenset() if placement == "body" else {0})
    assert result.status is CheckStatus.MISSING
    assert not result.evidence
    assert next(b.block_id for b in document.blocks if b.text == "正常行") == "t0r1c0:table-cell:p0"
    assert path.read_bytes() == source


@pytest.mark.parametrize(
    "variant",
    [
        "header",
        "first_page_header",
        "even_page_header",
        "footer",
        "first_page_footer",
        "even_page_footer",
    ],
)
def test_review_header_or_footer_containing_only_control(tmp_path, variant) -> None:
    path = fixtures.build_review_header_footer_control(tmp_path / "part.docx", variant)
    document = import_document(path)
    assert isinstance(document, Document)
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == (f"{variant.split('_')[-1]}-content-not-checked",)
    assert [block.text for block in document.blocks] == ["正文"]


@pytest.mark.parametrize(("before", "after"), [("开", "启高压输出"), ("开启", "高压输出")])
def test_review_inline_gap_preserves_offsets_and_prevents_cross_gap_comparison(
    tmp_path, before, after
) -> None:
    path = fixtures.build_review_inline_control(tmp_path / "gap.docx", before, after)
    document = import_document(path)
    assert isinstance(document, Document)
    assert document.coverage is Coverage.LIMITED
    (result,) = verify_document(document, (_high_voltage_item(),)).results
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    if before == "开":
        assert result.status is CheckStatus.MISSING
        assert not result.evidence
    else:
        (evidence,) = result.evidence
        assert evidence.requirement_span == (0, 2)
        assert evidence.raw_text[evidence.matched_span[0] : evidence.matched_span[1]] == "开启"
    assert [(r.text, r.start_offset, r.end_offset) for r in document.blocks[0].runs] == [
        (before, 0, len(before)),
        (after, len(before), len(before) + len(after)),
    ]


@pytest.mark.parametrize(
    ("before", "after", "comparison"),
    [
        ("开启高压输出", "", ComparisonState.NOT_COMPARED),
        ("开启高压输出 ", "", ComparisonState.NOT_COMPARED),
        ("开启高压输出　\t", "", ComparisonState.NOT_COMPARED),
        ("开启高压输出　\t", "。", ComparisonState.NOT_COMPARED),
        ("开启高压输出。　", "", ComparisonState.SAME),
        ("开启高压输出。", "", ComparisonState.SAME),
        ("", "开启高压输出", ComparisonState.SAME),
    ],
)
def test_review_endpoint_gap_preserves_requirement_bounds(tmp_path, before, after, comparison):
    path = fixtures.build_review_inline_control(tmp_path / "endpoint.docx", before, after)
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    (result,) = verify_document(document, (_high_voltage_item(),)).results
    assert document.coverage is Coverage.LIMITED
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is comparison
    phrase = next(e for e in result.evidence if e.match_type is MatchType.EXACT)
    assert phrase.matched_span == (0, 2)
    assert phrase.requirement_span == (0, 6)
    assert phrase.comparison_state is comparison
    (block,) = document.blocks
    assert block.text_gaps == (len(before),)
    assert [(run.text, run.start_offset, run.end_offset) for run in block.runs] == [
        (text, start, start + len(text))
        for text, start in ((before, 0), (after, len(before)))
        if text
    ]
    assert path.read_bytes() == original


def test_review_endpoint_gap_only_truncates_the_last_requirement(tmp_path):
    text = "开启高压输出 关闭备用输出 "
    document = import_document(
        fixtures.build_review_inline_control(tmp_path / "pair.docx", text, "")
    )
    assert isinstance(document, Document)
    backup = CheckItem(
        item_id="backup",
        code="BK",
        name="备用控制",
        detection_phrase="关闭",
        expected_description="关闭备用输出",
    )
    first, last = verify_document(document, (_high_voltage_item(), backup)).results
    assert first.comparison_state is ComparisonState.SAME
    assert last.comparison_state is ComparisonState.NOT_COMPARED
    assert first.status is last.status is CheckStatus.CONFIGURED
    assert [
        e.requirement_span
        for result in (first, last)
        for e in result.evidence
        if e.match_type is MatchType.EXACT
    ] == [(0, 6), (7, 13)]
    assert document.blocks[0].text_gaps == (14,)


@pytest.mark.parametrize("following", ["", "下一句"])
def test_review_endpoint_gap_after_identity_with_sentence_terminator(tmp_path, following):
    from dataclasses import replace

    requirement = "开启高压输出。"
    path = fixtures.build_review_inline_control(tmp_path / "complete.docx", requirement, following)
    document = import_document(path)
    assert isinstance(document, Document)
    item = replace(
        _high_voltage_item(), detection_phrase=requirement, expected_description=requirement
    )
    (result,) = verify_document(document, (item,)).results
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.SAME


def test_omission_at_decimal_point_does_not_close_requirement(tmp_path):
    from dataclasses import replace

    prefix = "设为2."
    document = import_document(
        fixtures.build_review_inline_control(tmp_path / "decimal.docx", prefix, "5V")
    )
    assert isinstance(document, Document)
    item = replace(_high_voltage_item(), detection_phrase=prefix, expected_description=prefix)
    (result,) = verify_document(document, (item,)).results
    assert result.status is CheckStatus.CONFIGURED
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    hit = next(e for e in result.evidence if e.match_type is MatchType.EXACT)
    assert hit.requirement_span == (0, 4)
    assert hit.comparison_blocker == "requirement-span-association-uncertain"


@pytest.mark.parametrize("leading", [True, False])
def test_review_endpoint_gap_in_gn_heading_requires_review(tmp_path, leading):
    heading = "GN36：票机延时退电功能"
    path = fixtures.build_review_inline_control(
        tmp_path / "heading.docx",
        "" if leading else heading,
        heading if leading else "",
        gn_heading=True,
    )
    original = path.read_bytes()
    result = TestGNTableVerification._verify(path, "延时30min后允许输出")
    assert result.resolution is Resolution.UNRESOLVED
    assert result.review_reasons == ("uncertain-function-table",)
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert any(e.raw_text == heading for e in result.evidence)
    assert any(e.block_id == "t0r1c0:table-cell:p0" for e in result.evidence)
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("text", "expected", "requires_review"),
    [
        ("禁止开启高压输出", "开启高压输出", True),
        ("紧急状态； 禁止开启高压输出", "开启高压输出", True),
        ("禁止断电；开启高压输出", "开启高压输出", False),
        ("解除禁止后开启高压输出", "开启高压输出", False),
        ("解除禁止开启高压输出", "开启高压输出", False),
        ("禁止 开启高压输出", "开启高压输出", False),
        ("禁止开启高压输出", "禁止开启高压输出", False),
    ],
)
def test_review_leading_prohibition_policy(tmp_path, text, expected, requires_review) -> None:
    from dataclasses import replace

    document = import_document(fixtures.build_review_prohibition(tmp_path / "negation.docx", text))
    assert isinstance(document, Document)
    item = replace(
        _high_voltage_item(),
        detection_phrase="禁止开启" if expected.startswith("禁止") else "开启",
        expected_description=expected,
    )
    (result,) = verify_document(document, (item,)).results
    if requires_review:
        assert result.status is None
        assert result.review_reasons == ("leading-prohibition",)
        assert result.comparison_state is ComparisonState.NOT_COMPARED
    else:
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
    start = text.index(item.detection_phrase)
    assert any(
        e.raw_text == text and e.requirement_span == (start, len(text))
        for e in result.evidence
        if e.match_type is MatchType.EXACT
    )


@pytest.mark.parametrize("heading_struck", [True, None])
def test_review_inactive_heading_cannot_supply_only_identity(tmp_path, heading_struck) -> None:
    expected = "延时30min后允许输出"
    path = fixtures.build_gn_description_runs(
        tmp_path / "gn.docx",
        ((expected, False),),
        heading_struck=heading_struck,
        row_name="无标识",
    )
    result = TestGNTableVerification._verify(path, expected)
    assert result.status is None
    assert result.resolution is Resolution.UNRESOLVED
    assert result.comparison_state is ComparisonState.NOT_COMPARED
    assert any(e.raw_text == "GN36：票机延时退电功能" for e in result.evidence)
    assert any(e.raw_text == expected for e in result.evidence)


@pytest.mark.parametrize("stage", ["_collect_candidates", "_classify"])
def test_review_cancellation_after_candidate_checkpoint(tmp_path, monkeypatch, stage) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from design_requirement_checker import matching

    document = import_document(fixtures.build_review_prohibition(tmp_path / "cancel.docx"))
    assert isinstance(document, Document)
    entered = Event()
    release = Event()
    cancelled = Event()
    original = getattr(matching, stage)

    def hold_stage(*args):
        returned = original(*args)
        entered.set()
        assert release.wait(5)
        return returned

    monkeypatch.setattr(matching, stage, hold_stage)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            verify_document, document, (_high_voltage_item(),), cancelled.is_set
        )
        try:
            assert entered.wait(5)
            cancelled.set()
        finally:
            release.set()
        outcome = future.result(timeout=5)
    assert outcome.state is VerificationState.CANCELLED
    assert outcome.results == ()


def test_review_duplicate_item_identity_fails_verification_without_cross_association(tmp_path):
    from dataclasses import replace

    document = import_document(fixtures.build_review_prohibition(tmp_path / "same-id.docx"))
    assert isinstance(document, Document)
    a = _high_voltage_item()
    b = replace(a, code="B", name="低压控制", detection_phrase="关闭低压", expected_description="")
    outcome = verify_document(document, (a, b))
    assert outcome.state is VerificationState.FAILED
    assert outcome.results == ()


@pytest.mark.parametrize("already_saved", [False, True])
@pytest.mark.parametrize("next_action", ["reassign", "retire"])
def test_review_interrupted_legacy_intent_does_not_strand_ordinary_save(
    f11_legacy_root, monkeypatch, already_saved, next_action
) -> None:
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, legacy_backup, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    legacy_backup.write_bytes(raw.replace(b"keep", b"prior"))
    source_before = _pair_snapshot(legacy)
    app.initialize_market_catalog()
    candidate = app.inspect_legacy_baseline()

    def interrupt(target, intent):
        # Crash after durable staging, before the no-replace target install.
        assert store._staged_legacy_path(target).read_bytes() == raw
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, "IT")
    assert app.recover_legacy_assignment().status.value == "pending"
    assert _pair_snapshot(italy) == (None, None)

    first = CheckItem("it-1", "I1", "Italy", "保存的意大利条款")
    second = CheckItem("it-2", "I2", "Revision", "独立的意大利条款")
    if already_saved:
        # Recreate a workspace left by the previous desktop implementation.
        store.save_baseline(italy, (first,), "ordinary-italy")
        pair = _pair_snapshot(italy)
        assert app.recover_legacy_assignment().status.value == "none"
        assert _pair_snapshot(italy) == pair
        first_id = "ordinary-italy"
    else:
        first_id = app.save_market_baseline("IT", (first,))
        assert app.recover_legacy_assignment().status.value == "none"
    reopened = app.load_market_baseline("IT")
    assert reopened.items == (first,) and reopened.baseline_id == first_id
    assert app.save_market_baseline("IT", (second,), expected=reopened) == first_id
    italy_saved = _pair_snapshot(italy)

    if next_action == "reassign":
        receipt = app.assign_legacy_baseline(candidate, "UK")
        assert receipt.status.value == "completed"
        assert app.recover_legacy_assignment() == receipt
        assert _pair_snapshot(uk) == (raw, None)
        assert _pair_snapshot(italy) == italy_saved
    else:
        confirmation = app.prepare_market_deletion("IT")
        result = app.delete_market(confirmation)
        assert result.catalog.selected_market == "UK"
        assert _pair_snapshot(italy) == (None, None)
        assert _pair_snapshot(uk) == (None, None)
    assert _pair_snapshot(legacy) == source_before


@pytest.mark.parametrize("retire_before_retry", [False, True])
def test_review_completed_legacy_witness_cleanup_is_retryable(
    f11_legacy_root, monkeypatch, retire_before_retry
) -> None:
    from pathlib import Path

    from design_requirement_checker import application as app

    legacy, legacy_backup, italy, _, raw = f11_legacy_root
    legacy.write_bytes(raw)
    legacy_backup.write_bytes(raw.replace(b"keep", b"prior"))
    source_before = _pair_snapshot(legacy)
    app.initialize_market_catalog()
    witness = italy.with_name(".legacy-copy")
    unlink = Path.unlink

    def deny_witness(path, *args, **kwargs):
        if path == witness:
            raise PermissionError("injected witness unlink failure")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_witness)
        receipt = app.assign_legacy_baseline(app.inspect_legacy_baseline(), "IT")
        assert receipt.status.value == "completed"
        assert witness.read_bytes() == raw
        if retire_before_retry:
            cleanup = app.delete_market(app.prepare_market_deletion("IT"))
            assert cleanup.catalog.legacy_assignment == receipt
            assert not italy.exists()

    assert app.retry_market_cleanup().cleanup_errors == ()
    assert not witness.exists()
    assert app.recover_legacy_assignment() == receipt
    assert _pair_snapshot(legacy) == source_before
    assert italy.exists() is not retire_before_retry
    assert (
        app.assign_legacy_baseline(app.inspect_legacy_baseline(), "UK").status.value == "conflict"
    )


def test_review_cancel_after_table_association_skips_classification(tmp_path, monkeypatch):
    from threading import Event

    from design_requirement_checker import matching

    document = import_document(fixtures.build_review_prohibition(tmp_path / "cancel-assoc.docx"))
    assert isinstance(document, Document)
    cancelled = Event()
    original = matching._associate_table_descriptions
    classified = []
    classify = matching._classify

    def cancel_after_association(*args):
        matches = original(*args)
        cancelled.set()
        return matches

    def observe_classification(*args):
        classified.append(True)
        return classify(*args)

    monkeypatch.setattr(matching, "_associate_table_descriptions", cancel_after_association)
    monkeypatch.setattr(matching, "_classify", observe_classification)
    outcome = verify_document(document, (_high_voltage_item(),), cancelled.is_set)
    assert outcome.state is VerificationState.CANCELLED
    assert not classified


@pytest.mark.parametrize(
    "obstacle", ["unlink-denied", "unrecognized-bytes", "redirected", "foreign-link"]
)
def test_ordinary_save_preserves_pending_legacy_intent_until_stage_cleanup(
    f11_legacy_root, monkeypatch, obstacle
):
    from pathlib import Path

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, backup, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    backup.write_bytes(raw.replace(b"keep", b"prior"))
    original = _pair_snapshot(legacy)
    app.initialize_market_catalog()
    candidate = app.inspect_legacy_baseline()
    stage = italy.with_name(".legacy-copy")

    def interrupt_install(*args, **kwargs):
        assert stage.read_bytes() == raw and not italy.exists()
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store.os, "link", interrupt_install)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, "IT")
    intent = app.current_market_catalog().legacy_assignment
    assert intent.status.value == "pending" and intent.candidate == candidate
    unlink = Path.unlink

    def refuse_unlink(path, *args, **kwargs):
        if path == stage:
            raise PermissionError("witness still in use")
        return unlink(path, *args, **kwargs)

    item = CheckItem("it-1", "I1", "Italy", "已保存条款")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse_unlink)
        with pytest.raises(OSError, match="witness still in use"):
            app.save_market_baseline("IT", (item,))
    with monkeypatch.context() as patch:
        expected_stage = raw
        if obstacle == "unlink-denied":
            patch.setattr(Path, "unlink", refuse_unlink)
        elif obstacle == "unrecognized-bytes":
            expected_stage = b"unrelated bytes"
            stage.write_bytes(expected_stage)
        elif obstacle == "foreign-link":
            stage.rename(stage.with_name("original-stage"))
            stage.hardlink_to(legacy)
            assert stage.samefile(legacy) and not stage.samefile(stage.with_name("original-stage"))
        else:
            stage.rename(stage.with_name("original-stage"))
            try:
                stage.symlink_to(legacy)  # same digest, different owner
            except OSError:
                pytest.skip("creating a file symlink requires privileges on this host")
        with pytest.raises(OSError, match="IT"):
            app.save_market_baseline("IT", (item,))
        assert app.initialize_market_catalog().legacy_assignment == intent
        assert app.recover_legacy_assignment() == intent
        for destination in ("IT", "UK"):
            assert app.assign_legacy_baseline(candidate, destination).status.value == "error"
            assert app.current_market_catalog().legacy_assignment == intent
        assert stage.is_symlink() is (obstacle == "redirected")
        assert stage.read_bytes() == expected_stage
        assert _pair_snapshot(italy) == _pair_snapshot(uk) == (None, None)

    if obstacle == "foreign-link":
        assert stage.samefile(legacy)
        stage.with_name("original-stage").replace(stage)
    if obstacle == "redirected":
        stage.unlink()
        stage.with_name("original-stage").rename(stage)
    if obstacle == "unrecognized-bytes":
        stage.write_bytes(raw)  # restore the candidate the durable intent identifies
    app.save_market_baseline("IT", (item,))
    assert app.load_market_baseline("IT").items == (item,)
    assert not stage.exists() and app.current_market_catalog().legacy_assignment is None
    receipt = app.assign_legacy_baseline(candidate, "UK")
    assert receipt.status.value == "completed" and _pair_snapshot(uk) == (raw, None)
    retired = app.delete_market(app.prepare_market_deletion("IT"))
    assert retired.cleanup_errors == () and _pair_snapshot(italy) == (None, None)
    assert app.recover_legacy_assignment() == receipt
    assert _pair_snapshot(legacy) == original


def test_fresh_assignment_preserves_unowned_legacy_stage(f11_legacy_root):
    from design_requirement_checker import application as app

    legacy, _, italy, _, raw = f11_legacy_root
    legacy.write_bytes(raw)
    catalog = app.initialize_market_catalog()
    stage = italy.with_name(".legacy-copy")
    stage.parent.mkdir()
    stage.write_bytes(raw)  # digest alone does not give a fresh intent ownership
    result = app.assign_legacy_baseline(app.inspect_legacy_baseline(), "IT")
    assert result.status.value == "conflict" and str(stage) in result.detail
    assert stage.read_bytes() == raw and not italy.exists()
    assert app.current_market_catalog() == catalog


@pytest.mark.parametrize("operation", ["save", "reassign", "recover", "active", "retired"])
def test_legacy_stage_requires_original_physical_file(f11_legacy_root, monkeypatch, operation):
    from pathlib import Path

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, backup, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    backup.write_bytes(raw.replace(b"keep", b"previous"))
    original = _pair_snapshot(legacy)
    stage = italy.with_name(".legacy-copy")
    app.initialize_market_catalog()
    candidate = app.inspect_legacy_baseline()
    unlink = Path.unlink

    def deny_unlink(path, *args, **kwargs):
        if path == stage:
            raise PermissionError("held")
        return unlink(path, *args, **kwargs)

    def deny_install(*args, **kwargs):
        raise OSError("install blocked")

    completed = operation in ("active", "retired")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_unlink)
        if not completed:
            patch.setattr(store.os, "link", deny_install)
        result = app.assign_legacy_baseline(candidate, "IT")
        assert result.status.value == ("completed" if completed else "error")
        if not completed:
            with pytest.raises(OSError, match="held"):
                app.save_market_baseline("IT", ())
    recorded = app.current_market_catalog().legacy_assignment
    kept = stage.rename(stage.with_name("kept"))
    stage.write_bytes(raw)
    assert not stage.samefile(kept) and stage.stat().st_nlink == 1
    foreign = stage.stat()
    if operation == "recover":
        italy.hardlink_to(stage)
        assert app.recover_legacy_assignment().status.value == "conflict"
    elif operation == "save":
        with pytest.raises(OSError, match="Cannot confirm"):
            app.save_market_baseline("IT", ())
    elif operation == "reassign":
        assert app.assign_legacy_baseline(candidate, "UK").status.value == "error"
    else:
        if operation == "retired":
            app.delete_market(app.prepare_market_deletion("IT"))
        assert app.retry_market_cleanup().cleanup_errors
    assert stage.read_bytes() == kept.read_bytes() == raw
    assert store.os.path.samestat(foreign, stage.stat())
    assert app.initialize_market_catalog().legacy_assignment == recorded
    assert _pair_snapshot(legacy) == original and _pair_snapshot(uk) == (None, None)
    assert _pair_snapshot(italy) == ((raw if operation in ("active", "recover") else None), None)


@pytest.mark.parametrize("state", ["empty", "staged", "installed", "completed"])
def test_legacy_assignment_without_stage_identity(f11_legacy_root, state):
    import hashlib
    import json

    from design_requirement_checker import application as app

    legacy, _, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    italy.parent.mkdir(parents=True)
    stage = italy.with_name(".legacy-copy")
    if state != "empty":
        stage.write_bytes(raw)
    if state in ("installed", "completed"):
        italy.hardlink_to(stage)
    old = {
        "schemaVersion": 1,
        "selectedMarketId": "UK",
        "legacyAssignment": {
            "status": "completed" if state == "completed" else "pending",
            "marketId": "IT",
            "source": "primary",
            "baselineId": "legacy-baseline",
            "itemCount": 1,
            "sha256": hashlib.sha256(raw).hexdigest(),
        },
    }
    workspace = italy.parent.parent / "workspace.json"
    workspace.write_text(json.dumps(old))
    original = workspace.read_bytes()
    record = app.initialize_market_catalog().legacy_assignment
    result = app.recover_legacy_assignment()
    if state == "empty":
        assert result.status.value == "pending"
        assert app.assign_legacy_baseline(app.inspect_legacy_baseline(), "IT").status.value == (
            "completed"
        )
    else:
        expected = {"staged": "pending", "installed": "conflict", "completed": "completed"}
        assert result.status.value == expected[state]
        assert app.inspect_market_cleanup()[1]
        assert app.retry_market_cleanup().cleanup_errors
        assert app.current_market_catalog().legacy_assignment == record
        assert stage.read_bytes() == raw
        if state == "staged":
            with pytest.raises(OSError, match="Cannot confirm"):
                app.save_market_baseline("IT", ())
        else:
            assert stage.samefile(italy)
    assert workspace.read_bytes() == original and legacy.read_bytes() == raw and not uk.exists()


@pytest.mark.parametrize("fail_at", [1, 2])
def test_market_save_single_primary_failure_never_adopts_backup_id(
    f11_legacy_root, monkeypatch, fail_at
):
    from pathlib import Path

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    _, _, _, path, _ = f11_legacy_root
    app.initialize_market_catalog()
    store.save_baseline(path, (), "previous")
    store.save_baseline(path, (), "current")
    before = _pair_snapshot(path)
    saved = app.load_market_baseline("UK")
    read = Path.read_bytes
    calls = 0

    def once(file):
        nonlocal calls
        if file == path:
            calls += 1
            if calls == fail_at:
                raise PermissionError("transient read")
        return read(file)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", once)
        with pytest.raises((OSError, app.MarketBaselineSnapshotUnconfirmed)):
            app.save_market_baseline("UK", (), expected=saved)
    assert calls >= fail_at
    assert _pair_snapshot(path) == before
    assert app.save_market_baseline("UK", (), expected=saved) == "current"


@pytest.mark.parametrize("moved", [False, True])
@pytest.mark.parametrize("role", ["primary", "backup"])
def test_legacy_install_cannot_become_independent_by_losing_stage(
    f11_legacy_root, monkeypatch, moved, role
):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy, backup, italy, uk, raw = f11_legacy_root
    legacy.write_bytes(raw)
    backup.write_bytes(raw.replace(b"keep", b"old"))
    original = _pair_snapshot(legacy)
    app.initialize_market_catalog()
    candidate = app.inspect_legacy_baseline()
    publish = store._publish_legacy_copy

    def stop(*args):
        publish(*args)
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", stop)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, "IT")
    intent = app.current_market_catalog().legacy_assignment
    stage = italy.with_name(".legacy-copy")
    assert stage.samefile(italy)
    if moved:
        stage.rename(stage.with_name("moved"))
    else:
        stage.unlink()
    member = italy if role == "primary" else italy.rename(italy.with_suffix(".json.bak"))
    member.write_bytes(b'{"schemaVersion":1,"baselineId":"edited","items":[]}')
    before = _pair_snapshot(italy)
    assert app.recover_legacy_assignment().status.value == "conflict"
    assert app.assign_legacy_baseline(candidate, "UK").status.value == "conflict"
    with pytest.raises(ValueError, match="Occupied destination"):
        app.save_market_baseline("IT", ())
    assert app.current_market_catalog().legacy_assignment == intent
    assert _pair_snapshot(legacy) == original and _pair_snapshot(italy) == before
    assert _pair_snapshot(uk) == (None, None)


@pytest.mark.parametrize(
    "condition", ["missing-id", "changed-volume", "linked", "old-moved", "old-removed"]
)
def test_pending_legacy_needs_positive_evidence_of_independent_save(
    f11_legacy_root, monkeypatch, condition
):
    from dataclasses import replace
    from pathlib import Path
    from types import SimpleNamespace

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    root, backup, target, uk, raw = f11_legacy_root
    root.write_bytes(raw)
    backup.write_bytes(raw.replace(b"keep", b"prior"))
    original = _pair_snapshot(root)
    app.initialize_market_catalog()
    candidate = app.inspect_legacy_baseline()
    publish = store._publish_legacy_copy

    def interrupt(*args):
        if condition != "linked":
            publish(*args)
        raise _SimulatedInterruption

    with monkeypatch.context() as patch:
        patch.setattr(store, "_publish_legacy_copy", interrupt)
        with pytest.raises(_SimulatedInterruption):
            app.assign_legacy_baseline(candidate, "IT")
    catalog = app.current_market_catalog()
    intent = catalog.legacy_assignment
    stage = target.with_name(".legacy-copy")
    if condition.startswith("old-"):
        intent = replace(intent, stage_identity=None, install_token=None)
        store.commit_market_catalog(root, catalog, replace(catalog, legacy_assignment=intent))
    if condition == "linked":
        store.save_baseline(target, (), "other")
        target.with_name("external").hardlink_to(target)
    else:
        if condition == "old-moved":
            stage.rename(stage.with_name("moved"))
        else:
            stage.unlink()
        target.write_bytes(b'{"schemaVersion":1,"baselineId":"edited","items":[]}')
    before = _pair_snapshot(target)
    lstat = Path.lstat

    def uncertain(path):
        entry = lstat(path)
        if path == target and condition in ("missing-id", "changed-volume"):
            return SimpleNamespace(
                st_dev=entry.st_dev + int(condition == "changed-volume"),
                st_ino=0 if condition == "missing-id" else entry.st_ino,
                st_mode=entry.st_mode,
                st_nlink=entry.st_nlink,
            )
        return entry

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", uncertain)
        assert app.recover_legacy_assignment().status.value == "conflict"
        assert app.assign_legacy_baseline(candidate, "UK").status.value == "conflict"
    assert app.current_market_catalog().legacy_assignment == intent
    assert _pair_snapshot(target) == before and _pair_snapshot(root) == original
    assert _pair_snapshot(uk) == (None, None)
    if condition == "linked":
        assert stage.read_bytes() == raw and target.samefile(target.with_name("external"))


@pytest.mark.parametrize("location", ["body", "hyperlink", "cell"])
@pytest.mark.parametrize(
    ("kind", "warning"),
    [
        ("customXml", "custom-xml-content-excluded"),
        ("object", "embedded-object-excluded"),
        ("ruby", "ruby-content-excluded"),
        ("pgNum", "generated-text-excluded"),
        ("dayLong", "generated-text-excluded"),
        ("dayShort", "generated-text-excluded"),
        ("monthLong", "generated-text-excluded"),
        ("monthShort", "generated-text-excluded"),
        ("yearLong", "generated-text-excluded"),
        ("yearShort", "generated-text-excluded"),
        ("sym", "symbol-excluded"),
        ("same-run", "symbol-excluded"),
        ("drawing", "drawing-content-excluded"),
        ("pict", "drawing-content-excluded"),
        ("math", "math-content-excluded"),
        ("markers", "field-code-content-excluded"),
        ("field", "field-code-content-excluded"),
    ],
)
def test_inline_omission_prevents_false_identity(tmp_path, location, kind, warning):
    path = fixtures.build_inline_omission(tmp_path / "gap.docx", kind, location, "AL", "ARM")
    original = path.read_bytes()
    document = import_document(path)
    assert isinstance(document, Document)
    item = CheckItem("alarm", "A", "Alert", "ALARM")
    (result,) = verify_document(document, (item,)).results
    assert result.status is CheckStatus.MISSING
    assert not result.evidence
    assert document.coverage is Coverage.LIMITED
    assert document.warnings == (warning,)
    assert document.limited_table_indices == ({0} if location == "cell" else set())
    (block,) = document.blocks
    assert block.text == "ALARM"
    assert block.text_gaps == (2,)
    assert [(r.text, r.start_offset, r.end_offset) for r in block.runs] == [
        ("AL", 0, 2),
        ("ARM", 2, 5),
    ]
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "kind", ["customXml", "object", "sym", "same-run", "math", "markers", "drawing", "pict"]
)
def test_inline_omission_splits_description_but_keeps_both_intact_hits(tmp_path, kind):
    path = fixtures.build_inline_omission(
        tmp_path / "requirements.docx", kind, "body", "开启高压输出。开启", "高压输出。开启高压输出"
    )
    document = import_document(path)
    assert isinstance(document, Document)
    (result,) = verify_document(document, (_high_voltage_item(),)).results
    assert result.status is CheckStatus.CONFIGURED
    assert [
        (e.matched_span, e.comparison_state)
        for e in result.evidence
        if e.match_type is MatchType.EXACT
    ] == [
        ((0, 2), ComparisonState.SAME),
        ((7, 9), ComparisonState.NOT_COMPARED),
        ((14, 16), ComparisonState.SAME),
    ]


@pytest.mark.parametrize("location", ["body", "hyperlink", "cell"])
@pytest.mark.parametrize("kind", ["customXml", "object", "text", "direct-object"])
def test_compatibility_gap_blocks_identity_and_preserves_offsets(tmp_path, location, kind):
    path = fixtures.build_compatibility_gap(tmp_path / "gap.docx", kind, location, "AL", "ARM")
    original = path.read_bytes()
    doc = import_document(path)
    assert isinstance(doc, Document)
    (result,) = verify_document(doc, (CheckItem("alarm", "A", "Alert", "ALARM"),)).results
    assert result.status is CheckStatus.MISSING
    assert not result.evidence
    assert doc.coverage is Coverage.LIMITED
    if kind != "direct-object":
        assert "alternate-content-excluded" in doc.warnings
    if kind == "customXml":
        assert "custom-xml-content-excluded" in doc.warnings
    if kind in ("object", "direct-object"):
        assert "embedded-object-excluded" in doc.warnings
    assert doc.limited_table_indices == ({0} if location == "cell" else set())
    (block,) = doc.blocks
    assert block.text == "ALARM"
    assert block.text_gaps == (2,)
    assert [(r.text, r.start_offset, r.end_offset) for r in block.runs] == [
        ("AL", 0, 2),
        ("ARM", 2, 5),
    ]
    assert path.read_bytes() == original


@pytest.mark.parametrize("kind", ["customXml", "object"])
def test_compatibility_gap_interrupts_only_the_middle_description(tmp_path, kind):
    path = fixtures.build_compatibility_gap(
        tmp_path / "descriptions.docx", kind, "body", "开启高压输出。开启高", "压输出。开启高压输出"
    )
    doc = import_document(path)
    assert isinstance(doc, Document)
    (result,) = verify_document(doc, (_high_voltage_item(),)).results
    assert result.status is CheckStatus.CONFIGURED
    assert [
        (e.matched_span, e.requirement_span, e.comparison_state)
        for e in result.evidence
        if e.match_type is MatchType.EXACT
    ] == [
        ((0, 2), (0, 6), ComparisonState.SAME),
        ((7, 9), (7, 10), ComparisonState.NOT_COMPARED),
        ((14, 16), (14, 20), ComparisonState.SAME),
    ]


@pytest.mark.parametrize("level", ["body", "paragraph", "row", "cell", "nested"])
def test_custom_xml_exclusion_preserves_supported_evidence(tmp_path, level):
    path = fixtures.build_block_gap(tmp_path / "wrapped.docx", level, "custom")
    document = import_document(path)
    assert isinstance(document, Document)
    hidden, intact = verify_document(
        document,
        (CheckItem("alarm", "A", "AlarmName", "ALARM"), CheckItem("keep", "K", "Visible", "KEEP")),
    ).results
    assert document.coverage is Coverage.LIMITED
    assert hidden.status is CheckStatus.MISSING and not hidden.evidence
    assert intact.status is CheckStatus.CONFIGURED
    (hit,) = intact.evidence
    assert hit.matched_span == (0, 4)
    assert hit.raw_text == "KEEP"


@pytest.mark.parametrize("position", ["before", "between", "after"])
@pytest.mark.parametrize("wrapper", ["customXml", "sdt"])
def test_gn_body_gap_only_interrupts_intervening_association(tmp_path, position, wrapper):
    path = fixtures.build_gn_body_gap(tmp_path / "section.docx", position, wrapper)
    result = TestGNTableVerification._verify(path)
    assert any(e.match_type is MatchType.FUNCTION_NAME for e in result.evidence)
    if position == "between":
        assert result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("uncertain-function-table",)
        assert result.comparison_state is ComparisonState.NOT_COMPARED
        assert all(e.match_type is not MatchType.TABLE_DESCRIPTION for e in result.evidence)
    else:
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
