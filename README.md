# grc-coverage

Assess an evidence register against all **93 ISO/IEC 27001:2022 Annex A
controls** and produce the three artefacts an auditor actually asks for: an
evidence matrix, a prioritised gap register, and a coverage summary.

Pure Python standard library. Runs offline against your own register.

```
$ python -m grc_tracker --as-of 2026-12-15
framework      : ISO/IEC 27001:2022 Annex A
as of          : 2026-12-15 (freshness 180 days)
controls       : 93
evidence items : 20 (unmapped: 1)
status         : covered=13, partial=3, stale=3, gap=74
coverage       : 14.0%
  A.8 Technological controls       8/34 = 23.5%
  A.5 Organisational controls      5/37 = 13.5%
  A.7 Physical controls            0/14 = 0.0%
  A.6 People controls              0/8 = 0.0%
open items     : 80
matrix_csv    : out\evidence-matrix.csv
gap_csv       : out\gap-register.csv
coverage_json : out\coverage.json
report_md     : out\report.md
```

The sample register deliberately covers only part of the control set, so the
gap register is the interesting output — exactly what it is for.

## Why this exists

"Are we ISO 27001 ready?" is really three questions: which controls have
evidence, which evidence is stale, and what is missing entirely? This tool
answers all three from a plain JSON register, with no database, no server,
and no invented mappings presented as fact:

1. **Every control, every time.** Coverage is computed against the full
   93-control Annex A set shipped in `frameworks/iso27001-2022.json`
   (37 organisational, 8 people, 14 physical, 34 technological) — not just
   the controls someone remembered to list.
2. **Freshness is evidence, not opinion.** Collected evidence older than
   `--freshness-days` (default 180) counts as *stale*, partial evidence as
   *partial*, and nothing at all as a *gap*. Unmapped register entries are
   reported, never silently dropped.
3. **Indicative mapping, labelled as such.** Each control carries an
   indicative NIST CSF 2.0 category mapping for orientation only. It is not
   authoritative — validate it against your own Statement of Applicability
   before using it in an audit.

## Inputs

A JSON evidence register: a list of objects with `control_id`, `title`,
`kind`, `owner`, `location`, `status` (`collected` / `partial` / `missing`)
and `last_reviewed`. See `examples/evidence-register.json`. The framework
definition, CLI defaults and thresholds are all overridable (`-f`, `-e`,
`--as-of`, `--freshness-days`, `--min-coverage`, `--top`).

## Usage

```bash
pip install -e .
grc-coverage                                   # sample register, defaults
grc-coverage -e my-register.json -o out --min-coverage 80
python -m grc_tracker -h                       # all options
```

Exit codes: `0` coverage meets `--min-coverage`, `1` below threshold,
`2` input or validation error — so it can gate a CI job or a review checklist.

## Outputs

| File | Contents |
| --- | --- |
| `evidence-matrix.csv` | One row per control: status, owners, evidence locations, freshness |
| `gap-register.csv` | Open items only, ordered by theme priority |
| `coverage.json` | Machine-readable coverage by theme and overall |
| `report.md` | Markdown summary with the top open items (`--top`) |

## Development

```bash
pip install -e .[dev]
ruff check .
pytest        # 29 tests
```

## Limitations

- Control titles are paraphrases of ISO/IEC 27001:2022 Annex A for
  identification; they are not the standard's text. Obtain the standard
  itself for an actual audit.
- The NIST CSF 2.0 mapping is indicative and unreviewed by any certification
  body. Nothing here is audit advice.
- Freshness is a date heuristic, not a judgement of evidence quality —
  stale-but-valid and fresh-but-worthless entries both occur in real
  registers. The tool flags them; a human still has to look.
- Coverage % counts controls with collected evidence. It says nothing about
  whether the underlying controls are implemented effectively.

MIT licence. See `SECURITY.md` for reporting issues and `CONTRIBUTING.md`
for local setup.
