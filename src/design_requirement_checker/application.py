"""Application coordination: import and deterministic verification.

Use cases here coordinate domain values, the DOCX adapter and the pure
matching rules without touching widgets. Baseline persistence and the Qt
review workspace are coordinated here as well (docs/plan.md, docs/spec.md).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from uuid import uuid4

from design_requirement_checker import baseline_store
from design_requirement_checker.baseline_store import (
    LegacyAssignmentResult as LegacyAssignmentResult,
)
from design_requirement_checker.baseline_store import (
    LegacyAssignmentStatus as LegacyAssignmentStatus,
)
from design_requirement_checker.baseline_store import (
    LegacyInspection as LegacyInspection,
)
from design_requirement_checker.baseline_store import MarketCatalog as MarketCatalog
from design_requirement_checker.baseline_store import (
    MarketCatalogCommitUnknown as MarketCatalogCommitUnknown,
)
from design_requirement_checker.baseline_store import MarketCleanupResult as MarketCleanupResult
from design_requirement_checker.baseline_store import MarketDeletion as MarketDeletion
from design_requirement_checker.baseline_store import MarketLockBusy as MarketLockBusy
from design_requirement_checker.baseline_store import (
    market_access_without_wait as market_access_without_wait,
)
from design_requirement_checker.docx_adapter import DocxReadError, read_document
from design_requirement_checker.domain import (
    CheckItem,
    CheckResult,
    Coverage,
    Document,
    DuplicateCheckItemIdError,
    require_unique_item_ids,
)
from design_requirement_checker.matching import VerificationCancelled, normalize
from design_requirement_checker.matching import verify as run_matching


@dataclass(frozen=True)
class ImportFailure:
    """An explicit import failure; never a silently empty document."""

    filename: str
    reason: str  # stable token, e.g. "unreadable-file"
    detail: str  # human-readable diagnostic from the adapter


def import_document(path: str | Path) -> Document | ImportFailure:
    """Import a local DOCX file into an immutable document snapshot.

    The file itself is never modified. Any read failure returns an explicit
    ImportFailure instead of raising or producing an empty document.
    """
    file_path = Path(path)
    try:
        return read_document(file_path)
    except DocxReadError as exc:
        return ImportFailure(filename=file_path.name, reason=exc.reason, detail=exc.detail)


class VerificationState(Enum):
    """Run lifecycle; cancelled/failed is never a completed missing report."""

    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True)
class VerificationOutcome:
    """The outcome of one verification run against one document snapshot.

    Results exist only for a COMPLETED run; coverage context is carried so
    presentation can keep absence claims scoped to the checked document.
    """

    document_id: str
    coverage: Coverage
    coverage_warnings: tuple[str, ...]
    state: VerificationState
    results: tuple[CheckResult, ...]

    def __post_init__(self) -> None:
        if self.state is not VerificationState.COMPLETED and self.results:
            raise ValueError("only a completed run may carry results")


def verify_document(
    document: Document,
    check_items: Sequence[CheckItem],
    cancel_check: Callable[[], bool] | None = None,
) -> VerificationOutcome:
    """Verify the enabled check items against a document snapshot.

    Disabled items produce no results. The matching engine checks cancellation
    before each (item, block) search, before association and classification,
    and before returning results; a cancelled run returns an
    explicit CANCELLED outcome with no results rather than a partial or
    all-MISSING completed report.
    """
    enabled = tuple(item for item in check_items if item.enabled)
    try:
        require_unique_item_ids(check_items)
        results = run_matching(document, enabled, cancel_check)
    except DuplicateCheckItemIdError:
        return VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=document.warnings,
            state=VerificationState.FAILED,
            results=(),
        )
    except VerificationCancelled:
        return VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=document.warnings,
            state=VerificationState.CANCELLED,
            results=(),
        )
    return VerificationOutcome(
        document_id=document.document_id,
        coverage=document.coverage,
        coverage_warnings=document.warnings,
        state=VerificationState.COMPLETED,
        results=results,
    )


# ---------------------------------------------------------------------------
# Baseline cross-item validation (Task 5, T5.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BaselineValidationIssue:
    """One validation error or warning.

    ``kind`` is a stable token like ``"duplicate-code"``, ``"duplicate-name"``,
    ``"phrase-collision"``, or ``"phrase-overlap"`` so presentation layers can
    render consistent messaging. ``item_ids`` lists the CheckItems involved.
    """

    kind: str
    message: str
    item_ids: tuple[str, ...]


@dataclass(frozen=True)
class BaselineValidationResult:
    """Errors and warnings from baseline-level validation."""

    errors: tuple[BaselineValidationIssue, ...]
    warnings: tuple[BaselineValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        return not self.errors


def validate_baseline(items: Sequence[CheckItem]) -> BaselineValidationResult:
    """Cross-item baseline validation (outside matching, outside persistence).

    Hard errors block save:

      - duplicate ``code`` across items

    Warnings surface but do not block save:

      - duplicate ``name`` across items
      - same or overlapping configured phrases (detection_phrase or alias
        text) across items, compared after the S6 normalize allowlist from
        ``matching.normalize``

    Disabled items are validated the same as enabled items — their presence
    in the persisted baseline is still meaningful. Duplicates inside the same
    item (e.g. detection_phrase equals an alias) are warned but do not block.

    Returns a deterministic, stable-order result.
    """
    errors: list[BaselineValidationIssue] = []
    warnings: list[BaselineValidationIssue] = []

    # --- Duplicate code (error) ---
    code_to_ids: dict[str, list[str]] = {}
    for item in items:
        code_to_ids.setdefault(item.code, []).append(item.item_id)
    for code, ids in code_to_ids.items():
        if len(ids) > 1:
            ids_sorted = tuple(sorted(ids))
            errors.append(
                BaselineValidationIssue(
                    kind="duplicate-code",
                    message=f"检查项编号重复：{code}，涉及 {len(ids)} 项",
                    item_ids=ids_sorted,
                )
            )

    # --- Duplicate name (warning) ---
    name_to_ids: dict[str, list[str]] = {}
    for item in items:
        name_to_ids.setdefault(item.name, []).append(item.item_id)
    for name, ids in name_to_ids.items():
        if len(ids) > 1:
            ids_sorted = tuple(sorted(ids))
            warnings.append(
                BaselineValidationIssue(
                    kind="duplicate-name",
                    message=f"功能名称重复：{name}，涉及 {len(ids)} 项",
                    item_ids=ids_sorted,
                )
            )

    # --- Phrase collisions and overlaps (warning) ---
    # Build per-item list of (normalized_phrase, raw_phrase, item_id, phrase_role)
    # phrase_role is "detection" or "alias-N" for distinguishing which slot it came from.
    phrases_per_item: dict[str, list[tuple[str, str, str]]] = {}
    for item in items:
        n_det = normalize(item.detection_phrase).text
        entries: list[tuple[str, str, str]] = [(n_det, item.detection_phrase, item.item_id)]
        for idx, alias in enumerate(item.aliases):
            n_alias = normalize(alias.text).text
            entries.append((n_alias, alias.text, item.item_id))
        phrases_per_item[item.item_id] = entries

    # Compare phrases across pairs of items (i1 < i2 to avoid double-count).
    item_ids_sorted = sorted(phrases_per_item.keys())
    seen_collision_pairs: set[tuple[str, ...]] = set()
    seen_overlap_pairs: set[tuple[str, ...]] = set()

    for idx_a in range(len(item_ids_sorted)):
        for idx_b in range(idx_a + 1, len(item_ids_sorted)):
            id_a = item_ids_sorted[idx_a]
            id_b = item_ids_sorted[idx_b]
            for n_a, raw_a, _ in phrases_per_item[id_a]:
                for n_b, raw_b, _ in phrases_per_item[id_b]:
                    if not n_a or not n_b:
                        continue
                    if n_a == n_b:
                        key = tuple(sorted((id_a, id_b)))
                        if key not in seen_collision_pairs:
                            seen_collision_pairs.add(key)
                            warnings.append(
                                BaselineValidationIssue(
                                    kind="phrase-collision",
                                    message=(
                                        f"检测短语重复：项 {id_a}（{raw_a!r}）"
                                        f"与项 {id_b}（{raw_b!r}）"
                                    ),
                                    item_ids=key,
                                )
                            )
                    elif n_a in n_b or n_b in n_a:
                        key = tuple(sorted((id_a, id_b)))
                        if key not in seen_overlap_pairs:
                            seen_overlap_pairs.add(key)
                            warnings.append(
                                BaselineValidationIssue(
                                    kind="phrase-overlap",
                                    message=(
                                        f"检测短语重叠：项 {id_a}（{raw_a!r}）"
                                        f"与项 {id_b}（{raw_b!r}）"
                                    ),
                                    item_ids=key,
                                )
                            )

    # Also warn same-item phrase duplicates (detection equals one of its aliases).
    for item in items:
        normalized_phrases_in_item: dict[str, str] = {}  # normalized → first raw
        n_det = normalize(item.detection_phrase).text
        if n_det:
            normalized_phrases_in_item[n_det] = item.detection_phrase
        for alias in item.aliases:
            n_a = normalize(alias.text).text
            if n_a and n_a in normalized_phrases_in_item:
                warnings.append(
                    BaselineValidationIssue(
                        kind="phrase-self-collision",
                        message=(
                            f"项 {item.item_id} 内部短语重复："
                            f"{normalized_phrases_in_item[n_a]!r} 与 {alias.text!r}"
                        ),
                        item_ids=(item.item_id,),
                    )
                )
            elif n_a:
                normalized_phrases_in_item[n_a] = alias.text

    # Stable deterministic ordering: errors first by item_ids, then warnings by kind
    # then item_ids.
    errors.sort(key=lambda e: (e.item_ids, e.kind))
    warnings.sort(key=lambda w: (w.kind, w.item_ids))

    return BaselineValidationResult(
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


# ---------------------------------------------------------------------------
# Baseline persistence lifecycle (Task 5, T5.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BaselineLoadResult:
    """Outcome of loading a baseline from disk."""

    items: tuple[CheckItem, ...] | None
    baseline_id: str | None
    source: str  # stable token from BaselineLoadSource
    error: str | None  # None when load succeeded
    damaged_files: baseline_store.BaselineFilePair | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def snapshot_unconfirmed(self) -> bool:
        return self.source in ("backup", "load-error") and self.damaged_files is None


def load_baseline_from(path: Path, *, observe_pair: bool = False) -> BaselineLoadResult:
    """Load a baseline snapshot from ``path``.

    Wraps :func:`baseline_store.load_baseline_with_provenance` and converts any persistent
    failure into an explicit error rather than propagating exceptions. On
    success returns the item tuple (immutable snapshot), baseline_id, and
    the source token indicating whether it came from primary or backup.

    Source tokens on failure:

      - ``unsupported-schema`` — file exists but schemaVersion is newer
        than this build understands (downgrade scenario, not a corrupt
        data case). Backup is NOT consulted.
      - ``load-error`` — generic load failure (corrupt + corrupt, OSError,
        etc.). May or may not have consulted backup depending on state.
    """
    from design_requirement_checker.baseline_store import (
        UnsupportedBaselineSchemaError,
        load_baseline_with_provenance,
    )

    try:
        read = load_baseline_with_provenance(Path(path))
    except UnsupportedBaselineSchemaError as exc:
        return BaselineLoadResult(
            items=None,
            baseline_id=None,
            source="unsupported-schema",
            error=str(exc),
        )
    except OSError as exc:
        return BaselineLoadResult(None, None, "load-error", str(exc))
    except ValueError as exc:
        loaded = BaselineLoadResult(None, None, "load-error", str(exc))
    else:
        loaded = BaselineLoadResult(read.items, read.baseline_id, read.source.value, None)
        if read.primary_unreadable:
            # A second successful read cannot verify the earlier fallback.
            return loaded
    if observe_pair and loaded.source in ("backup", "load-error"):
        try:
            return replace(loaded, damaged_files=baseline_store.observe_baseline_pair(path))
        except (OSError, ValueError):
            if loaded.source != "backup":
                raise
            # Keep an unconfirmed backup viewable, without authorizing a save.
    return loaded


def save_baseline_to(
    path: Path,
    items: Sequence[CheckItem],
    baseline_id: str,
) -> BaselineValidationResult:
    """Validate then persist a baseline snapshot.

    Validation errors raise :class:`ValueError` immediately — persistence
    is never attempted. Validation warnings do not block. Persistence
    errors (filesystem failure, atomic replace failure) also raise and
    leave the primary/backup untouched.

    The UI must decide to publish only after this returns successfully.
    """
    from design_requirement_checker.baseline_store import save_baseline

    validation = validate_baseline(items)
    if validation.errors:
        raise ValueError(
            "baseline validation errors block save: "
            + "; ".join(e.message for e in validation.errors)
        )

    save_baseline(Path(path), items, baseline_id)
    return validation


def _load_market_snapshot(path: Path) -> BaselineLoadResult:
    return load_baseline_from(path, observe_pair=True)


class MarketBaselineConflict(ValueError):
    """The loaded baseline no longer matches the current market baseline."""


class MarketBaselineSnapshotUnconfirmed(ValueError):
    """The loaded or current baseline could not be confirmed for saving."""


def load_market_baseline(market: str) -> BaselineLoadResult:
    try:
        with baseline_store.market_transaction() as legacy_path:
            workspace = (
                baseline_store.read_market_catalog(legacy_path) or baseline_store.MarketWorkspace()
            )
            path = baseline_store.managed_market_path(legacy_path, workspace, market)
            return _load_market_snapshot(path)
    except baseline_store.UnsupportedBaselineSchemaError as exc:
        return BaselineLoadResult(None, None, "unsupported-schema", str(exc))
    except (OSError, ValueError) as exc:
        return BaselineLoadResult(None, None, "load-error", str(exc))


def save_market_baseline(
    market: str,
    items: Sequence[CheckItem],
    *,
    replace_damaged: bool = False,
    expected: BaselineLoadResult | None = None,
) -> str:
    """Save to a market. Pass the loaded snapshot when saving an editor draft."""
    # Keep the lock through publication, but translate only preflight failures.
    # A later write error has different consequences for a confirmed review.
    with ExitStack() as transaction:
        try:
            legacy_path = transaction.enter_context(baseline_store.market_transaction())
            workspace = baseline_store.load_market_workspace(legacy_path)
            path = baseline_store.managed_market_path(legacy_path, workspace, market)
            current = _load_market_snapshot(path) if expected is not None else None
        except (OSError, ValueError) as exc:
            if expected is None:
                raise
            raise MarketBaselineSnapshotUnconfirmed(str(exc)) from exc
        if current is not None and expected is not None:
            if expected.snapshot_unconfirmed or current.snapshot_unconfirmed:
                raise MarketBaselineSnapshotUnconfirmed(market)
            if current != expected:
                raise MarketBaselineConflict(market)
        require_unique_item_ids(items)
        validation = validate_baseline(items)
        if validation.errors:
            raise ValueError("; ".join(error.message for error in validation.errors))
        baseline_store.reconcile_legacy_before_market_save(legacy_path, workspace, market)
        try:
            existing_id = baseline_store.load_baseline_with_provenance(
                path, for_save=True
            ).baseline_id
        except baseline_store.UnsupportedBaselineSchemaError:
            raise
        except ValueError:
            if not replace_damaged:
                raise
            existing_id = ""
        baseline_id = existing_id or str(uuid4())
        baseline_store.save_baseline(path, items, baseline_id)
        return baseline_id


def selected_market() -> str:
    with baseline_store.market_transaction() as legacy_path:
        return baseline_store.load_market_workspace(legacy_path).selected_market


def select_market(market: str) -> BaselineLoadResult:
    """Commit selection and read its baseline while still holding the same lock."""
    with baseline_store.market_transaction() as legacy_path:
        workspace = baseline_store.load_market_workspace(legacy_path)
        path = baseline_store.managed_market_path(legacy_path, workspace, market)
        if isinstance(workspace, MarketCatalog):
            baseline_store.commit_market_catalog(
                legacy_path, workspace, replace(workspace, selected_market=market)
            )
        else:
            baseline_store.save_market_workspace(
                legacy_path, replace(workspace, selected_market=market)
            )
        try:
            return _load_market_snapshot(path)
        except (OSError, ValueError) as exc:
            return BaselineLoadResult(None, None, "load-error", str(exc))


def inspect_legacy_baseline() -> LegacyInspection:
    try:
        with baseline_store.market_transaction() as legacy_path:
            return baseline_store.read_legacy_candidate(legacy_path)[0]
    except (OSError, ValueError) as exc:
        return LegacyInspection("load-error", error=str(exc))


def assign_legacy_baseline(candidate: LegacyInspection, destination: str) -> LegacyAssignmentResult:
    try:
        with baseline_store.market_transaction() as legacy_path:
            return baseline_store.assign_legacy_copy(legacy_path, candidate, destination)
    except (OSError, ValueError) as exc:
        return LegacyAssignmentResult(
            LegacyAssignmentStatus.ERROR, destination, candidate, str(exc)
        )


def recover_legacy_assignment() -> LegacyAssignmentResult:
    try:
        with baseline_store.market_transaction() as legacy_path:
            workspace = baseline_store.load_market_workspace(legacy_path)
            return baseline_store.recover_legacy_copy(legacy_path, workspace)
    except (OSError, ValueError) as exc:
        return LegacyAssignmentResult(LegacyAssignmentStatus.ERROR, detail=str(exc))


def initialize_market_catalog() -> MarketCatalog:
    with baseline_store.market_transaction() as legacy_path:
        return baseline_store.adopt_market_catalog(legacy_path)


def current_market_catalog() -> MarketCatalog:
    with baseline_store.market_transaction() as legacy_path:
        return baseline_store.require_market_catalog(legacy_path)


def add_market(display_name: str) -> MarketCatalog:
    with baseline_store.market_transaction() as legacy_path:
        return baseline_store.update_catalog_market(legacy_path, display_name)


def rename_market(market_id: str, display_name: str) -> MarketCatalog:
    with baseline_store.market_transaction() as legacy_path:
        return baseline_store.update_catalog_market(legacy_path, display_name, market_id=market_id)


def prepare_market_deletion(
    market_id: str, *, has_pending_draft: bool = False, current_market_id: str | None = None
) -> MarketDeletion:
    with baseline_store.market_transaction() as legacy_path:
        catalog = baseline_store.require_market_catalog(legacy_path)
        return baseline_store.prepare_deletion(
            legacy_path,
            catalog,
            market_id,
            has_pending_draft=has_pending_draft,
            current_market_id=current_market_id,
        )


def delete_market(
    confirmation: MarketDeletion,
    *,
    has_pending_draft: bool = False,
    current_market_id: str | None = None,
) -> MarketCleanupResult:
    with baseline_store.market_transaction() as legacy_path:
        catalog = baseline_store.require_market_catalog(legacy_path)
        return baseline_store.retire_market(
            legacy_path,
            catalog,
            confirmation,
            has_pending_draft=has_pending_draft,
            current_market_id=current_market_id,
        )


def inspect_market_cleanup() -> tuple[MarketCatalog, bool]:
    """Read catalog and outstanding cleanup together for the desktop controls."""
    with baseline_store.market_transaction() as legacy_path:
        catalog = baseline_store.require_market_catalog(legacy_path)
        return catalog, baseline_store.market_cleanup_pending(legacy_path, catalog)


def retry_market_cleanup() -> MarketCleanupResult:
    with baseline_store.market_transaction() as legacy_path:
        catalog = baseline_store.require_market_catalog(legacy_path)
        return baseline_store.clean_retired_markets(legacy_path, catalog)
