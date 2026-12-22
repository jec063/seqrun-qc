# seqrun-qc

[![Python CI](https://github.com/jec063/seqrun-qc/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jec063/seqrun-qc/actions/workflows/ci.yml)
[![Debian packaging](https://github.com/jec063/seqrun-qc/actions/workflows/debian-packaging.yml/badge.svg?branch=main)](https://github.com/jec063/seqrun-qc/actions/workflows/debian-packaging.yml)

`seqrun-qc check` validates paired-end read paths and reports pipeline status from files already on disk. It checks file presence without reading FASTQ contents or running pipeline steps.

Use it to find missing files, compare reruns and flag regressions before
downstream analysis. [Compare two runs](#rerun-quick-start) or
[set a quality gate](#require-selected-steps-for-a-ci-gate).

## Install and run

Use Python 3.10–3.15 with this checkout. The CLI has no third-party runtime
dependencies. For a packaged installation, download the wheel from the
[latest GitHub release](https://github.com/jec063/seqrun-qc/releases/latest)
and install it in a virtual environment with `python -m pip install <wheel-path>`.
For v2.7.0, use Python 3.10–3.14.

### Quick start

Run these commands from the repository root. The synthetic demo deliberately
includes duplicate IDs and a missing input, so the last command exits with
code 1. Inspect the CSV for the affected samples.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/seqrun-qc --version
.venv/bin/seqrun-qc --help
.venv/bin/seqrun-qc check demo/samples.csv demo/output --report /tmp/seqrun-qc-demo.csv
```

The demo prints this summary alongside the individual row issues.

```text
6 rows checked, 2 need correction.
  Row 3 (duplicate): duplicate sample_id
  Row 4 (duplicate): duplicate sample_id; missing read2 file: reads/absent.fastq
Steps: 2 complete, 1 failed, 1 incomplete, 4 pending.
CSV report: /tmp/seqrun-qc-demo.csv
```

For your own run, replace the sample sheet and pipeline output directory. If you omit `--report`, the command writes `seqrun-qc-status.csv` in the current directory. An existing report at the selected path is overwritten.

## Debian and Ubuntu

The Debian package uses the system Python and installs the CLI and a
section 1 manual. GitHub Actions checks Debian 13 and Ubuntu 24.04 and 26.04 on
amd64. Native `autopkgtest` exercises the installed CLI. Lifecycle tests
cover upgrades, reinstallation, removal and purge while checking that saved
reports survive. Local paired builds compare the binary and source artifacts
byte for byte within each distribution.

To build locally on the matching amd64 distribution, follow the
[build prerequisites](tests/packaging/README.md#reproduce-the-packaging-workflow).
The paired verifier also needs Python 3.11 or newer and GNU diffutils.
On Debian 13, run the following in Bash from a trusted checkout.
The first command creates a private workspace. The rebuild command runs two
complete pipelines and keeps the verified local packages.

```sh
work=$(mktemp -d)
tests/packaging/reproducible.sh debian-13 "$work/pair" &&
  sudo apt install "$work"/pair/reference/seqrun-qc_*_all.deb
```

For Ubuntu use `ubuntu-24.04` or `ubuntu-26.04` in place of `debian-13`.
Run `seqrun-qc --help` or `man 1 seqrun-qc` after installation.

See the [packaging guide](tests/packaging/README.md) and
[reproducible build instructions](tests/packaging/REPRODUCIBILITY.md).
The package is under development and is not offered through the official
Debian or Ubuntu repositories.

## Sample sheet

Use UTF-8 CSV with unique column names and at least `sample_id`, `read1`, and `read2`. Extra columns are ignored. Values in the required columns are trimmed. IDs are case-sensitive and may contain ASCII letters, digits, underscores, hyphens and periods, with a letter, digit, underscore or hyphen first. This makes each ID a single directory name. Read paths can be absolute or relative to the sample sheet's directory. Each must point to a regular file.

The report has one record per input row in sheet order. The `row` column gives its starting line in the CSV, counting the header as line 1. Rows with validation issues list all detected corrections and have empty step columns. Every occurrence of a duplicate ID is flagged.

## Pipeline file conventions

Place each step's files under `OUTPUT_DIR/SAMPLE_ID/STEP/`. Steps are assessed independently. By default the command checks these two steps in order.

| Step | Expected output files |
| --- | --- |
| `trim` | `read1.trimmed.fastq` and `read2.trimmed.fastq` |
| `qc` | `metrics.tsv` |

Each step uses `done.marker` for completion and `failed.txt` for an explicit failure. A marker can be empty. The CSV evidence lists the step directory and which known files are present or absent. Unrecognized files are ignored.

| Status | Evidence |
| --- | --- |
| `complete` | Completion marker and every expected output file are present. |
| `failed` | Failure record is present and the completion marker is absent, even if outputs remain. |
| `incomplete` | Both records are present, the completion marker lacks expected outputs, or outputs exist without either record. |
| `pending` | Neither record nor any expected output is present. |

Exit code `0` means every row validates and all checked steps are complete. Exit code `1` means the report was written and at least one row or step needs attention. Exit code `2` means a usage, input, or I/O error prevented a successful check.

## Configure pipeline steps

Pass `--config PATH` to replace the default steps with an ordered list from a UTF-8 JSON file.

```json
{
  "steps": [
    {"name": "align", "outputs": ["aligned.bam", "aligned.bam.bai"]},
    {"name": "qc", "outputs": ["metrics.tsv"]}
  ]
}
```

The `steps` list and each step's `outputs` list must be nonempty. Step names must be unique regardless of case. Step names and expanded output and marker filenames must each be a single safe path component. Avoid path separators, control characters, Windows-reserved characters and device names, and trailing dots or spaces. Output and marker filenames within a step must be distinct regardless of case. Use the spelling and case of the files on disk.

The same directory layout, markers, and status rules apply. The CSV adds a status and evidence column for each configured step in the order listed. An invalid config exits with code `2` without changing the report.

After installing, run the custom demo from the repository root.

```sh
.venv/bin/seqrun-qc check demo/custom/samples.csv demo/custom/output --config demo/custom/steps.json --report /tmp/seqrun-qc-custom.csv
```

The one sample has two complete steps and exits with code `0`. The report lists `align_status`, `align_evidence`, `qc_status`, and `qc_evidence` in that order after the sample columns. The tiny alignment files are empty placeholders because the CLI checks file presence.

### Flat and nested layouts

Each step can override where its files are stored and how its markers are named.

| Optional field | Default | Example |
| --- | --- | --- |
| `directory` | `{sample_id}/{step}` | `.` for `OUTPUT_DIR`, or `results/{sample_id}/{step}` for nested output |
| `done_marker` | `done.marker` | `{sample_id}.done` |
| `failed_marker` | `failed.txt` | `{sample_id}.failed` |

These fields and each entry in `outputs` accept `{sample_id}` and `{step}`, for example `{sample_id}.filtered.bam`. Use `/` between directory components. Directories must be relative to `OUTPUT_DIR` and cannot contain `..`. Any symlink used by an expanded path must resolve inside `OUTPUT_DIR`. Invalid templates, unsafe paths, and filenames that collide after expansion exit with code `2` and leave the report untouched.

Run the flat demo from the repository root.

```sh
.venv/bin/seqrun-qc check demo/flat/samples.csv demo/flat/output --config demo/flat/steps.json --report /tmp/seqrun-qc-flat.csv
```

Both samples share one output directory. The `complete` sample has both empty BAM placeholders and its done marker. The `missing-index` sample has a BAM and done marker but no index, so its alignment step is incomplete. The command writes the report and exits with code `1`.

## Expected demo results

The six rows use tiny synthetic FASTQ files and mock outputs included in the repository. The demo intentionally exits with code `1`.

| CSV line | Sample | Trim | QC | Row issue |
| --- | --- | --- | --- | --- |
| 2 | success | complete | complete | |
| 3 | duplicate | | | Duplicate ID |
| 4 | duplicate | | | Duplicate ID and missing read2 file |
| 5 | failure | failed | pending | |
| 6 | interrupted | incomplete | pending | |
| 7 | pending | pending | pending | |

The terminal summary reports **6 rows checked, 2 needing correction** and **2 complete, 1 failed, 1 incomplete, 4 pending** steps.

Run the tests after installation with `.venv/bin/python -m unittest discover -s tests -v`.

## Save and compare run snapshots

Pass `--json-report PATH` to `check` to save a snapshot alongside the CSV. Later, run `compare BEFORE.json AFTER.json` to compare the saved results even if the original files have moved. Reports require an existing parent directory. Output paths must be distinct from inputs and each other.

Add `--run-label LABEL` when saving a schema 2 snapshot to name the run independently of its filename. Labels must be nonblank printable text. They appear in the HTML and JSON from `compare`, `history`, and `gate`, and in the JSON from `validate`. Labels do not affect sample matching or the gate result.

### Rerun quick start

Run this from the repository root after installing. Each check exits with code `1` because each snapshot has one incomplete step.

```sh
reports=$(mktemp -d)
qc=.venv/bin/seqrun-qc
"$qc" check demo/rerun/samples.csv demo/rerun/before --config demo/flat/steps.json \
  --report "$reports/before.csv" --json-report "$reports/before.json" --run-label 'Before rerun' || test "$?" -eq 1
"$qc" check demo/rerun/samples.csv demo/rerun/after --config demo/flat/steps.json \
  --report "$reports/after.csv" --json-report "$reports/after.json" --run-label 'After rerun' || test "$?" -eq 1
"$qc" compare "$reports/before.json" "$reports/after.json" \
  --json-report "$reports/comparison.json" --html-report "$reports/comparison.html" \
  --csv-report "$reports/comparison.csv"
printf 'Open %s/comparison.html in your browser\n' "$reports"
```

The embedded styles and saved evidence let you open the HTML report offline.

| Sample | Before | After | Explanation |
| --- | --- | --- | --- |
| `recovers` | incomplete | complete | Its missing BAM index appears. |
| `regresses` | complete | incomplete | Its BAM disappears. |
| `unchanged` | complete | complete | Both expected outputs remain present. |

To make a regression fail a script, add `--fail-on-regression`. This demo exits with code `1` when you run:

```sh
"$qc" compare "$reports/before.json" "$reports/after.json" --fail-on-regression
```

### Snapshot JSON schemas

Seqrun-qc 2.0 writes schema 2 by default. It places the run data under a `run` object and adds `kind: "seqrun-qc.snapshot"` alongside `schema_version: 2`. Schema 1 places the same run data at the root with `schema_version: 1`. Use `--snapshot-version 1` to keep writing snapshots for 1.x readers.

Schema 2 stores an optional run label in the top-level `label` field. When at least one snapshot has a label, comparison JSON includes a `run_labels` object with `before` and `after` keys. History JSON includes a `run_labels` array in run order. Unlabeled entries are `null`. Gate and validation JSON use `run_label` when a label is present.

Export JSON Schema (Draft 2020-12) on standard output for use in other tools.

```sh
seqrun-qc schema > snapshot-v2.schema.json
seqrun-qc schema --snapshot-version 1 > snapshot-v1.schema.json
```

These schemas check document structure. Use `seqrun-qc validate` for checks that depend on relationships in the data, such as matching statuses to file evidence or checking saved totals.

### Inspect saved samples

Use `inspect` to see the status and evidence for samples in a schema 1 or 2 snapshot, even after the pipeline files have moved. For example, after the [rerun quick start](#rerun-quick-start):

```sh
"$qc" inspect "$reports/after.json" --sample-id regresses --json-report "$reports/sample.json"
```

Omit `--sample-id` to see every row. Repeat it to select multiple exact IDs. The output preserves sample-sheet order and includes duplicate or invalid rows with their validation messages.

The optional JSON report keeps the saved rows, their evidence, and ordered step names. It also includes the source snapshot path, its schema version, and its run label if present. Successful inspection exits `0` even if the selected rows have issues or unmet steps. An unknown sample ID, invalid snapshot, or unusable report path exits `2`.

| Field | Contents |
| --- | --- |
| `steps` | Ordered array of step definitions with `name`, `directory`, `done_marker`, `failed_marker`, and an ordered `outputs` array. Omitted config fields are stored with their defaults. |
| `status_totals` | Object with integer counts for `complete`, `failed`, `incomplete`, and `pending`. |
| `rows` | Array in sample-sheet order. Each row has its original starting line number (`row`), the three sample-sheet fields, an `issues` array, and a `steps` object keyed by step name. |

A valid row has one result for each configured step. A result has a `status` string and an `evidence` object with a `directory` string and `present` and `absent` filename arrays. Each expanded output and marker filename must appear exactly once across those arrays, and the saved status must agree with the evidence. Comparison checks these rules offline. Invalid rows, including duplicate IDs, are kept with their validation messages and an empty `steps` object.

### Comparison and exit codes

Comparison matches valid rows by exact sample ID and steps by exact name. A sample that becomes invalid appears as removed from the valid sample set. A step with a changed definition appears separately from status transitions. Step list order has no effect on matching. In a step definition, its directory, marker templates, and ordered outputs are compared as stored. A regression moves from complete to any other status. A recovery moves from a non-complete status to complete.

The comparison JSON also has `schema_version: 1`. It includes `validation` and `status_totals` for both sides, lists of added and removed samples and steps, `changed_definitions`, `transitions`, and summary `counts`. Its `samples` array carries per-step results with before and after evidence, using `null` when a result exists on only one side.

Use `--csv-report` with `compare` or `history` to export status transitions for spreadsheets. The columns are `interval,before_snapshot,after_snapshot,sample_id,step,before,after,change`. Intervals are numbered from 1. Unchanged statuses and changes to step definitions stay out of the transition list. With no transitions, the CSV contains just the header. Formula-like cells are prefixed with an apostrophe. JSON retains the original values.

Repeat `--sample-id ID` with `compare` or `history` to select exact sample IDs. The filter applies to sample changes, status counts, validation counts, and regression exit codes. Changes to step definitions still describe the run configuration. An ID may be absent in some snapshots. If it is absent from all supplied snapshots, the command exits `2`. JSON and HTML reports identify the active filter.

```sh
"$qc" compare "$reports/before.json" "$reports/after.json" --sample-id recovers --fail-on-regression
```

This exits `0` because the selected sample recovered. Omit `--sample-id` to check regressions across the full run.

| Command | Exit code | Meaning |
| --- | --- | --- |
| `check` | `0` | Every row validates and all checked steps are complete. |
| `check` | `1` | Reports were written and at least one row or step needs attention. |
| `compare` | `0` | Comparison succeeded. This is the default even if there are regressions. |
| `compare --fail-on-regression` | `1` | Comparison succeeded and at least one step regressed under the same definition. Requested reports are still written. |
| Any command | `2` | Usage, validation, or I/O error, including an unsupported snapshot schema. |

### Track changes over several reruns

Use `history` with three or more snapshots in run order. It compares each adjacent pair, so a regression still appears in the history if the last run has recovered. It uses the same matching rules as `compare`, including separate handling for changed step definitions. The original pipeline files can be moved or removed.

After the [rerun quick start](#rerun-quick-start), capture the final demo run and compare the three snapshots.

```sh
"$qc" check demo/rerun/samples.csv demo/rerun/final --config demo/flat/steps.json \
  --report "$reports/final.csv" --json-report "$reports/final.json" --run-label 'Final rerun'
"$qc" history "$reports/before.json" "$reports/after.json" "$reports/final.json" \
  --json-report "$reports/history.json" --html-report "$reports/history.html" \
  --csv-report "$reports/history.csv"
printf 'Open %s/history.html in your browser\n' "$reports"
```

The demo reports three transitions across two intervals, with one regression and two recoveries. The standalone HTML report shows status totals and validation counts for each snapshot. Expand or collapse an interval to inspect its transitions and sample, step, and definition changes. The report works offline.

The JSON includes a schema version, ordered snapshot paths, aggregate counts, and ordered interval summaries with transitions, validation counts, and sample and step changes.

`history` exits `0` after a successful comparison. With `--fail-on-regression`, it writes the requested report and exits `1` if any interval had a regression.

### Require selected steps for a CI gate

Use `gate` on a saved snapshot to require specific steps. Every valid sample must have those steps complete. Repeat `--require-complete STEP` for multiple steps. Any sample-sheet validation issues or an empty run fail the gate. Steps outside the selected list do not affect the result. The command validates the saved evidence and works offline.

After the rerun and history demos, try the gate on the second and final snapshots:

```sh
"$qc" gate "$reports/after.json" --require-complete align \
  --json-report "$reports/gate-after.json" --html-report "$reports/gate-after.html" || test "$?" -eq 1
"$qc" gate "$reports/final.json" --require-complete align \
  --json-report "$reports/gate-final.json" --html-report "$reports/gate-final.html"
```

The second snapshot exits `1` because the `regresses` sample is missing its BAM. The final snapshot exits `0` because all three samples have completed alignment. Exit `2` indicates an invalid argument, snapshot, or report destination. Unknown step names are errors.

The optional JSON report includes the gate result (`passed`), selected steps, valid sample count, invalid rows, and unmet required steps with their saved evidence. The report is written on either a pass or a gate failure.

Open the standalone HTML report in a browser to review the outcome, sample minimum, invalid rows, and saved file evidence for unmet steps. It works offline and is written on both exit `0` and exit `1`. Request HTML on its own or alongside JSON.

#### Reuse a gate policy

Store gate rules in a JSON file and pass it with `--policy` in place of the `--require-complete` flags. For example, [the demo policy](demo/rerun/gate-policy.json) requires completed alignment for at least three valid samples.

```json
{
  "schema_version": 1,
  "required_steps": ["align"],
  "minimum_valid_samples": 3
}
```

```sh
"$qc" gate "$reports/final.json" --policy demo/rerun/gate-policy.json \
  --json-report "$reports/gate-policy-result.json"
```

`required_steps` must contain one or more distinct step names. `minimum_valid_samples` is an optional positive integer and defaults to one. Rows with validation issues still fail the gate even when the sample minimum is met. A policy report also includes the effective `minimum_valid_samples`. An unmet minimum exits `1`, and an invalid policy exits `2`.

#### Gate selected samples

Repeat `--sample-id ID` to gate exact sample IDs. A policy can also declare a nonempty `sample_ids` array of distinct IDs, as in the [scoped demo policy](demo/rerun/scoped-gate-policy.json). A policy with `sample_ids` cannot be combined with command-line sample filters.

```sh
"$qc" gate "$reports/after.json" --policy demo/rerun/scoped-gate-policy.json \
  --json-report "$reports/gate-scoped.json" --html-report "$reports/gate-scoped.html"
```

The scoped demo passes because the selected sample completed alignment. Counts, row validation issues, and the minimum sample requirement apply to selected rows. Unknown IDs exit `2`. Filtered JSON includes a `sample_filter` array, and the terminal and HTML reports display the selection. Without a selection, the gate checks the whole run.

## Testing and compatibility

[GitHub Actions](https://github.com/jec063/seqrun-qc/actions) runs the
Python test matrix and Linux packaging checks. See the [1.x compatibility
contract](docs/compatibility.md) and the [2.0 migration guide](docs/v2-migration.md)
when working with older snapshots.

The [release guide](docs/releases.md) describes how GitHub Actions verifies the wheel and source distribution before attaching them to a draft release.

CI checks the original v0.1.0 step config and its CSV output. It compares v0.2.0 snapshots with newly generated snapshots, checks rollback with v1.2.0, and verifies that v2.0.0 reads current labeled snapshots. An independent JSON Schema validator checks both snapshot schemas. CI also installs the wheel and source distribution in fresh virtual environments and runs the suite from the unpacked source distribution.

Before upgrading a workflow that uses saved runs, validate a batch with the new CLI in a separate environment. For example, after the [rerun quick start](#rerun-quick-start):

```sh
"$qc" validate "$reports/before.json" "$reports/after.json" \
  --json-report "$reports/validation.json"
```

`validate` checks the snapshot schema and evidence offline and returns `0` if every snapshot is valid or `2` if any snapshot is unreadable or invalid. It checks the whole batch and can write results for both valid and invalid inputs to a separate JSON report. Keep the original snapshots so the same inputs can be checked again after an upgrade. A valid snapshot may still record pipeline failures or sample-sheet issues. Use `gate` to decide whether to proceed with a run.

## License

Original project material is distributed under the [MIT License](LICENSE).
See [third-party material](THIRD_PARTY.md) for the template attribution.
