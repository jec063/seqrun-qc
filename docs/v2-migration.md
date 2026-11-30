# Snapshot migration for seqrun-qc 2.0

Seqrun-qc 2.0 changes the default **JSON snapshot** written by `check`. The envelope identifies the artifact as `seqrun-qc.snapshot` and keeps the run data separate from document-level fields. Scripts that handle multiple JSON report types can use `kind` to identify saved runs.

| Schema | Document shape |
| --- | --- |
| 1 (1.x default) | `schema_version: 1`, with `steps`, `status_totals`, and `rows` at the top level. |
| 2 (2.x default) | `schema_version: 2`, `kind: "seqrun-qc.snapshot"`, and a `run` object containing `steps`, `status_totals`, and `rows`. |

The run data and evidence rules are the same in both versions. Seqrun-qc 2.0 reads both formats. You can mix them in `compare`, `history`, and `validate`, or use either to run a `gate`. CSV output, other JSON report formats, and existing evaluation exit codes continue to work as documented.

## Verify your snapshots before switching

Install it in a separate virtual environment.

```sh
python3 -m venv .venv-v2
.venv-v2/bin/python -m pip install 'git+https://github.com/jec063/seqrun-qc.git@v2.0.0'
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

For custom JSON readers, use `schema_version` to select the layout and check `kind` before reading `run` for schema 2. Keep your original snapshots until version 2 gives the expected results in your workflow. CI checks both directions with a separate installation of v1.2.0.

Since 2.2, schema 2 snapshots can carry a top-level `label`. Migrating to schema 2 preserves an existing label. Downgrading to schema 1 keeps the run data and omits the label. Keep the schema 2 snapshot if you need the label later. When generating a new schema 1 snapshot for 1.x, omit `--run-label`.
