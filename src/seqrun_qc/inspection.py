"""Inspect sample rows and file evidence from saved snapshots."""

from .reports import format_evidence, validate_destinations, write_json
from .snapshots import SCHEMA_VERSION, load_snapshot


def inspect_snapshot(path, sample_ids=(), *, json_report=None):
    snapshot = load_snapshot(path)
    all_rows = snapshot.run["rows"]
    selected = set(sample_ids)
    missing = selected.difference(row["sample_id"] for row in all_rows)
    if missing:
        raise ValueError(f"sample IDs not found in snapshot: {', '.join(map(repr, sorted(missing)))}")
    rows = [row for row in all_rows if not selected or row["sample_id"] in selected]
    step_names = [step["name"] for step in snapshot.run["steps"]]

    if json_report is not None:
        validate_destinations([json_report], [path])
        report = {
            "schema_version": SCHEMA_VERSION,
            "snapshot": str(path),
            "snapshot_schema_version": snapshot.version,
            "step_names": step_names,
            "rows": rows,
        }
        if snapshot.label is not None:
            report["run_label"] = snapshot.label
        write_json(json_report, report)

    print(f"Snapshot {str(path)!r} (schema {snapshot.version})")
    if snapshot.label is not None:
        print(f"Run label: {snapshot.label!r}")
    print(f"Rows selected: {len(rows)} of {len(all_rows)}.")
    for row in rows:
        print(f"  Row {row['row']} ({row['sample_id']!r})")
        for issue in row["issues"]:
            print(f"    Issue: {issue!r}")
        for name in step_names:
            if name in row["steps"]:
                result = row["steps"][name]
                print(f"    {name!r}: {result['status']}. {format_evidence(result['evidence'])!r}")
    if json_report is not None:
        print(f"JSON report: {json_report}")
    return 0
