"""Read and validate the versioned snapshot format without consulting pipeline files."""

import json
from collections import Counter
from dataclasses import dataclass

from .pipeline import expand_template, step_status, validate_placeholders

SCHEMA_VERSION = 1
SNAPSHOT_VERSION = 2
SNAPSHOT_VERSIONS = (1, 2)
SNAPSHOT_KIND = "seqrun-qc.snapshot"
STATUSES = ("complete", "failed", "incomplete", "pending")
DEFINITION_FIELDS = ("name", "directory", "done_marker", "failed_marker", "outputs")


@dataclass(frozen=True)
class Snapshot:
    version: int
    run: dict
    label: str | None = None


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def reject_json_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def validate_run_label(label):
    if not isinstance(label, str) or not label.strip() or not label.isprintable():
        raise ValueError("run label must be nonblank printable text")


def validate_step_result(sample_id, definition, result, label):
    if not isinstance(result, dict) or result.get("status") not in STATUSES:
        raise ValueError(f"{label} has an invalid status")
    evidence = result.get("evidence")
    if (
        not isinstance(evidence, dict)
        or not isinstance(evidence.get("directory"), str)
        or not strings(evidence.get("present"))
        or not strings(evidence.get("absent"))
    ):
        raise ValueError(f"{label} has invalid file evidence")

    done, failed, *outputs = (
        expand_template(template, sample_id, definition["name"])
        for template in (definition["done_marker"], definition["failed_marker"], *definition["outputs"])
    )
    expected = (done, failed, *outputs)
    if len({name.casefold() for name in expected}) != len(expected):
        raise ValueError(f"{label} has colliding expanded filenames")
    present = evidence["present"]
    if Counter(present + evidence["absent"]) != dict.fromkeys(expected, 1):
        raise ValueError(f"{label} file evidence must list each expected filename exactly once")
    status = step_status(present, outputs, done, failed)
    if result["status"] != status:
        raise ValueError(f"{label} saved status {result['status']!r} contradicts file evidence "
                         f"(expected {status!r})")


def validate_run(snapshot):
    steps = snapshot.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps must be a nonempty list")
    names = set()
    for step in steps:
        if not isinstance(step, dict) or any(
            not isinstance(step.get(key), str) or not step[key]
            for key in DEFINITION_FIELDS[:-1]
        ):
            raise ValueError("each step requires a name, directory, done marker, and failed marker")
        outputs = step.get("outputs")
        if not strings(outputs) or not outputs or not all(outputs):
            raise ValueError(f"step {step['name']!r} requires a nonempty list of output filenames")
        for template in (step["done_marker"], step["failed_marker"], *outputs):
            validate_placeholders(template, f"step {step['name']!r} filename template {template!r}")
        name = step["name"].casefold()
        if name in names:
            raise ValueError(f"duplicate step name {step['name']!r}")
        names.add(name)
    definitions = {step["name"]: step for step in steps}

    rows = snapshot.get("rows")
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    lines = set()
    valid_ids = set()
    invalid_ids = set()
    counts = dict.fromkeys(STATUSES, 0)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each row must be an object")
        line = row.get("row")
        if type(line) is not int or line < 2 or line in lines:
            raise ValueError(f"invalid or duplicate sample-sheet row number {line!r}")
        lines.add(line)
        if any(not isinstance(row.get(key), str) for key in ("sample_id", "read1", "read2")):
            raise ValueError(f"row {line} requires string sample_id, read1, and read2 fields")
        issues = row.get("issues")
        results = row.get("steps")
        if not strings(issues) or not isinstance(results, dict):
            raise ValueError(f"row {line} requires an issues list and step results object")
        sample_id = row["sample_id"]
        if issues:
            if results:
                raise ValueError(f"row {line} has validation issues and step results")
            invalid_ids.add(sample_id)
            continue
        if not sample_id or sample_id in valid_ids:
            raise ValueError(f"row {line} has a blank or duplicate valid sample ID")
        valid_ids.add(sample_id)
        if results.keys() != definitions.keys():
            raise ValueError(f"row {line} must have a result for each declared step")
        for name, result in results.items():
            label = f"sample {sample_id!r}, step {name!r} (row {line})"
            validate_step_result(sample_id, definitions[name], result, label)
            counts[result["status"]] += 1
    if valid_ids & invalid_ids:
        raise ValueError("a sample ID appears in both valid and invalid rows")

    totals = snapshot.get("status_totals")
    if (
        not isinstance(totals, dict)
        or any(type(value) is not int for value in totals.values())
        or totals != counts
    ):
        raise ValueError("status totals do not match the step results")


def decode_snapshot(document):
    if not isinstance(document, dict):
        raise ValueError("expected a JSON object")
    version = document.get("schema_version")
    if type(version) is not int or version not in SNAPSHOT_VERSIONS:
        raise ValueError(f"unsupported schema version {version!r}; expected 1 or 2")
    if version == 1:
        run = {key: value for key, value in document.items() if key != "schema_version"}
        return Snapshot(version, run)

    if document.get("kind") != SNAPSHOT_KIND:
        raise ValueError(f"schema 2 snapshot kind must be {SNAPSHOT_KIND!r}")
    run = document.get("run")
    if not isinstance(run, dict) or "schema_version" in run:
        raise ValueError("schema 2 snapshot requires a run object without a schema_version field")
    label = document.get("label")
    if "label" in document:
        validate_run_label(label)
    return Snapshot(version, run, label)


def encode_snapshot(run, version, *, label=None):
    if version == 1:
        if label is not None:
            raise ValueError("run labels require snapshot schema 2")
        return {"schema_version": 1, **run}
    if version == SNAPSHOT_VERSION:
        document = {"schema_version": version, "kind": SNAPSHOT_KIND, "run": run}
        if label is not None:
            validate_run_label(label)
            document["label"] = label
        return document
    raise ValueError(f"unsupported output snapshot schema version {version!r}")


def load_snapshot(path):
    try:
        with path.open(encoding="utf-8") as handle:
            document = json.load(handle, parse_constant=reject_json_constant)
        snapshot = decode_snapshot(document)
        validate_run(snapshot.run)
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"invalid snapshot {path}: {exc}") from exc
    return snapshot
