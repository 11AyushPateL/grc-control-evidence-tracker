"""Evidence register: what the organisation can actually produce for a control.

An evidence item is a pointer to an artefact (a policy, a log export, a ticket, a
screenshot of a configuration) plus who owns it and when it was last reviewed.
Freshness matters as much as existence: a two-year-old access review does not
demonstrate the control operates today.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

STATUS_COLLECTED = "collected"
STATUS_PARTIAL = "partial"
STATUS_PLANNED = "planned"
VALID_STATUSES = (STATUS_COLLECTED, STATUS_PARTIAL, STATUS_PLANNED)

_FIELD_ALIASES = {
    "control_id": ("control_id", "control", "controlid", "annex_a", "id"),
    "title": ("title", "name", "artifact", "artefact", "description"),
    "kind": ("kind", "type", "category"),
    "owner": ("owner", "responsible", "control_owner"),
    "location": ("location", "path", "link", "uri", "reference"),
    "status": ("status", "state", "collection_status"),
    "last_reviewed": ("last_reviewed", "reviewed", "last_review", "review_date", "date"),
    "notes": ("notes", "comment", "comments"),
}
_ALIAS_LOOKUP = {
    alias: canonical for canonical, aliases in _FIELD_ALIASES.items() for alias in aliases
}


class EvidenceError(ValueError):
    """Raised when the evidence register cannot be interpreted."""


def normalise_key(key: object) -> str | None:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")
    return _ALIAS_LOOKUP.get(cleaned)


def parse_date(raw: object) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    raise EvidenceError(f"unrecognised date: {raw!r} (expected YYYY-MM-DD)")


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    control_id: str
    title: str
    status: str = STATUS_COLLECTED
    owner: str = ""
    location: str = ""
    kind: str = ""
    last_reviewed: date | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "control_id": self.control_id,
            "title": self.title,
            "status": self.status,
            "owner": self.owner,
            "location": self.location,
            "kind": self.kind,
            "last_reviewed": self.last_reviewed.isoformat() if self.last_reviewed else None,
            "notes": self.notes,
        }


def _coerce(record: Mapping[str, Any], *, source: str) -> EvidenceItem:
    normalised: dict[str, Any] = {}
    for raw_key, value in record.items():
        canonical = normalise_key(raw_key)
        if canonical and (canonical not in normalised or normalised[canonical] in (None, "")):
            normalised[canonical] = value

    control_id = str(normalised.get("control_id", "")).strip()
    title = str(normalised.get("title", "")).strip()
    if not control_id:
        raise EvidenceError(f"{source}: evidence item without a control id")
    if not title:
        title = control_id

    status = str(normalised.get("status", STATUS_COLLECTED)).strip().lower() or STATUS_COLLECTED
    if status not in VALID_STATUSES:
        raise EvidenceError(
            f"{source}: unknown evidence status {status!r} for {control_id} "
            f"(expected one of {', '.join(VALID_STATUSES)})"
        )

    return EvidenceItem(
        control_id=control_id,
        title=title,
        status=status,
        owner=str(normalised.get("owner", "")).strip(),
        location=str(normalised.get("location", "")).strip(),
        kind=str(normalised.get("kind", "")).strip(),
        last_reviewed=parse_date(normalised.get("last_reviewed")),
        notes=str(normalised.get("notes", "")).strip(),
    )


def _iter_json(path: Path) -> Iterator[Mapping[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, dict):
        for key in ("evidence", "items", "records", "register"):
            candidate = payload.get(key)
            if isinstance(candidate, list):
                payload = candidate
                break
        else:
            payload = [payload]
    if not isinstance(payload, list):
        raise EvidenceError(f"{path}: expected a list or an object containing 'evidence'")
    for item in payload:
        if not isinstance(item, dict):
            raise EvidenceError(f"{path}: evidence entries must be objects")
        yield item


def _iter_csv(path: Path) -> Iterator[Mapping[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        yield from csv.DictReader(handle, dialect=dialect)


def load_register(paths: Sequence[str | Path]) -> list[EvidenceItem]:
    """Load one or more register files, returning every evidence item."""
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(p for p in path.iterdir() if p.suffix.lower() in {".json", ".csv"}))
        elif path.is_file():
            files.append(path)
        else:
            raise FileNotFoundError(f"evidence register not found: {path}")
    if not files:
        raise FileNotFoundError("no .json or .csv evidence registers found")

    items: list[EvidenceItem] = []
    for path in files:
        records = _iter_json(path) if path.suffix.lower() == ".json" else _iter_csv(path)
        for index, record in enumerate(records, start=2):
            try:
                items.append(_coerce(record, source=f"{path.name}:{index}"))
            except EvidenceError as exc:
                raise EvidenceError(str(exc)) from None
    return items
