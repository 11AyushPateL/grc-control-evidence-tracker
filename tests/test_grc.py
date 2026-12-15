"""Tests for framework loading, evidence parsing, coverage logic, and the CLI."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from grc_tracker.cli import main
from grc_tracker.coverage import (
    STATUS_COVERED,
    STATUS_GAP,
    STATUS_PARTIAL,
    STATUS_STALE,
    assess,
    by_theme,
    gap_register,
)
from grc_tracker.evidence import (
    STATUS_COLLECTED,
    STATUS_PLANNED,
    EvidenceError,
    EvidenceItem,
    load_register,
    parse_date,
)
from grc_tracker.framework import Framework, FrameworkError, theme_order

ROOT = Path(__file__).resolve().parents[1]
FRAMEWORK_PATH = ROOT / "frameworks" / "iso27001-2022.json"
REGISTER_PATH = ROOT / "examples" / "evidence-register.json"
AS_OF = date(2026, 12, 16)


@pytest.fixture(scope="module")
def framework() -> Framework:
    return Framework.load(FRAMEWORK_PATH)


@pytest.fixture(scope="module")
def register() -> list[EvidenceItem]:
    return load_register([REGISTER_PATH])


@pytest.fixture(scope="module")
def assessment(framework: Framework, register: list[EvidenceItem]):
    return assess(framework, register, as_of=AS_OF, freshness_days=180)


def mini_framework(controls: list[dict]) -> Framework:
    return Framework.from_mapping(
        {
            "framework": "Test framework",
            "version": "1.0",
            "themes": {"A.8": "Technological"},
            "priority_themes": ["A.8"],
            "controls": controls,
        }
    )


# ----------------------------------------------------------------- framework


def test_framework_loads_full_annex_a(framework: Framework):
    assert len(framework.controls) == 93
    counts: dict[str, int] = {}
    for control in framework.controls:
        counts[control.theme] = counts.get(control.theme, 0) + 1
    assert counts == {"A.5": 37, "A.6": 8, "A.7": 14, "A.8": 34}


def test_framework_ids_are_unique(framework: Framework):
    ids = [control.id for control in framework.controls]
    assert len(ids) == len(set(ids))


def test_framework_reports_mapping_caveat(framework: Framework):
    assert "indicative" in framework.mapping_status.lower()


def test_theme_order_puts_priority_first(framework: Framework):
    assert theme_order(framework)[:4] == ["A.8", "A.5", "A.7", "A.6"]


def test_framework_rejects_duplicate_ids():
    with pytest.raises(FrameworkError, match="duplicate"):
        mini_framework(
            [
                {"id": "A.8.1", "title": "one", "theme": "A.8"},
                {"id": "A.8.1", "title": "two", "theme": "A.8"},
            ]
        )


def test_framework_rejects_bad_id_format():
    with pytest.raises(FrameworkError, match="does not look like"):
        mini_framework([{"id": "control-one", "title": "x", "theme": "A.8"}])


def test_framework_rejects_missing_title():
    with pytest.raises(FrameworkError, match="missing 'id' or 'title'"):
        mini_framework([{"id": "A.8.1", "theme": "A.8"}])


def test_framework_rejects_unknown_priority_theme():
    with pytest.raises(FrameworkError, match="unknown themes"):
        Framework.from_mapping(
            {
                "controls": [{"id": "A.8.1", "title": "x", "theme": "A.8"}],
                "priority_themes": ["A.99"],
            }
        )


# ----------------------------------------------------------------- evidence


def test_register_loads_all_items(register: list[EvidenceItem]):
    assert len(register) == 20
    assert sum(1 for item in register if item.control_id == "A.9.2") == 1


def test_parse_date_accepts_common_formats():
    assert parse_date("2026-12-16") == date(2026, 12, 16)
    assert parse_date("16/12/2026") == date(2026, 12, 16)
    assert parse_date("") is None
    assert parse_date(None) is None


def test_parse_date_rejects_garbage():
    with pytest.raises(EvidenceError, match="unrecognised date"):
        parse_date("last tuesday")


def test_register_rejects_unknown_status(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps([{"control_id": "A.8.1", "title": "x", "status": "probably"}]),
        encoding="utf-8",
    )
    with pytest.raises(EvidenceError, match="unknown evidence status"):
        load_register([bad])


def test_register_reads_csv_with_aliases(tmp_path: Path):
    csv_file = tmp_path / "register.csv"
    csv_file.write_text(
        "Control,Artefact,State,Owner,Review Date\n"
        "A.8.15,SIEM coverage,s collected,Analyst,2026-12-10\n",
        encoding="utf-8",
    )
    # "s collected" is not a valid status: the loader must say so rather than guess.
    with pytest.raises(EvidenceError):
        load_register([csv_file])

    csv_file.write_text(
        "Control,Artefact,State,Owner,Review Date\n"
        "A.8.15,SIEM coverage,collected,Analyst,2026-12-10\n",
        encoding="utf-8",
    )
    items = load_register([csv_file])
    assert len(items) == 1
    assert items[0].control_id == "A.8.15"
    assert items[0].owner == "Analyst"
    assert items[0].last_reviewed == date(2026, 12, 10)


def test_register_requires_a_control_id(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"title": "no control"}]), encoding="utf-8")
    with pytest.raises(EvidenceError, match="without a control id"):
        load_register([bad])


# ----------------------------------------------------------------- coverage


def test_sample_register_produces_expected_statuses(assessment):
    counts = assessment.counts()
    assert counts == {
        STATUS_COVERED: 13,
        STATUS_PARTIAL: 3,
        STATUS_STALE: 3,
        STATUS_GAP: 74,
    }
    assert assessment.coverage_percent() == 14.0


def test_known_controls_have_expected_status(assessment):
    by_id = assessment.by_control
    assert by_id["A.8.15"].status == STATUS_COVERED
    assert by_id["A.5.9"].status == STATUS_STALE
    assert by_id["A.8.24"].status == STATUS_STALE
    assert by_id["A.5.17"].status == STATUS_PARTIAL
    assert by_id["A.8.9"].status == STATUS_PARTIAL
    assert by_id["A.7.1"].status == STATUS_GAP


def test_orphan_evidence_is_reported(assessment):
    assert len(assessment.orphan_evidence) == 1
    assert assessment.orphan_evidence[0].control_id == "A.9.2"


def test_freshness_boundary_is_inclusive():
    framework = mini_framework([{"id": "A.8.1", "title": "x", "theme": "A.8"}])
    exactly = EvidenceItem(
        control_id="A.8.1",
        title="evidence",
        status=STATUS_COLLECTED,
        last_reviewed=AS_OF - timedelta(days=180),
    )
    assert assess(framework, [exactly], as_of=AS_OF, freshness_days=180).by_control[
        "A.8.1"
    ].status == STATUS_COVERED

    one_day_over = EvidenceItem(
        control_id="A.8.1",
        title="evidence",
        status=STATUS_COLLECTED,
        last_reviewed=AS_OF - timedelta(days=181),
    )
    assert assess(framework, [one_day_over], as_of=AS_OF, freshness_days=180).by_control[
        "A.8.1"
    ].status == STATUS_STALE


def test_planned_only_evidence_is_partial_not_covered():
    framework = mini_framework([{"id": "A.8.1", "title": "x", "theme": "A.8"}])
    planned = EvidenceItem(
        control_id="A.8.1",
        title="plan",
        status=STATUS_PLANNED,
        last_reviewed=AS_OF,
    )
    result = assess(framework, [planned], as_of=AS_OF)
    assert result.by_control["A.8.1"].status == STATUS_PARTIAL
    assert result.coverage_percent() == 0.0


def test_mixed_evidence_uses_best_available():
    framework = mini_framework([{"id": "A.8.1", "title": "x", "theme": "A.8"}])
    items = [
        EvidenceItem("A.8.1", "plan", STATUS_PLANNED, last_reviewed=AS_OF),
        EvidenceItem("A.8.1", "policy", STATUS_COLLECTED, last_reviewed=AS_OF),
    ]
    result = assess(framework, items, as_of=AS_OF)
    assert result.by_control["A.8.1"].status == STATUS_COVERED


def test_by_theme_totals_match_control_counts(assessment, framework: Framework):
    rows = by_theme(assessment, framework)
    assert sum(row["controls"] for row in rows) == 93
    assert rows[0]["theme"] == "A.8"


def test_gap_register_starts_with_technological_theme(assessment, framework: Framework):
    gaps = gap_register(assessment, framework)
    assert len(gaps) == 80
    assert gaps[0].control.theme == "A.8"
    assert all(item.status != STATUS_COVERED for item in gaps)


def test_gaps_sort_before_stale_within_a_theme(assessment, framework: Framework):
    gaps = [item for item in gap_register(assessment, framework) if item.control.theme == "A.8"]
    statuses = [item.status for item in gaps]
    assert statuses.index(STATUS_STALE) > statuses.index(STATUS_GAP)


def test_negative_freshness_is_rejected(framework: Framework):
    with pytest.raises(ValueError):
        assess(framework, [], as_of=AS_OF, freshness_days=-1)


# ----------------------------------------------------------------- CLI


def test_cli_reports_and_gates_on_coverage(tmp_path: Path):
    exit_code = main(
        [
            "--framework",
            str(FRAMEWORK_PATH),
            "--evidence",
            str(REGISTER_PATH),
            "--output",
            str(tmp_path),
            "--as-of",
            "2026-12-16",
            "--quiet",
        ]
    )
    assert exit_code == 1  # 14% is below the default 80% gate

    payload = json.loads((tmp_path / "coverage.json").read_text(encoding="utf-8"))
    assert payload["totals"]["covered"] == 13
    assert payload["coverage_percent"] == 14.0
    assert payload["freshness_days"] == 180

    for name in ("evidence-matrix.csv", "gap-register.csv", "coverage.json", "report.md"):
        assert (tmp_path / name).exists(), name

    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "# Security control coverage report" in report
    assert "**Coverage: 14.0%**" in report
    assert "## Evidence needing re-review" in report
    assert "## Evidence not mapped to a control" in report
    assert "## Method and assumptions" in report


def test_cli_passes_when_threshold_met(tmp_path: Path):
    exit_code = main(
        [
            "--framework",
            str(FRAMEWORK_PATH),
            "--evidence",
            str(REGISTER_PATH),
            "--output",
            str(tmp_path),
            "--as-of",
            "2026-12-16",
            "--min-coverage",
            "10",
            "--quiet",
        ]
    )
    assert exit_code == 0


def test_cli_rejects_missing_framework(tmp_path: Path):
    assert main(["--framework", str(tmp_path / "nope.json"), "--quiet"]) == 2


def test_cli_rejects_bad_as_of(tmp_path: Path):
    # 16-12-2026 is accepted (day-first with dashes); a genuinely invalid value must fail.
    assert (
        main(
            [
                "--evidence",
                str(REGISTER_PATH),
                "--output",
                str(tmp_path),
                "--as-of",
                "not-a-date",
            ]
        )
        == 2
    )


def test_cli_accepts_day_first_date(tmp_path: Path):
    assert (
        main(
            [
                "--evidence",
                str(REGISTER_PATH),
                "--output",
                str(tmp_path),
                "--as-of",
                "16-12-2026",
                "--min-coverage",
                "0",
                "--quiet",
            ]
        )
        == 0
    )
