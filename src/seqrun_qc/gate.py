"""Evaluate required pipeline steps from saved run evidence."""

from .reports import format_evidence, validate_destinations, write_json
from .snapshots import SCHEMA_VERSION, load_snapshot


def gate(snapshot_path, required_steps, *, json_report=None):
    snapshot = load_snapshot(snapshot_path)
    configured = [step["name"] for step in snapshot["steps"]]
    required = set(required_steps)
    unknown = sorted(required.difference(configured))
    if unknown:
        names = ", ".join(map(repr, unknown))
        available = ", ".join(map(repr, configured))
        raise ValueError(f"unknown required steps: {names}. Available steps: {available}")
    selected = [name for name in configured if name in required]

    invalid_rows = []
    unmet_steps = []
    valid_samples = 0
    for row in snapshot["rows"]:
        sample_id = row["sample_id"]
        if row["issues"]:
            invalid_rows.append({"row": row["row"], "sample_id": sample_id, "issues": row["issues"]})
            continue
        valid_samples += 1
        for name in selected:
            result = row["steps"][name]
            if result["status"] != "complete":
                unmet_steps.append({
                    "sample_id": sample_id, "step": name,
                    "status": result["status"], "evidence": result["evidence"],
                })

    passed = valid_samples > 0 and not invalid_rows and not unmet_steps
    report = {
        "schema_version": SCHEMA_VERSION,
        "required_steps": selected,
        "passed": passed,
        "valid_samples": valid_samples,
        "invalid_rows": invalid_rows,
        "unmet_steps": unmet_steps,
    }
    if json_report is not None:
        validate_destinations([json_report], [snapshot_path])
        write_json(json_report, report)

    print(f"QC gate {'passed' if passed else 'failed'}.")
    print(f"Required steps: {', '.join(map(repr, selected))}.")
    print(f"Valid samples: {valid_samples}. Invalid rows: {len(invalid_rows)}. "
          f"Unmet required steps: {len(unmet_steps)}.")
    if not valid_samples:
        print("At least one valid sample is required.")
    for row in invalid_rows:
        print(f"  Row {row['row']} ({row['sample_id']!r}): {'; '.join(row['issues'])!r}")
    for item in unmet_steps:
        print(f"  {item['sample_id']!r} / {item['step']!r}: {item['status']}. "
              f"{format_evidence(item['evidence'])!r}")
    if json_report is not None:
        print(f"JSON report: {json_report}")
    return int(not passed)
