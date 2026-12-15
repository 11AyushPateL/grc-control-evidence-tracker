"""Coverage assessment: turn controls plus evidence into a defensible status per control.

Four states, each with an unambiguous meaning an auditor can challenge:

* ``covered``  - at least one collected artefact, reviewed within the freshness window
* ``stale``    - collected artefacts exist, but the newest review is too old
* ``partial``  - only planned or partially-collected artefacts exist
* ``gap``      - nothing linked to the control at all

The distinction between stale and gap matters: stale controls usually need a
re-review, gaps need work that has not started.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from .evidence import STATUS_COLLECTED, EvidenceItem
from .framework import Control, Framework, theme_order

STATUS_COVERED = "covered"
STATUS_STALE = "stale"
STATUS_PARTIAL = "partial"
STATUS_GAP = "gap"

STATUS_ORDER = (STATUS_COVERED, STATUS_PARTIAL, STATUS_STALE, STATUS_GAP)


@dataclass(frozen=True, slots=True)
class ControlAssessment:
    control: Control
    status: str
    evidence_count: int
    last_reviewed: date | None
    age_days: int | None
    owners: tuple[str, ...]
    reason: str

    def to_row(self) -> dict[str, object]:
        return {
            "control_id": self.control.id,
            "title": self.control.title,
            "theme": self.control.theme,
            "status": self.status,
            "evidence_count": self.evidence_count,
            "last_reviewed": self.last_reviewed.isoformat() if self.last_reviewed else "",
            "age_days": "" if self.age_days is None else self.age_days,
            "owners": ";".join(self.owners),
            "csf": ";".join(self.control.csf),
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class Assessment:
    assessments: tuple[ControlAssessment, ...]
    orphan_evidence: tuple[EvidenceItem, ...]
    as_of: date
    freshness_days: int

    @property
    def by_control(self) -> dict[str, ControlAssessment]:
        return {item.control.id: item for item in self.assessments}

    def counts(self) -> dict[str, int]:
        counter = Counter(item.status for item in self.assessments)
        return {status: counter.get(status, 0) for status in STATUS_ORDER}

    def coverage_percent(self) -> float:
        if not self.assessments:
            return 0.0
        covered = sum(1 for item in self.assessments if item.status == STATUS_COVERED)
        return round(100.0 * covered / len(self.assessments), 1)


def _assess_control(
    control: Control,
    items: Sequence[EvidenceItem],
    *,
    as_of: date,
    freshness_days: int,
) -> ControlAssessment:
    owners = tuple(sorted({item.owner for item in items if item.owner}))

    if not items:
        return ControlAssessment(
            control=control,
            status=STATUS_GAP,
            evidence_count=0,
            last_reviewed=None,
            age_days=None,
            owners=(),
            reason="no evidence linked to this control",
        )

    collected = [item for item in items if item.status == STATUS_COLLECTED]
    if not collected:
        return ControlAssessment(
            control=control,
            status=STATUS_PARTIAL,
            evidence_count=len(items),
            last_reviewed=None,
            age_days=None,
            owners=owners,
            reason="only planned or partially collected evidence",
        )

    dated = [item.last_reviewed for item in collected if item.last_reviewed is not None]
    if not dated:
        return ControlAssessment(
            control=control,
            status=STATUS_STALE,
            evidence_count=len(items),
            last_reviewed=None,
            age_days=None,
            owners=owners,
            reason="collected evidence carries no review date, so freshness cannot be demonstrated",
        )

    latest = max(dated)
    age = (as_of - latest).days
    if age > freshness_days:
        return ControlAssessment(
            control=control,
            status=STATUS_STALE,
            evidence_count=len(items),
            last_reviewed=latest,
            age_days=age,
            owners=owners,
            reason=f"newest review is {age} days old (limit {freshness_days})",
        )

    return ControlAssessment(
        control=control,
        status=STATUS_COVERED,
        evidence_count=len(items),
        last_reviewed=latest,
        age_days=age,
        owners=owners,
        reason=f"collected evidence reviewed {age} days ago",
    )


def assess(
    framework: Framework,
    evidence: Iterable[EvidenceItem],
    *,
    as_of: date,
    freshness_days: int = 180,
) -> Assessment:
    if freshness_days < 0:
        raise ValueError("freshness_days must be zero or positive")

    grouped: dict[str, list[EvidenceItem]] = defaultdict(list)
    known = framework.control_index
    orphans: list[EvidenceItem] = []

    for item in evidence:
        if item.control_id in known:
            grouped[item.control_id].append(item)
        else:
            orphans.append(item)

    assessments = tuple(
        _assess_control(
            control, grouped.get(control.id, []), as_of=as_of, freshness_days=freshness_days
        )
        for control in framework.controls
    )
    return Assessment(
        assessments=assessments,
        orphan_evidence=tuple(orphans),
        as_of=as_of,
        freshness_days=freshness_days,
    )


def by_theme(assessment: Assessment, framework: Framework) -> list[dict[str, object]]:
    order = theme_order(framework)
    rows: list[dict[str, object]] = []
    for theme in order:
        items = [a for a in assessment.assessments if a.control.theme == theme]
        if not items:
            continue
        counts = Counter(item.status for item in items)
        covered = counts.get(STATUS_COVERED, 0)
        rows.append(
            {
                "theme": theme,
                "label": framework.theme_label(theme),
                "controls": len(items),
                "covered": covered,
                "partial": counts.get(STATUS_PARTIAL, 0),
                "stale": counts.get(STATUS_STALE, 0),
                "gap": counts.get(STATUS_GAP, 0),
                "coverage_percent": round(100.0 * covered / len(items), 1),
            }
        )
    return rows


def gap_register(assessment: Assessment, framework: Framework) -> list[ControlAssessment]:
    """Controls that are not covered, ordered by theme priority then control id.

    Theme order is a configuration decision from the framework file, not an
    automated judgement about which control is most important.
    """
    order = {theme: index for index, theme in enumerate(theme_order(framework))}
    open_items = [item for item in assessment.assessments if item.status != STATUS_COVERED]
    open_items.sort(
        key=lambda item: (
            order.get(item.control.theme, len(order)),
            0 if item.status == STATUS_GAP else 1,
            item.control.id,
        )
    )
    return open_items
