"""Evaluate required pipeline steps from saved run evidence."""

import json

from .html_report import render_gate_html
from .reports import format_evidence, validate_destinations, write_json
from .sample_selection import matching_rows, require_found_samples
from .snapshots import SCHEMA_VERSION, load_snapshot, reject_json_constant


POLICY_SCHEMA_VERSION = 1


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate field {key!r}")
        result[key] = value
    return result


def policy_names(values, field, kind):
    if not isinstance(values, list) or not values or any(
        not isinstance(value, str) or not value.strip() for value in values
    ):
        raise ValueError(f"{field} must be a nonempty list of nonblank {kind}")
    if len(set(values)) != len(values):
        raise ValueError(f"{field} must not contain duplicates")
    return values


def load_policy(path):
    try:
        with path.open(encoding="utf-8") as handle:
            document = json.load(
                handle, object_pairs_hook=unique_fields, parse_constant=reject_json_constant
            )
        if not isinstance(document, dict):
            raise ValueError("expected a JSON object")
        version = document.get("schema_version")
        if type(version) is not int or version != POLICY_SCHEMA_VERSION:
            raise ValueError(f"unsupported policy schema version {version!r}")
        unknown = document.keys() - {
            "schema_version", "required_steps", "minimum_valid_samples", "sample_ids",
        }
        if unknown:
            raise ValueError(f"unknown policy fields: {', '.join(map(repr, sorted(unknown)))}")
        steps = policy_names(document.get("required_steps"), "required_steps", "step names")
        samples = ()
        if "sample_ids" in document:
            samples = policy_names(document["sample_ids"], "sample_ids", "sample IDs")
        minimum = document.get("minimum_valid_samples", 1)
        if type(minimum) is not int or minimum < 1:
            raise ValueError("minimum_valid_samples must be a positive integer")
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"invalid gate policy {path}: {exc}") from exc
    return steps, minimum, samples


def gate(snapshot_path, required_steps, *, policy_path=None, json_report=None, html_report=None,
         sample_ids=()):
    minimum = 1
    if policy_path is not None:
        required_steps, minimum, policy_samples = load_policy(policy_path)
        if sample_ids and policy_samples:
            raise ValueError("--sample-id cannot be combined with policy sample_ids")
        sample_ids = policy_samples or sample_ids
    snapshot = load_snapshot(snapshot_path)
    configured = [step["name"] for step in snapshot.run["steps"]]
    required = set(required_steps)
    unknown = sorted(required.difference(configured))
    if unknown:
        names = ", ".join(map(repr, unknown))
        available = ", ".join(map(repr, configured))
        raise ValueError(f"unknown required steps: {names}. Available steps: {available}")
    selected = [name for name in configured if name in required]
    sample_filter = set(sample_ids)
    rows = matching_rows(snapshot.run["rows"], sample_filter)
    if sample_filter:
        require_found_samples(sample_filter, (row["sample_id"] for row in rows))

    invalid_rows = []
    unmet_steps = []
    valid_samples = 0
    for row in rows:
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

    passed = valid_samples >= minimum and not invalid_rows and not unmet_steps
    report = {
        "schema_version": SCHEMA_VERSION,
        "required_steps": selected,
        "passed": passed,
        "valid_samples": valid_samples,
        "invalid_rows": invalid_rows,
        "unmet_steps": unmet_steps,
    }
    if sample_filter:
        report["sample_filter"] = sorted(sample_filter)
    if policy_path is not None:
        report["minimum_valid_samples"] = minimum
    if snapshot.label is not None:
        report["run_label"] = snapshot.label
    destinations = [path for path in (json_report, html_report) if path is not None]
    if destinations:
        inputs = [snapshot_path] if policy_path is None else [snapshot_path, policy_path]
        validate_destinations(destinations, inputs)
    if json_report is not None:
        write_json(json_report, report)
    if html_report is not None:
        html_report.write_text(render_gate_html(report), encoding="utf-8", errors="xmlcharrefreplace")

    print(f"QC gate {'passed' if passed else 'failed'}.")
    print(f"Required steps: {', '.join(map(repr, selected))}.")
    if sample_filter:
        print("Sample filter: " + ", ".join(map(repr, report["sample_filter"])))
    print(f"Valid samples: {valid_samples}. Invalid rows: {len(invalid_rows)}. "
          f"Unmet required steps: {len(unmet_steps)}.")
    if valid_samples < minimum and minimum > 1:
        print(f"At least {minimum} valid samples are required.")
    elif not valid_samples:
        print("At least one valid sample is required.")
    for row in invalid_rows:
        print(f"  Row {row['row']} ({row['sample_id']!r}): {'; '.join(row['issues'])!r}")
    for item in unmet_steps:
        print(f"  {item['sample_id']!r} / {item['step']!r}: {item['status']}. "
              f"{format_evidence(item['evidence'])!r}")
    if json_report is not None:
        print(f"JSON report: {json_report}")
    if html_report is not None:
        print(f"HTML report: {html_report}")
    return int(not passed)
