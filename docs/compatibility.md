# Compatibility in seqrun-qc 1.x

Seqrun-qc uses [Semantic Versioning](https://semver.org/). Within 1.x, upgrades preserve the documented commands and options, exit-code meanings, and machine-readable fields described here. New commands, optional inputs, and additive report fields may appear in minor releases. Existing JSON consumers should read the fields they use and tolerate additional fields.

## Command-line interface

| Command | Inputs | Reports |
| --- | --- | --- |
| `check SAMPLE_SHEET OUTPUT_DIR` | CSV sample sheet and a directory. Optional `--config PATH` selects step definitions. | CSV at `--report PATH` or `seqrun-qc-status.csv`. Optional snapshot via `--json-report PATH`. |
| `compare BEFORE AFTER` | Two run snapshots, in before/after order. | Optional `--json-report PATH`, `--html-report PATH`, and `--csv-report PATH` (since 1.1). |
| `history SNAPSHOT SNAPSHOT SNAPSHOT [...]` | Three or more run snapshots, in run order. | Optional `--json-report PATH`, `--html-report PATH`, and `--csv-report PATH` (since 1.1). |
| `gate SNAPSHOT` | One run snapshot and either a repeatable `--require-complete STEP` or `--policy PATH`. | Optional `--json-report PATH`. |
| `validate SNAPSHOT [...]` (since 1.2) | One or more run snapshots. | Optional `--json-report PATH` with per-file results. |

`compare`, `history`, `gate`, and `validate` work from saved evidence. They can run after the original pipeline outputs have been moved or removed. Use the exit status and machine-readable reports in automation. Terminal wording and HTML markup can change within 1.x.

## Exit codes

| Command | `0` | `1` |
| --- | --- | --- |
| `check` | All rows validate and all checked steps are complete. | The report records at least one invalid row or non-complete step. |
| `compare`, `history` | The operation succeeds. | `--fail-on-regression` was supplied and at least one regression was found. |
| `gate` | All selected steps and sample requirements pass. | A required step is non-complete, a sample-sheet row is invalid, or the run falls below the sample minimum. |

Exit `1` is a completed evaluation, so any requested reports are written. Exit `2` means a usage, input validation, or I/O error. A regression for `compare` or `history` is a transition from complete to a non-complete status under the same step definition.

`validate` exits `0` if all snapshots are valid and `2` if any input is invalid or unreadable. A mixed batch still produces a requested validation report. A snapshot containing non-complete steps or sample-sheet issues can pass snapshot validation.

## CSV and JSON

The `check` CSV starts with `row,sample_id,read1,read2,issues`, followed by `<step>_status` and `<step>_evidence` for each step in config order. The default steps are `trim` then `qc`. Rows remain in sample-sheet order. The `row` column is the starting line number in the sample sheet, counting the header. Invalid rows retain their issues and have empty step columns. Step status values are `complete`, `failed`, `incomplete`, and `pending`.

The transition CSV has `interval,before_snapshot,after_snapshot,sample_id,step,before,after,change` in that order. `compare` always uses interval 1. `history` numbers intervals in supplied run order. The `change` values are `regression`, `recovery`, and `changed`. File paths reflect the supplied snapshot arguments, and formula-like cells receive an apostrophe prefix for spreadsheet use.

The `schema_version` field versions each JSON format independently of the package version. Version 1 is supported for the following formats.

| Document | Version 1 fields |
| --- | --- |
| Check snapshot | `steps`, `status_totals`, `rows`. Each row includes `row`, `sample_id`, `read1`, `read2`, `issues`, and `steps`. A step result contains `status` and `evidence` with `directory`, `present`, and `absent`. |
| Compare report | `validation`, `status_totals`, `added_samples`, `removed_samples`, `added_steps`, `removed_steps`, `changed_definitions`, `transitions`, `counts`, and `samples`. The per-sample results include before/after evidence when available. |
| History report | `snapshots`, `counts`, and `intervals`, all in supplied run order where applicable. Each interval has the comparison fields except the per-sample `samples` array and its own `schema_version`. |
| Gate report | `required_steps`, `passed`, `valid_samples`, `invalid_rows`, and `unmet_steps`. Policy-based evaluations also include `minimum_valid_samples`. |
| Gate policy input | Required `required_steps` and optional `minimum_valid_samples`, with a default of one. The input must explicitly declare `schema_version: 1`. |
| Validation report | `valid_count`, `invalid_count`, and `results` in argument order. Each result includes `path`, `valid`, and either `snapshot_schema_version` or a human-readable `error`. |

Snapshots and gate policies with unsupported schema versions are rejected with exit `2`. Snapshot validation includes consistency between the saved status and file evidence. Step configs use the documented [pipeline configuration fields](../README.md#configure-pipeline-steps). Their default directories and markers are preserved.

## Upgrading from 0.x

Install from the [v1.0.0 tag](https://github.com/jec063/seqrun-qc/releases/tag/v1.0.0) in a fresh virtual environment. Existing version 1 snapshots and gate policies can be used as-is. CI compares the original v0.1.0 demo CSV with current output and exercises v0.2.0 snapshots in the installed CLI. It builds and checks wheel and source distributions on Python 3.10 and 3.12.
