"""Command line interface for the control coverage tracker."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date

from .coverage import assess, by_theme, gap_register
from .evidence import EvidenceError, load_register, parse_date
from .framework import Framework, FrameworkError
from .report import write_outputs

DEFAULT_FRAMEWORK = "frameworks/iso27001-2022.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grc-coverage",
        description=(
            "Assess security control coverage from an evidence register. Produces an "
            "auditor matrix, a prioritised gap register, and a Markdown summary."
        ),
        epilog=(
            "Exit codes: 0 = coverage meets --min-coverage, 1 = below threshold, "
            "2 = input or validation error."
        ),
    )
    parser.add_argument(
        "-f",
        "--framework",
        default=DEFAULT_FRAMEWORK,
        help=f"Framework definition JSON (default: {DEFAULT_FRAMEWORK}).",
    )
    parser.add_argument(
        "-e",
        "--evidence",
        nargs="+",
        default=["examples/evidence-register.json"],
        help="Evidence register files or directories (default: examples/evidence-register.json).",
    )
    parser.add_argument("-o", "--output", default="out", help="Output directory (default: out).")
    parser.add_argument(
        "--as-of",
        default=None,
        help="Assessment date, YYYY-MM-DD (default: today).",
    )
    parser.add_argument(
        "--freshness-days",
        type=int,
        default=180,
        help="Evidence older than this counts as stale (default: 180).",
    )
    parser.add_argument(
        "--min-coverage",
        type=float,
        default=80.0,
        help="Exit 1 when overall coverage is below this percentage (default: 80).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=15,
        help="Open items listed in the Markdown report (default: 15).",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress the console summary.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        as_of = parse_date(args.as_of) if args.as_of else date.today()
    except EvidenceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if as_of is None:
        as_of = date.today()

    try:
        framework = Framework.load(args.framework)
    except FileNotFoundError:
        print(f"error: framework file not found: {args.framework}", file=sys.stderr)
        return 2
    except FrameworkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        evidence = load_register(args.evidence)
    except (FileNotFoundError, EvidenceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    assessment = assess(framework, evidence, as_of=as_of, freshness_days=args.freshness_days)
    written = write_outputs(framework, assessment, args.output, top=args.top)

    if not args.quiet:
        counts = assessment.counts()
        print(f"framework      : {framework.name}")
        print(f"as of          : {as_of.isoformat()} (freshness {args.freshness_days} days)")
        print(f"controls       : {len(assessment.assessments)}")
        print(f"evidence items : {len(evidence)} (unmapped: {len(assessment.orphan_evidence)})")
        print("status         : " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        print(f"coverage       : {assessment.coverage_percent()}%")
        for row in by_theme(assessment, framework):
            print(
                f"  {row['theme']} {row['label'][:28]:28} "
                f"{row['covered']}/{row['controls']} = {row['coverage_percent']}%"
            )
        print(f"open items     : {len(gap_register(assessment, framework))}")
        for kind, path in written.items():
            print(f"{kind:13} : {path}")

    if assessment.coverage_percent() < args.min_coverage:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
