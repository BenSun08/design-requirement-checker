"""One local baseline's load, save and recovery.

Production JSON persistence following the validated contract from
docs/constitution.md §9 (persistence decision recorded in docs/plan.md §4).
This module owns serialization, strict deserialize validation, the
two-temp-file atomic-save algorithm, and backup recovery. It has no Qt
imports (``default_path`` does a lazy QStandardPaths lookup at call time
with a safe fallback for non-Qt contexts) and no imports from ``tests/``.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from design_requirement_checker.domain import (
    CheckItem,
    CheckItemAlias,
    Market,
    require_unique_item_ids,
)

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

# ---------------------------------------------------------------------------
# Schema identity
# ---------------------------------------------------------------------------

#: Current validated persistence schema version. Bump only after a schema
#: change and an explicit migration contract is approved.
SCHEMA_VERSION = 1


# ---------------------------------------------------------------------------
# Load source enum
# ---------------------------------------------------------------------------


class BaselineLoadSource(Enum):
    """Which file supplied the loaded baseline.

    ``NO_BASELINE`` means neither primary nor backup existed — normal first
    launch, not an error. ``PRIMARY`` and ``BACKUP`` carry no reliability
    claim; they only say which path produced the data.
    """

    NO_BASELINE = "no-baseline"
    PRIMARY = "primary"
    BACKUP = "backup"


class UnsupportedBaselineSchemaError(ValueError):
    """Raised when a persisted baseline has a schemaVersion we do not understand.

    Distinct from generic corrupt/invalid structure. A file with the wrong
    schema version must NOT trigger backup recovery — it signals a
    forward-compatibility or downgrade scenario that needs explicit user
    handling, not silent side-stepping.
    """


# ---------------------------------------------------------------------------
# Strict serialization helpers
# ---------------------------------------------------------------------------


def _item_to_dict(item: CheckItem) -> dict[str, Any]:
    """Convert one CheckItem to a JSON-compatible dict.

    Alias identity is preserved (each CheckItemAlias keeps its alias_id).
    """
    return {
        "item_id": item.item_id,
        "code": item.code,
        "name": item.name,
        "detection_phrase": item.detection_phrase,
        "category": item.category,
        "expected_description": item.expected_description,
        "enabled": item.enabled,
        "notes": item.notes,
        "aliases": [
            {"alias_id": a.alias_id, "text": a.text, "notes": a.notes} for a in item.aliases
        ],
    }


def _dict_to_item(data: dict[str, Any]) -> CheckItem:
    """Reconstruct one CheckItem from a JSON-like dict.

    Raises ``ValueError`` for every type/structure defect — never silently
    coerces corrupt data.
    """
    if not isinstance(data, dict):
        raise ValueError("item must be a JSON object")

    for field in (
        "item_id",
        "code",
        "name",
        "detection_phrase",
        "category",
        "expected_description",
        "notes",
    ):
        if field in data and not isinstance(data[field], str):
            raise ValueError(f"{field} must be a string")

    if "enabled" in data and not isinstance(data["enabled"], bool):
        raise ValueError("enabled must be a boolean")

    aliases_raw = data.get("aliases", ())
    if not isinstance(aliases_raw, (list, tuple)):
        raise ValueError("aliases must be a list")
    aliases_list: list[CheckItemAlias] = []
    for idx, a in enumerate(aliases_raw):
        if not isinstance(a, dict):
            raise ValueError(f"aliases[{idx}] must be an object")
        for field in ("alias_id", "text", "notes"):
            if field in a and not isinstance(a[field], str):
                raise ValueError(f"aliases[{idx}].{field} must be a string")
        aliases_list.append(
            CheckItemAlias(
                alias_id=a["alias_id"],
                text=a["text"],
                notes=a.get("notes", ""),
            )
        )
    aliases = tuple(aliases_list)

    return CheckItem(
        item_id=data["item_id"],
        code=data["code"],
        name=data["name"],
        detection_phrase=data["detection_phrase"],
        aliases=aliases,
        category=data.get("category", ""),
        expected_description=data.get("expected_description", ""),
        enabled=data.get("enabled", True),
        notes=data.get("notes", ""),
    )


def serialize_baseline(baseline_id: str, items: Sequence[CheckItem]) -> dict[str, Any]:
    """Produce the top-level JSON document shape."""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "baselineId": baseline_id,
        "items": [_item_to_dict(i) for i in items],
    }


def deserialize_baseline(data: dict[str, Any]) -> tuple[str, tuple[CheckItem, ...]]:
    """Reconstruct baseline_id and CheckItems from a top-level dict.

    Raises ``ValueError`` for every structural defect — never silently coerces
    corrupt data.
    """
    if not isinstance(data, dict):
        raise ValueError("baseline must be a JSON object")

    sv = data.get("schemaVersion")
    if sv is None:
        raise ValueError("missing schemaVersion")
    if type(sv) is not int:
        raise ValueError("schemaVersion must be an integer")
    if sv != SCHEMA_VERSION:
        raise UnsupportedBaselineSchemaError(
            f"unsupported schemaVersion: {sv} (expected {SCHEMA_VERSION})"
        )

    bid = data.get("baselineId")
    if not isinstance(bid, str) or not bid.strip():
        raise ValueError("baselineId must be a non-empty string")

    items_raw = data.get("items")
    if not isinstance(items_raw, list):
        raise ValueError("items must be a list")

    items: list[CheckItem] = []
    for idx, raw in enumerate(items_raw):
        try:
            item = _dict_to_item(raw)
        except KeyError as exc:
            raise ValueError(f"item[{idx}] missing field: {exc.args[0]}") from exc
        except (TypeError, ValueError) as exc:
            raise ValueError(f"item[{idx}] invalid: {exc}") from exc
        items.append(item)
    require_unique_item_ids(items)
    return bid, tuple(items)


# ---------------------------------------------------------------------------
# Save helpers
# ---------------------------------------------------------------------------


def _valid_for_rotation(path: Path) -> bool:
    """Only confirmed absence or readable corruption permits skipping a copy."""
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(entry.st_mode):
        raise OSError(f"Unexpected baseline file type: {path}")
    # An I/O error (even disappearance after lstat) must abort both replacements.
    return _try_load_file(path) is not None


def _phase_replace(src: str, dst: str, *, phase: int) -> None:
    """``os.replace`` wrapper tagged with a phase number for test injection.

    ``phase=1`` is the .bak replace; ``phase=2`` is the final primary replace.
    Production callers do not care about the tag — it lets tests monkeypatch
    this one function to inject failures at exactly one phase without
    blanket-patching ``os.replace`` everywhere.
    """
    os.replace(src, dst)


def save_baseline(
    primary_path: Path,
    items: Sequence[CheckItem],
    baseline_id: str,
) -> None:
    """Atomically save items to ``primary_path``.

    CORRECTED two-temp-file contract (never moves primary before installing
    the new primary):

      1. Create parent directory.
      2. Write new baseline to temp-new in same directory; flush + fsync.
      3. If existing primary is VALID (not corrupt):
           a. copy primary → temp-backup (copy, never move)
           b. flush + fsync temp-backup
           c. ``os.replace`` temp-backup → ``primary_path + ".bak"``
      4. ``os.replace`` temp-new → primary_path

    Critical edge case: when primary is corrupt/missing but ``.bak`` holds a
    valid recovered baseline, step 3 is SKIPPED — we never copy corrupt data
    into ``.bak`` because that would destroy the recoverable backup. Step 4
    still installs the new primary atomically, so the valid ``.bak`` remains
    recoverable if step 4 fails.

    Raises:
        OSError: on mkdir, write, fsync, or replace failures.
        UnsupportedBaselineSchemaError: when either existing file has a
            schemaVersion this build does not understand. The primary and
            backup are left byte-identical.
        ValueError: on validation defects in the serialized data shape,
            including an empty ``baseline_id`` — the persistence layer will
            never write an empty identity even if higher layers regress.
    """
    if not isinstance(baseline_id, str) or not baseline_id.strip():
        raise ValueError("baseline_id must be a non-empty string (not whitespace-only)")

    require_unique_item_ids(items)
    primary_path = Path(primary_path)
    backup_path = _backup_path(primary_path)
    dir_path = primary_path.parent
    dir_path.mkdir(parents=True, exist_ok=True)

    data = serialize_baseline(baseline_id, items)

    temp_new_path: str | None = None
    temp_bak_path: str | None = None
    try:
        # --- Phase 1: write new data ---
        fd, temp_new_path = tempfile.mkstemp(prefix=".tmp_new_", suffix=".json", dir=str(dir_path))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())

        # --- Phase 2: backup preparation (only if primary is VALID) ---
        primary_valid = _valid_for_rotation(primary_path)
        # Even an unused backup may be a newer format. Check before rotating the pair.
        _valid_for_rotation(backup_path)
        if primary_valid:
            fd2, temp_bak_path = tempfile.mkstemp(
                prefix=".tmp_bak_", suffix=".json", dir=str(dir_path)
            )
            os.close(fd2)
            with open(primary_path, "rb") as src_fh:
                with open(temp_bak_path, "wb") as dst_fh:
                    shutil.copyfileobj(src_fh, dst_fh)
                    dst_fh.flush()
                    os.fsync(dst_fh.fileno())
            _phase_replace(temp_bak_path, str(backup_path), phase=1)

        # --- Phase 3: install new primary ---
        _phase_replace(temp_new_path, str(primary_path), phase=2)

    except Exception:
        try:
            if temp_new_path is not None and os.path.exists(temp_new_path):
                os.unlink(temp_new_path)
        except OSError:
            pass
        try:
            if temp_bak_path is not None and os.path.exists(temp_bak_path):
                os.unlink(temp_bak_path)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Load helpers
# ---------------------------------------------------------------------------


def _try_load_file(path: Path) -> tuple[str, tuple[CheckItem, ...], bytes] | None:
    """Return checked baseline fields and the exact bytes, or None for corruption.

    Lets :class:`UnsupportedBaselineSchemaError` bubble so the caller can
    distinguish a forward-compatibility/downgrade scenario from mundane
    corruption. The caller decides whether I/O errors permit fallback.
    """
    raw = path.read_bytes()
    try:
        baseline_id, items = deserialize_baseline(json.loads(raw.decode("utf-8")))
        return baseline_id, items, raw
    except UnsupportedBaselineSchemaError:
        raise
    except ValueError:
        return None


@dataclass(frozen=True)
class BaselineRead:
    items: tuple[CheckItem, ...]
    baseline_id: str
    source: BaselineLoadSource
    path: Path | None = None
    sha256: str | None = None
    primary_unreadable: bool = False


def load_baseline(
    primary_path: Path,
) -> tuple[tuple[CheckItem, ...], str, BaselineLoadSource]:
    """Load baseline from ``primary_path`` with explicit recovery policy.

    Returns:
        ``(items, baseline_id, source)``

    Behavior:
      - Both missing → ``source=NO_BASELINE``, empty items, empty baseline_id.
      - Primary valid → ``source=PRIMARY``.
      - Primary missing/corrupt + backup valid → ``source=BACKUP``.
      - Primary exists with unsupported schemaVersion → raises
        :class:`UnsupportedBaselineSchemaError` (never silently falls back
        to backup — a forward-compatibility / downgrade scenario must be
        surfaced explicitly).
      - Primary corrupt + backup exists with unsupported schemaVersion →
        raises :class:`UnsupportedBaselineSchemaError` (no silent fallback
        to primary).
      - Both exist but neither is loadable → raises ``ValueError`` (generic
        corrupt/missing case, distinct from the compatibility error above).

    Never silently rewrites corrupt files.
    """
    loaded = load_baseline_with_provenance(primary_path)
    return loaded.items, loaded.baseline_id, loaded.source


def load_baseline_with_provenance(primary_path: Path, *, for_save: bool = False) -> BaselineRead:
    """Load using the normal recovery policy and identify the bytes actually read."""
    primary_path = Path(primary_path)
    backup_path = _backup_path(primary_path)
    read_error = None
    for path, source in (
        (primary_path, BaselineLoadSource.PRIMARY),
        (backup_path, BaselineLoadSource.BACKUP),
    ):
        try:
            loaded = _try_load_file(path)
        except OSError as exc:
            if isinstance(exc, FileNotFoundError) and not _occupied(path):
                continue
            if for_save:
                raise
            read_error = exc
            continue  # A readable backup is still available for review.
        if loaded is not None:
            baseline_id, items, raw = loaded
            return BaselineRead(
                items, baseline_id, source, path, _digest(raw), read_error is not None
            )

    if read_error is not None:
        raise read_error
    if not _occupied(primary_path) and not _occupied(backup_path):
        return BaselineRead((), "", BaselineLoadSource.NO_BASELINE)

    # Both exist but neither is valid.
    raise ValueError(
        f"both primary ({primary_path}) and backup ({backup_path}) are invalid or missing"
    )


# ---------------------------------------------------------------------------
# Default user-writable path
# ---------------------------------------------------------------------------


def default_path() -> Path:
    """Return the production baseline path: AppDataLocation / baseline.json.

    Does a lazy QStandardPaths lookup (requires a running QApplication) with a
    safe fallback to ``~/.design-requirement-checker/baseline.json`` for non-Qt
    contexts such as unit tests that have not set Qt test mode. Tests should
    prefer injecting an explicit temp path instead of relying on either the
    Qt path or the fallback.
    """
    try:
        from PySide6.QtCore import QStandardPaths  # noqa: PLC0415

        loc = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)  # type: ignore[attr-defined]
        if loc:
            return Path(loc) / "baseline.json"
    except Exception:
        pass
    return Path.home() / ".design-requirement-checker" / "baseline.json"


class MarketLockBusy(RuntimeError):
    """Another process currently owns the managed storage lock."""


_MARKET_LOCK_WAIT: ContextVar[bool] = ContextVar("market_lock_wait", default=True)


@contextmanager
def market_access_without_wait() -> Iterator[None]:
    """Use the same OS lock but return immediately on contention."""
    token = _MARKET_LOCK_WAIT.set(False)
    try:
        yield
    finally:
        _MARKET_LOCK_WAIT.reset(token)


@contextmanager
def market_transaction() -> Iterator[Path]:
    """Serialize managed access across processes sharing the application root."""
    legacy_path = default_path()
    markets = legacy_path.parent / "markets"
    if _redirected(markets):
        raise ValueError(f"Redirected markets directory: {markets}")
    markets.mkdir(parents=True, exist_ok=True)
    # The lock file stays in place so all callers lock the same file. Closing
    # the handle releases the lock, including when the process is interrupted.
    lock_path = markets / ".lock"
    if _redirected(lock_path):
        raise ValueError(f"Redirected market lock: {lock_path}")
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        wait = _MARKET_LOCK_WAIT.get()
        try:
            if sys.platform == "win32":
                mode = msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK
                msvcrt.locking(lock.fileno(), mode, 1)
            else:
                flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB
                fcntl.flock(lock.fileno(), flags)
        except OSError as exc:
            if not wait and exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise MarketLockBusy("Market storage is in use") from exc
            raise
        yield legacy_path


def market_baseline_path(legacy_path: Path, market: str) -> Path:
    return legacy_path.parent / "markets" / _market_id(market) / "baseline.json"


@dataclass(frozen=True)
class LegacyInspection:
    source: str
    baseline_id: str | None = None
    item_count: int | None = None
    digest: str | None = None
    error: str | None = None


class LegacyAssignmentStatus(Enum):
    NONE = "none"
    PENDING = "pending"
    COMPLETED = "completed"
    CONFLICT = "conflict"
    ERROR = "error"


@dataclass(frozen=True)
class LegacyAssignmentResult:
    status: LegacyAssignmentStatus
    destination: str | None = None
    candidate: LegacyInspection | None = None
    detail: str | None = None
    destination_name: str | None = None
    stage_identity: tuple[int, int, int] | None = None
    install_token: str | None = None


@dataclass(frozen=True)
class MarketWorkspace:
    selected_market: str = Market.UK
    legacy_assignment: LegacyAssignmentResult | None = None


@dataclass(frozen=True)
class MarketEntry:
    market_id: str
    display_name: str


@dataclass(frozen=True)
class RetiredMarket:
    market_id: str
    cleanup_state: str


@dataclass(frozen=True)
class MarketCatalog(MarketWorkspace):
    active_markets: tuple[MarketEntry, ...] = ()
    retired_markets: tuple[RetiredMarket, ...] = ()

    def require_market(self, market_id: str) -> MarketEntry:
        for market in self.active_markets:
            if market.market_id == market_id:
                return market
        raise ValueError(f"Market is not active: {market_id}")


@dataclass(frozen=True)
class _FileObservation:
    identity: tuple[int, int, int, int]
    digest: str


BaselineFilePair = tuple[_FileObservation | None, _FileObservation | None]


@dataclass(frozen=True)
class MarketDeletion:
    target: MarketEntry
    replacement: MarketEntry | None
    saved_item_count: int | None
    selected_market: str
    baseline_pair: BaselineFilePair


@dataclass(frozen=True)
class MarketCleanupResult:
    catalog: MarketCatalog
    cleanup_errors: tuple[str, ...] = ()


_INITIAL_MARKETS = (MarketEntry(Market.UK, "英国"), MarketEntry(Market.IT, "意大利"))


def _market_id(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid market ID")
    if value in (Market.UK, Market.IT):
        return Market(value)
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError("Invalid market ID") from None
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("Invalid market ID")
    return value


def _backup_path(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".bak")


def _occupied(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def read_legacy_candidate(legacy_path: Path) -> tuple[LegacyInspection, bytes | None]:
    for path, source in ((legacy_path, "primary"), (_backup_path(legacy_path), "backup")):
        try:
            raw = path.read_bytes()
            baseline_id, items = deserialize_baseline(json.loads(raw.decode("utf-8")))
        except UnsupportedBaselineSchemaError as exc:
            return LegacyInspection("unsupported-schema", error=str(exc)), None
        except (OSError, ValueError):
            continue
        return LegacyInspection(source, baseline_id, len(items), _digest(raw)), raw
    if not any(_occupied(path) for path in (legacy_path, _backup_path(legacy_path))):
        return LegacyInspection("no-baseline"), None
    return LegacyInspection("load-error", error=f"No usable legacy baseline at {legacy_path}"), None


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _workspace_path(legacy_path: Path) -> Path:
    return legacy_path.parent / "markets" / "workspace.json"


def _load_f11_workspace(legacy_path: Path, *, fallback_selection: bool = False) -> MarketWorkspace:
    path = _workspace_path(legacy_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if _occupied(path):
            raise
        return MarketWorkspace()
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int:
        raise ValueError("Invalid market workspace metadata")
    if data["schemaVersion"] != 1:
        raise ValueError("Unsupported market workspace schema")
    try:
        selected = Market(_market_id(data.get("selectedMarketId")))
    except ValueError:
        if not fallback_selection:
            raise
        selected = Market.UK
    assignment = _read_assignment(data.get("legacyAssignment", False), catalog=False)
    return MarketWorkspace(selected, assignment)


def _read_assignment(record: object, *, catalog: bool) -> LegacyAssignmentResult | None:
    if record is None:
        return None
    if not isinstance(record, dict):
        raise ValueError("Invalid legacy assignment record")
    status = LegacyAssignmentStatus(record.get("status"))
    source = record.get("source")
    baseline_id = record.get("baselineId")
    item_count = record.get("itemCount")
    digest = record.get("sha256")
    if (
        status not in (LegacyAssignmentStatus.PENDING, LegacyAssignmentStatus.COMPLETED)
        or source not in ("primary", "backup")
        or not isinstance(baseline_id, str)
        or not baseline_id.strip()
        or type(item_count) is not int
        or item_count < 0
        or not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
    ):
        raise ValueError("Invalid legacy assignment provenance")
    destination = _market_id(record.get("marketId"))
    if not catalog:
        destination = Market(destination)
    name = record.get("displayName")
    if catalog and status is LegacyAssignmentStatus.COMPLETED:
        if not isinstance(name, str) or not name or name.strip() != name:
            raise ValueError("Missing historical market name")
    elif name is not None:
        raise ValueError("Unexpected historical market name")
    identity = None
    if "stageIdentity" in record:
        fields = record["stageIdentity"]
        if (
            not isinstance(fields, list)
            or len(fields) != 3
            or any(type(value) is not int or value < 0 for value in fields)
            or not fields[1]
        ):
            raise ValueError("Invalid legacy staging identity")
        identity = (fields[0], fields[1], fields[2])
    token = record.get("installToken")
    if "installToken" in record and (
        identity is None or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token)
    ):
        raise ValueError("Invalid legacy installation token")
    return LegacyAssignmentResult(
        status,
        destination,
        LegacyInspection(source, baseline_id, item_count, digest),
        destination_name=name,
        stage_identity=identity,
        install_token=token,
    )


def _sync_directory(path: Path) -> None:
    if sys.platform != "win32":
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _rename_durably(source: Path, destination: Path, *, replace_existing: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
        move.restype = wintypes.BOOL
        flags = 0x8 | int(replace_existing)  # MOVEFILE_WRITE_THROUGH | MOVEFILE_REPLACE_EXISTING
        if not move(str(source), str(destination), flags):
            raise ctypes.WinError(ctypes.get_last_error())
    elif replace_existing:
        os.replace(source, destination)
    else:
        os.rename(source, destination)
    _sync_directory(destination.parent)


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as handle:
        temp_path = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        _rename_durably(temp_path, path, replace_existing=True)
    finally:
        temp_path.unlink(missing_ok=True)


def _workspace_payload(workspace: MarketWorkspace) -> dict[str, Any]:
    assignment = workspace.legacy_assignment
    record: dict[str, Any] | None = None
    if assignment is not None:
        assert assignment.candidate is not None and assignment.destination is not None
        record = {
            "status": assignment.status.value,
            "marketId": assignment.destination,
            "source": assignment.candidate.source,
            "baselineId": assignment.candidate.baseline_id,
            "itemCount": assignment.candidate.item_count,
            "sha256": assignment.candidate.digest,
        }
        if assignment.stage_identity is not None:
            record["stageIdentity"] = list(assignment.stage_identity)
        if assignment.install_token is not None:
            record["installToken"] = assignment.install_token
        if assignment.destination_name is not None:
            record["displayName"] = assignment.destination_name
    payload = {
        "schemaVersion": 1,
        "selectedMarketId": workspace.selected_market,
        "legacyAssignment": record,
    }
    if isinstance(workspace, MarketCatalog):
        payload["activeMarkets"] = [
            {"marketId": entry.market_id, "displayName": entry.display_name}
            for entry in workspace.active_markets
        ]
        payload["retiredMarkets"] = [
            {"marketId": entry.market_id, "cleanupState": entry.cleanup_state}
            for entry in workspace.retired_markets
        ]
    return payload


def _catalog_dir(legacy_path: Path) -> Path:
    return _workspace_path(legacy_path).parent / "catalog"


def _redirected(path: Path) -> bool:
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(entry.st_mode) or bool(
        getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _read_catalog(directory: Path) -> MarketCatalog:
    index = directory / "index.json"
    try:
        if _redirected(directory) or _redirected(index):
            raise ValueError("redirected catalog path")
        data = json.loads(index.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int:
            raise ValueError("invalid schema")
        if data["schemaVersion"] != 1:
            raise UnsupportedBaselineSchemaError("unsupported catalog schema")
        catalog = _decode_catalog(data)
        # Reconcile the visible namespace before using a catalog after a
        # prior publication or directory sync was interrupted.
        _sync_directory(directory)
        _sync_directory(directory.parent)
        return catalog
    except UnsupportedBaselineSchemaError:
        raise
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read market catalog at {index}: {exc}") from exc


def _decode_catalog(data: dict[str, Any]) -> MarketCatalog:
    selected = _market_id(data.get("selectedMarketId"))
    active_data, retired_data = data.get("activeMarkets"), data.get("retiredMarkets")
    if not isinstance(active_data, list) or not isinstance(retired_data, list):
        raise ValueError("invalid market membership")
    active: list[MarketEntry] = []
    retired: list[RetiredMarket] = []
    ids: set[str] = set()
    names: set[str] = set()
    for entry in active_data:
        if not isinstance(entry, dict):
            raise ValueError("invalid active market")
        market_id, name = _market_id(entry.get("marketId")), entry.get("displayName")
        if (
            market_id in ids
            or not isinstance(name, str)
            or not name
            or name.strip() != name
            or name.casefold() in names
        ):
            raise ValueError("invalid or duplicate active market")
        ids.add(market_id)
        names.add(name.casefold())
        active.append(MarketEntry(market_id, name))
    if selected not in ids:
        raise ValueError("selection does not identify an active market")
    active_ids = ids.copy()
    for entry in retired_data:
        if not isinstance(entry, dict):
            raise ValueError("invalid retired market")
        market_id = _market_id(entry.get("marketId"))
        state = entry.get("cleanupState")
        if market_id in ids or state not in ("pending", "complete"):
            raise ValueError("invalid or duplicate retired market")
        ids.add(market_id)
        retired.append(RetiredMarket(market_id, state))
    assignment = _read_assignment(data.get("legacyAssignment", False), catalog=True)
    if assignment is not None:
        allowed = active_ids if assignment.status is LegacyAssignmentStatus.PENDING else ids
        if assignment.destination not in allowed:
            raise ValueError("invalid legacy assignment destination")
    return MarketCatalog(selected, assignment, tuple(active), tuple(retired))


def load_market_workspace(legacy_path: Path) -> MarketWorkspace:
    return read_market_catalog(legacy_path) or _load_f11_workspace(legacy_path)


def read_market_catalog(legacy_path: Path) -> MarketCatalog | None:
    catalog = _catalog_dir(legacy_path)
    return _read_catalog(catalog) if _occupied(catalog) else None


def save_market_workspace(legacy_path: Path, workspace: MarketWorkspace) -> None:
    path = (
        _catalog_dir(legacy_path) / "index.json"
        if isinstance(workspace, MarketCatalog)
        else _workspace_path(legacy_path)
    )
    _atomic_write_bytes(
        path, json.dumps(_workspace_payload(workspace), ensure_ascii=False).encode("utf-8")
    )


class MarketCatalogCommitUnknown(OSError):
    """The catalog update could not be confirmed after a write error."""


def commit_market_catalog(
    legacy_path: Path, previous: MarketCatalog, updated: MarketCatalog
) -> None:
    """Commit an update or reconcile it while the caller still holds the market lock."""
    try:
        save_market_workspace(legacy_path, updated)
    except (OSError, ValueError) as write_error:
        try:
            observed = require_market_catalog(legacy_path)
        except (OSError, ValueError) as read_error:
            raise MarketCatalogCommitUnknown(str(read_error)) from write_error
        if observed == updated:
            return
        if observed == previous:
            raise
        raise MarketCatalogCommitUnknown(str(write_error)) from write_error


def _publish_market_catalog(staged: Path, destination: Path) -> None:
    root = destination.parent.parent
    _sync_directory(root.parent)
    _sync_directory(root)
    _rename_durably(staged, destination, replace_existing=False)


def adopt_market_catalog(legacy_path: Path) -> MarketCatalog:
    directory = _catalog_dir(legacy_path)
    if _occupied(directory):
        return _read_catalog(directory)
    workspace = _load_f11_workspace(legacy_path, fallback_selection=True)
    assignment = workspace.legacy_assignment
    if assignment is not None and assignment.status is LegacyAssignmentStatus.COMPLETED:
        name = next(
            entry.display_name
            for entry in _INITIAL_MARKETS
            if entry.market_id == assignment.destination
        )
        assignment = replace(assignment, destination_name=name)
    catalog = MarketCatalog(workspace.selected_market, assignment, _INITIAL_MARKETS)
    stage = Path(tempfile.mkdtemp(dir=directory.parent, prefix=".catalog-"))
    try:
        payload = json.dumps(_workspace_payload(catalog), ensure_ascii=False).encode("utf-8")
        _atomic_write_bytes(stage / "index.json", payload)
        _publish_market_catalog(stage, directory)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return catalog


def managed_market_path(legacy_path: Path, workspace: MarketWorkspace, market: str) -> Path:
    if isinstance(workspace, MarketCatalog):
        workspace.require_market(market)
    else:
        Market(market)
    path = market_baseline_path(legacy_path, market)
    if any(_redirected(entry) for entry in (path.parent, path, _backup_path(path))):
        raise ValueError(f"Redirected market baseline path: {path}")
    return path


def update_catalog_market(
    legacy_path: Path, display_name: str, *, market_id: str | None = None
) -> MarketCatalog:
    catalog = adopt_market_catalog(legacy_path)
    name = display_name.strip()
    if not name:
        raise ValueError("请输入市场名称。")
    if any(
        entry.market_id != market_id and entry.display_name.casefold() == name.casefold()
        for entry in catalog.active_markets
    ):
        raise ValueError("该市场名称已存在。")
    if market_id is None:
        existing = {entry.market_id for entry in catalog.active_markets}
        existing.update(entry.market_id for entry in catalog.retired_markets)
        market_id = str(uuid4())
        if market_id in existing or _occupied(market_baseline_path(legacy_path, market_id).parent):
            raise ValueError("Generated market ID is already occupied")
        active = (*catalog.active_markets, MarketEntry(market_id, name))
    else:
        catalog.require_market(market_id)
        active = tuple(
            MarketEntry(market_id, name) if entry.market_id == market_id else entry
            for entry in catalog.active_markets
        )
    updated = replace(catalog, active_markets=active)
    commit_market_catalog(legacy_path, catalog, updated)
    return updated


def require_market_catalog(legacy_path: Path) -> MarketCatalog:
    catalog = read_market_catalog(legacy_path)
    if catalog is None:
        raise ValueError("Market catalog has not been initialized")
    return catalog


def _observe_baseline_file(path: Path) -> _FileObservation | None:
    try:
        snapshot = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(snapshot.st_mode):
        raise ValueError(f"Unexpected baseline file type: {path}")
    identity = (snapshot.st_dev, snapshot.st_ino, snapshot.st_mtime_ns, snapshot.st_size)
    return _FileObservation(identity, _digest(path.read_bytes()))


def observe_baseline_pair(path: Path) -> BaselineFilePair:
    return _observe_baseline_file(path), _observe_baseline_file(_backup_path(path))


def prepare_deletion(
    legacy_path: Path,
    catalog: MarketCatalog,
    market: str,
    *,
    has_pending_draft: bool,
    current_market_id: str | None,
) -> MarketDeletion:
    target = catalog.require_market(market)
    if len(catalog.active_markets) == 1:
        raise ValueError("Cannot delete the last market")
    if current_market_id is not None and current_market_id != catalog.selected_market:
        raise ValueError(
            "Market selection changed. Review the current selection before confirming."
        )
    selected = catalog.selected_market
    if market == selected and has_pending_draft:
        raise ValueError("Resolve the current market's draft before deleting it")
    assignment = catalog.legacy_assignment
    if (
        assignment is not None
        and assignment.status is LegacyAssignmentStatus.PENDING
        and assignment.destination == market
    ):
        raise ValueError("Resolve the pending legacy assignment before deleting this market")
    path = managed_market_path(legacy_path, catalog, market)
    pair = observe_baseline_pair(path)
    try:
        items, _, _ = load_baseline(path)
        saved_item_count: int | None = len(items)
    except (OSError, ValueError):
        saved_item_count = None
    replacement = (
        next(entry for entry in catalog.active_markets if entry.market_id != market)
        if market == selected
        else None
    )
    return MarketDeletion(target, replacement, saved_item_count, selected, pair)


def _cleanup_staging_path(path: Path) -> Path:
    return path.parent.parent / "catalog" / ".retired-files" / path.parent.name / path.name


def _remove_retired_file(path: Path) -> None:
    if sys.platform != "win32":
        path.unlink(missing_ok=True)
        return
    # Use a write-through rename to remove the committed baseline name on
    # Windows. A retry can finish removing the private staged file.
    staging = _cleanup_staging_path(path)
    if any(_redirected(entry) for entry in (staging.parent.parent, staging.parent, staging)):
        raise ValueError(f"Redirected retirement staging path: {staging}")
    if _occupied(path):
        if _occupied(staging):
            raise ValueError(f"Occupied retirement staging path: {staging}")
        staging.parent.mkdir(parents=True, exist_ok=True)
        _rename_durably(path, staging, replace_existing=False)
    staging.unlink(missing_ok=True)


def _clean_retired_pair(legacy_path: Path, market: str) -> None:
    primary = market_baseline_path(legacy_path, market)
    backup = _backup_path(primary)
    if any(_redirected(path) for path in (primary.parent, primary, backup)):
        raise ValueError(f"Redirected retired market path: {primary}")
    # Validate both paths before removing either file.
    for path in (primary, backup):
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError(f"Unexpected retired baseline file type: {path}")
        except FileNotFoundError:
            continue
    _remove_retired_file(primary)
    _remove_retired_file(backup)
    if primary.parent.is_dir():
        _sync_directory(primary.parent)


def _pending_stage_error(
    legacy_path: Path, intent: LegacyAssignmentResult, *, retry: bool = False
) -> str | None:
    """Report unowned residue without cancelling or publishing a pending assignment."""
    assert intent.destination is not None
    target = market_baseline_path(legacy_path, intent.destination)
    try:
        if _redirected(target.parent):
            raise ValueError(f"Redirected legacy staging directory: {target.parent}")
        if not _verified_legacy_copy(target, intent):
            _check_stage(target, intent, remove_install=retry)
    except (OSError, ValueError) as exc:
        return f"{intent.destination}: {exc}"
    return None


def market_cleanup_pending(legacy_path: Path, catalog: MarketCatalog) -> bool:
    if any(entry.cleanup_state == "pending" for entry in catalog.retired_markets):
        return True
    receipt = catalog.legacy_assignment
    if receipt is None:
        return False
    if receipt.status is LegacyAssignmentStatus.PENDING:
        return _pending_stage_error(legacy_path, receipt) is not None
    assert receipt.destination is not None
    stage = _staged_legacy_path(market_baseline_path(legacy_path, receipt.destination))
    try:
        if not _redirected(stage.parent):
            stage.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        # The explicit retry reports the access failure and keeps the receipt.
        return True
    return True


def clean_retired_markets(legacy_path: Path, catalog: MarketCatalog) -> MarketCleanupResult:
    retired = list(catalog.retired_markets)
    errors: list[str] = []
    assignment = catalog.legacy_assignment
    if assignment is not None:
        if assignment.status is LegacyAssignmentStatus.PENDING:
            error = _pending_stage_error(legacy_path, assignment, retry=True)
        else:
            error = _cleanup_legacy_stage(legacy_path, assignment)
        if error is not None:
            errors.append(error)
    for index, entry in enumerate(retired):
        if entry.cleanup_state == "complete":
            continue
        try:
            _clean_retired_pair(legacy_path, entry.market_id)
        except (OSError, ValueError) as exc:
            errors.append(f"{entry.market_id}: {exc}")
        else:
            retired[index] = replace(entry, cleanup_state="complete")
    updated = replace(catalog, retired_markets=tuple(retired))
    if updated != catalog:
        try:
            save_market_workspace(legacy_path, updated)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            # Retirement has already committed. Reconcile the cleanup update
            # on the next read, even if the write failed after replacement.
            return MarketCleanupResult(catalog, tuple(errors))
    return MarketCleanupResult(updated, tuple(errors))


def retire_market(
    legacy_path: Path,
    catalog: MarketCatalog,
    confirmation: MarketDeletion,
    *,
    has_pending_draft: bool,
    current_market_id: str | None,
) -> MarketCleanupResult:
    market = confirmation.target.market_id
    latest = prepare_deletion(
        legacy_path,
        catalog,
        market,
        has_pending_draft=has_pending_draft,
        current_market_id=current_market_id,
    )
    if latest != confirmation:
        raise ValueError("Market or checklist changed. A fresh confirmation is required.")
    selected = (
        confirmation.replacement.market_id
        if confirmation.replacement is not None
        else catalog.selected_market
    )
    retired = replace(
        catalog,
        selected_market=selected,
        active_markets=tuple(
            entry for entry in catalog.active_markets if entry.market_id != market
        ),
        retired_markets=(*catalog.retired_markets, RetiredMarket(market, "pending")),
    )
    try:
        save_market_workspace(legacy_path, retired)
    except (OSError, ValueError) as exc:
        # A failed directory sync can follow a successful replacement.
        # Publish the retirement only once its authoritative state can
        # be re-read and synchronized under this same lock.
        try:
            observed = require_market_catalog(legacy_path)
        except (OSError, ValueError):
            raise exc from None
        if observed != retired:
            raise
        return MarketCleanupResult(observed, (str(exc),))
    return clean_retired_markets(legacy_path, retired)


def _staged_legacy_path(target: Path) -> Path:
    return target.with_name(".legacy-copy")


def _stage_identity(entry: os.stat_result) -> tuple[int, int, int]:
    if not stat.S_ISREG(entry.st_mode) or not entry.st_ino:
        raise ValueError("Cannot confirm physical identity of staging file")
    return entry.st_dev, entry.st_ino, getattr(entry, "st_birthtime_ns", 0)


def _matches_stage_identity(entry: os.stat_result, intent: LegacyAssignmentResult) -> bool:
    actual = _stage_identity(entry)
    recorded = intent.stage_identity
    if recorded is None:
        return False
    if sys.platform == "win32" and recorded[2] == 0:
        return actual[:2] == recorded[:2]
    return actual == recorded


def _prepare_legacy_copy(
    legacy_path: Path, workspace: MarketWorkspace, target: Path, raw: bytes
) -> MarketWorkspace:
    """Persist the flushed copy's identity before exposing it at the shared stage path."""
    target.parent.mkdir(parents=True, exist_ok=True)
    _sync_directory(target.parent.parent)
    stage = _staged_legacy_path(target)
    intent = workspace.legacy_assignment
    assert intent is not None
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".write-", delete=False) as handle:
        temp = Path(handle.name)
        identity = _stage_identity(temp.lstat())
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        except OSError:
            handle.close()
            if _stage_identity(temp.lstat()) == identity:
                temp.unlink()
            raise
    # NTFS tunneling can restore an earlier creation time when the same
    # staging name is reused. Keep the full identity for the private temp.
    recorded = (identity[0], identity[1], 0) if sys.platform == "win32" else identity
    intent = replace(intent, stage_identity=recorded, install_token=uuid4().hex)
    workspace = replace(workspace, legacy_assignment=intent)
    try:
        save_market_workspace(legacy_path, workspace)
        if _occupied(stage) or _stage_identity(temp.lstat()) != identity:
            raise ValueError(f"Cannot confirm legacy staging path: {stage}")
        _rename_durably(temp, stage, replace_existing=False)
    finally:
        if _occupied(temp) and _stage_identity(temp.lstat()) == identity:
            temp.unlink()
    return workspace


def _install_link(target: Path, intent: LegacyAssignmentResult) -> Path | None:
    if intent.install_token is None:
        return None
    return target.with_name(f".install-{intent.install_token}")


def _publish_legacy_copy(target: Path, intent: LegacyAssignmentResult) -> None:
    stage = _staged_legacy_path(target)
    if not _check_stage(target, intent) or _occupied(_backup_path(target)):
        raise ValueError(f"Cannot confirm legacy installation: {target}")
    if sys.platform == "win32":
        # Retain the hard-link witness while publishing the target name
        # with a no-replace, write-through rename on the same volume.
        staged_link = _install_link(target, intent)
        assert staged_link is not None
        os.link(stage, staged_link)
        _rename_durably(staged_link, target, replace_existing=False)
    else:
        os.link(stage, target)
        _sync_directory(target.parent)


def _verified_legacy_copy(target: Path, intent: LegacyAssignmentResult) -> bool:
    candidate = intent.candidate
    assert candidate is not None
    stage = _staged_legacy_path(target)
    if _redirected(target) or _redirected(stage) or _occupied(_backup_path(target)):
        return False
    link = _install_link(target, intent)
    if link is not None and _occupied(link):
        return False
    if not stage.is_file() or not target.is_file() or not target.samefile(stage):
        return False
    entry = stage.lstat()
    if entry.st_nlink != 2 or not _matches_stage_identity(entry, intent):
        return False
    raw = target.read_bytes()
    if _digest(raw) != candidate.digest:
        return False
    baseline_id, items = deserialize_baseline(json.loads(raw.decode("utf-8")))
    return baseline_id == candidate.baseline_id and len(items) == candidate.item_count


def _check_stage(
    target: Path, assignment: LegacyAssignmentResult, *, remove_install: bool = False
) -> bool:
    """Return False for absence. Refuse to publish or unlink an unproven copy."""
    assert assignment.candidate is not None
    stage = _staged_legacy_path(target)
    if _redirected(stage.parent) or _redirected(stage):
        raise ValueError(f"Redirected legacy staging path: {stage}")
    link = _install_link(target, assignment)
    if link is not None and not _occupied(link):
        link = None
    try:
        entry = stage.lstat()
    except FileNotFoundError:
        if link is not None:
            raise ValueError(f"Missing staging file for legacy install: {link}") from None
        return False
    if not _matches_stage_identity(entry, assignment):
        raise ValueError(f"Cannot confirm legacy staging identity: {stage}")
    if _digest(stage.read_bytes()) != assignment.candidate.digest:
        raise ValueError(f"Cannot confirm legacy staging bytes: {stage}")
    if link is not None:
        # Only the exact private name bound to this durable intent may be removed.
        if not (
            remove_install
            and assignment.status is LegacyAssignmentStatus.PENDING
            and entry.st_nlink == 2
            and not _redirected(link)
            and os.path.samestat(entry, link.lstat())
        ):
            raise ValueError(f"Cannot confirm legacy installation link: {link}")
        link.unlink()
        _sync_directory(stage.parent)
    elif entry.st_nlink != 1 and not (
        assignment.status is LegacyAssignmentStatus.COMPLETED
        and entry.st_nlink == 2
        and not _redirected(target)
        and os.path.samestat(entry, target.lstat())
    ):
        raise ValueError(f"Cannot confirm legacy staging links: {stage}")
    return True


def _cleanup_legacy_stage(legacy_path: Path, assignment: LegacyAssignmentResult) -> str | None:
    assert assignment.destination is not None
    target = market_baseline_path(legacy_path, assignment.destination)
    stage = _staged_legacy_path(target)
    try:
        if not _check_stage(target, assignment, remove_install=True):
            if stage.parent.is_dir():
                _sync_directory(stage.parent)
            return None
        stage.unlink()
        _sync_directory(stage.parent)
    except (OSError, ValueError) as exc:
        return f"{assignment.destination}: {exc}"
    return None


def _independent_baseline_pair(target: Path, intent: LegacyAssignmentResult) -> bool:
    """Recognize an ordinary save from before abandoned-intent handling."""
    candidate = intent.candidate
    assert candidate is not None
    if intent.stage_identity is None or _redirected(_staged_legacy_path(target)):
        # Older records cannot distinguish an independent save from an edited
        # installation whose witness has disappeared.
        return False
    volume, file_id, _ = intent.stage_identity
    for path in (target, _backup_path(target)):
        if not _occupied(path):
            continue
        entry = path.lstat()
        if (
            not stat.S_ISREG(entry.st_mode)
            or entry.st_nlink != 1
            or entry.st_dev != volume
            or entry.st_ino <= 0
            or entry.st_ino == file_id
        ):
            return False
        loaded = _try_load_file(path)
        if loaded is None or loaded[0] == candidate.baseline_id:
            return False
    return True


def _abandon_uninstalled_assignment(legacy_path: Path, workspace: MarketWorkspace) -> None:
    intent = workspace.legacy_assignment
    assert intent is not None and intent.status is LegacyAssignmentStatus.PENDING
    # The intent identifies the only private copy we can safely remove on retry.
    error = _cleanup_legacy_stage(legacy_path, intent)
    if error is not None:
        raise OSError(error)
    save_market_workspace(legacy_path, replace(workspace, legacy_assignment=None))


def reconcile_legacy_before_market_save(
    legacy_path: Path, workspace: MarketWorkspace, market: str
) -> None:
    intent = workspace.legacy_assignment
    if (
        intent is None
        or intent.status is LegacyAssignmentStatus.COMPLETED
        or intent.destination != market
    ):
        return
    result = recover_legacy_copy(legacy_path, workspace)
    if result.status is LegacyAssignmentStatus.CONFLICT:
        raise ValueError(result.detail)
    if result.status is LegacyAssignmentStatus.PENDING:
        _abandon_uninstalled_assignment(legacy_path, workspace)


def recover_legacy_copy(legacy_path: Path, workspace: MarketWorkspace) -> LegacyAssignmentResult:
    intent = workspace.legacy_assignment
    if intent is None:
        return LegacyAssignmentResult(LegacyAssignmentStatus.NONE)
    if intent.status is LegacyAssignmentStatus.COMPLETED:
        return intent
    assert intent.destination is not None and intent.candidate is not None
    target = managed_market_path(legacy_path, workspace, intent.destination)
    if not any(_occupied(path) for path in (target, _backup_path(target))):
        return intent
    if not _verified_legacy_copy(target, intent):
        if _independent_baseline_pair(target, intent):
            _abandon_uninstalled_assignment(legacy_path, workspace)
            return LegacyAssignmentResult(LegacyAssignmentStatus.NONE)
        return replace(
            intent, status=LegacyAssignmentStatus.CONFLICT, detail=f"Occupied destination: {target}"
        )
    _sync_directory(target.parent)
    name = (
        workspace.require_market(intent.destination).display_name
        if isinstance(workspace, MarketCatalog)
        else None
    )
    complete = replace(intent, status=LegacyAssignmentStatus.COMPLETED, destination_name=name)
    updated = replace(workspace, selected_market=intent.destination, legacy_assignment=complete)
    save_market_workspace(legacy_path, updated)
    # The receipt is authoritative even if removing the witness must be retried.
    _cleanup_legacy_stage(legacy_path, complete)
    return complete


def assign_legacy_copy(
    legacy_path: Path, candidate: LegacyInspection, destination: str
) -> LegacyAssignmentResult:
    intent = LegacyAssignmentResult(LegacyAssignmentStatus.PENDING, destination, candidate)
    phase = "read workspace"
    try:
        workspace = load_market_workspace(legacy_path)
        phase = "reconcile pending assignment"
        existing = recover_legacy_copy(legacy_path, workspace)
        if existing.status in (LegacyAssignmentStatus.COMPLETED, LegacyAssignmentStatus.CONFLICT):
            return replace(
                existing,
                status=LegacyAssignmentStatus.CONFLICT,
                detail=existing.detail or "Legacy baseline already assigned",
            )
        phase = "validate source"
        current, raw = read_legacy_candidate(legacy_path)
        if current != candidate or raw is None:
            return replace(
                intent,
                status=LegacyAssignmentStatus.CONFLICT,
                detail=current.error or "Legacy source changed. Review it again before confirming.",
            )
        target = managed_market_path(legacy_path, workspace, destination)
        if any(_occupied(path) for path in (target, _backup_path(target))):
            return replace(
                intent,
                status=LegacyAssignmentStatus.CONFLICT,
                detail=f"Occupied destination: {target}",
            )
        if existing.status is LegacyAssignmentStatus.PENDING:
            phase = "clean previous staging copy"
            _abandon_uninstalled_assignment(legacy_path, workspace)
        stage = _staged_legacy_path(target)
        if _occupied(stage):
            return replace(
                intent,
                status=LegacyAssignmentStatus.CONFLICT,
                detail=f"Occupied staging path: {stage}",
            )
        phase = "record intent"
        workspace = replace(workspace, legacy_assignment=intent)
        workspace = _prepare_legacy_copy(legacy_path, workspace, target, raw)
        phase = "install copy"
        assert workspace.legacy_assignment is not None
        _publish_legacy_copy(target, workspace.legacy_assignment)
        phase = "verify and commit assignment"
        return recover_legacy_copy(legacy_path, workspace)
    except (OSError, ValueError) as exc:
        return replace(intent, status=LegacyAssignmentStatus.ERROR, detail=f"{phase}: {exc}")
