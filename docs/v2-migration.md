# Snapshot migration for the seqrun-qc 2.0 release candidate

The release candidate changes the default **JSON snapshot** written by `check`. The envelope identifies the artifact as `seqrun-qc.snapshot` and keeps the run data separate from document-level fields. This matters when a directory contains several JSON report types and an automation needs to distinguish saved runs from other reports.

| Schema | Document shape |
| --- | --- |
| 1 (1.x default) | `schema_version: 1`, with `steps`, `status_totals`, and `rows` at the top level. |
| 2 (candidate default) | `schema_version: 2`, `kind: "seqrun-qc.snapshot"`, and a `run` object containing `steps`, `status_totals`, and `rows`. |

The run data and evidence rules are the same in both versions. The candidate reads both formats. You can mix them in `compare`, `history`, and `validate`, or use either to run a `gate`. CSV output, other JSON report formats, and existing evaluation exit codes continue to work as documented.

## Try the candidate before switching

Install it in a separate virtual environment.

```sh
python3 -m venv .venv-v2
.venv-v2/bin/python -m pip install 'git+https://github.com/jec063/seqrun-qc.git@v2.0.0-rc.1'
qc=.venv-v2/bin/seqrun-qc
"$qc" validate saved-run.json
"$qc" migrate saved-run.json --json-report saved-run-v2.json
"$qc" validate saved-run.json saved-run-v2.json
```

Migration checks the input before writing to a separate destination. It keeps the run data, including saved file evidence, without accessing original pipeline outputs. A valid conversion exits `0`. Invalid input or an unusable destination exits `2`.

A 1.x reader expects schema 1. While updating downstream readers, use `check --json-report PATH --snapshot-version 1` for new snapshots or convert a schema 2 snapshot to a separate schema 1 copy.

```sh
"$qc" migrate saved-run-v2.json --snapshot-version 1 --json-report saved-run-v1.json
```

For custom JSON readers, use `schema_version` to select the layout and check `kind` before reading `run` for schema 2. Keep your original snapshots until the candidate gives the expected results in your workflow.
