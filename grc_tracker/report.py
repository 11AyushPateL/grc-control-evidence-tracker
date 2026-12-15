"""Coverage reporting: auditor matrix, gap register, and a Markdown summary."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from .coverage import (
    STATUS_COVERED,
    STATUS_GAP,
    STATUS_PARTIAL,
    STATUS_STALE,
    Assessment,
    by_theme,
    gap_register,
)
from .framework import Framework

MATRIX_COLUMNS = (
    "control_id",
    "title",
    "theme",
    "status",
    "evidence_count",
    "last_reviewed",
    "age_days",
    "owners",
    "csf",
    "reason",
)


def _write_csv(path: Path, rows: Iterable[dict[str, object]], columns: Sequence[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def render_markdown(
    framework: Framework,
    assessment: Assessment,
    *,
    top: int = 15,
    generated_at: datetime | None = None,
) -> str:
    generated_at = generated_at or datetime.now(timezone.utc)
    counts = assessment.counts()
    total = len(assessment.assessments)
    themes = by_theme(assessment, framework)
    gaps = gap_register(assessment, framework)

    lines: list[str] = []
    lines.append("# Security control coverage report")
    lines.append("")
    lines.append(f"- Framework: **{framework.name}**")
    if framework.version:
        lines.append(f"- Version: {framework.version}")
    lines.append(f"- Generated (UTC): `{generated_at.isoformat(timespec='seconds')}`")
    lines.append(f"- Assessed as of: `{assessment.as_of.isoformat()}`")
    lines.append(f"- Freshness window: {assessment.freshness_days} days")
    lines.append(f"- Controls assessed: {total}")
    lines.append("")
    lines.append(f"**Coverage: {assessment.coverage_percent()}%** of controls are covered by "
                 "collected, in-date evidence.")
    lines.append("")

    lines.append("## Status summary")
    lines.append("")
    lines.append("| Status | Controls | Share | Meaning |")
    lines.append("| --- | --- | --- | --- |")
    meanings = {
        STATUS_COVERED: "collected evidence, reviewed inside the freshness window",
        STATUS_PARTIAL: "only planned or partially collected evidence",
        STATUS_STALE: "collected evidence, but too old to demonstrate current operation",
        STATUS_GAP: "no evidence linked",
    }
    for status in (STATUS_COVERED, STATUS_PARTIAL, STATUS_STALE, STATUS_GAP):
        count = counts[status]
        share = f"{(100.0 * count / total):.1f}%" if total else "0.0%"
        lines.append(f"| {status} | {count} | {share} | {meanings[status]} |")
    lines.append("")

    lines.append("## Coverage by theme")
    lines.append("")
    lines.append("| Theme | Label | Controls | Covered | Partial | Stale | Gap | Coverage |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in themes:
        lines.append(
            f"| {row['theme']} | {row['label']} | {row['controls']} | {row['covered']} "
            f"| {row['partial']} | {row['stale']} | {row['gap']} | {row['coverage_percent']}% |"
        )
    lines.append("")

    lines.append(f"## Open items (first {min(top, len(gaps))} of {len(gaps)})")
    lines.append("")
    if gaps:
        lines.append("| Control | Title | Status | Reason | Owner |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in gaps[:top]:
            owners = ", ".join(item.owners) or "-"
            lines.append(
                f"| {item.control.id} | {item.control.title} | {item.status} "
                f"| {item.reason} | {owners} |"
            )
    else:
        lines.append("Every control is covered by in-date evidence.")
    lines.append("")

    stale = [item for item in assessment.assessments if item.status == STATUS_STALE]
    if stale:
        lines.append("## Evidence needing re-review")
        lines.append("")
        lines.append("| Control | Latest review | Age (days) |")
        lines.append("| --- | --- | --- |")
        for item in sorted(stale, key=lambda a: (a.age_days is None, -(a.age_days or 0))):
            latest = item.last_reviewed.isoformat() if item.last_reviewed else "undated"
            age = "-" if item.age_days is None else item.age_days
            lines.append(f"| {item.control.id} | {latest} | {age} |")
        lines.append("")

    if assessment.orphan_evidence:
        lines.append("## Evidence not mapped to a control")
        lines.append("")
        lines.append(
            "These items reference control identifiers that do not exist in the framework "
            "file. Usually means a framework version mismatch or a typo."
        )
        lines.append("")
        lines.append("| Control id | Evidence | Owner |")
        lines.append("| --- | --- | --- |")
        for item in assessment.orphan_evidence:
            lines.append(f"| {item.control_id} | {item.title} | {item.owner or '-'} |")
        lines.append("")

    lines.append("## Method and assumptions")
    lines.append("")
    lines.append(
        "- Coverage measures **evidence availability and freshness**, not control "
        "effectiveness. A control with fresh screenshots can still be ineffective."
    )
    lines.append(
        "- The freshness window is a policy choice. 180 days suits quarterly-to-annual "
        "review cycles; use a shorter window for high-volatility technical controls."
    )
    lines.append(
        "- `partial` and `planned` evidence is deliberately not counted as coverage, even "
        "when a project is on track."
    )
    lines.append(
        "- Undated evidence is treated as `stale`: without a review date nothing can be "
        "demonstrated to an auditor."
    )
    if framework.mapping_status:
        lines.append(f"- Framework mapping note: {framework.mapping_status}")
    lines.append("")
    return "\n".join(lines)


def write_outputs(
    framework: Framework,
    assessment: Assessment,
    output_dir: str | Path,
    *,
    top: int = 15,
    generated_at: datetime | None = None,
) -> dict[str, Path]:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    generated_at = generated_at or datetime.now(timezone.utc)
    written: dict[str, Path] = {}

    matrix_csv = output_path / "evidence-matrix.csv"
    _write_csv(matrix_csv, (item.to_row() for item in assessment.assessments), MATRIX_COLUMNS)
    written["matrix_csv"] = matrix_csv

    gaps = gap_register(assessment, framework)
    gap_csv = output_path / "gap-register.csv"
    _write_csv(gap_csv, (item.to_row() for item in gaps), MATRIX_COLUMNS)
    written["gap_csv"] = gap_csv

    payload = {
        "framework": framework.name,
        "framework_version": framework.version,
        "generated_at": generated_at.isoformat(timespec="seconds"),
        "as_of": assessment.as_of.isoformat(),
        "freshness_days": assessment.freshness_days,
        "totals": assessment.counts(),
        "coverage_percent": assessment.coverage_percent(),
        "by_theme": by_theme(assessment, framework),
        "open_items": len(gaps),
        "orphan_evidence": [item.to_dict() for item in assessment.orphan_evidence],
    }
    coverage_json = output_path / "coverage.json"
    coverage_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    written["coverage_json"] = coverage_json

    report_md = output_path / "report.md"
    report_md.write_text(
        render_markdown(framework, assessment, top=top, generated_at=generated_at),
        encoding="utf-8",
    )
    written["report_md"] = report_md

    return written
