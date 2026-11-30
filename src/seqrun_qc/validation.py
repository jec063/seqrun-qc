"""Validate saved snapshots in batch using the same reader as compare and gate."""

import sys

from .reports import validate_destinations, write_json
from .snapshots import SCHEMA_VERSION, encode_snapshot, load_snapshot


def migrate_snapshot(source, destination, version):
    snapshot = load_snapshot(source)
    validate_destinations([destination], [source])
    write_json(destination, encode_snapshot(snapshot, version))
    print(f"Snapshot schema {snapshot['schema_version']} -> {version}.")
    print(f"JSON report: {destination}")
    return 0


def validate_snapshots(paths, *, json_report=None):
    results = []
    failures = 0
    for path in paths:
        try:
            snapshot = load_snapshot(path)
        except ValueError as exc:
            failures += 1
            results.append({"path": str(path), "valid": False, "error": str(exc)})
        else:
            results.append({
                "path": str(path), "valid": True,
                "snapshot_schema_version": snapshot["schema_version"],
            })

    success = len(results) - failures
    for result in results:
        if not result["valid"]:
            print(f"seqrun-qc: {result['error']!r}", file=sys.stderr)
    print(f"Snapshots checked: {len(results)}. Valid: {success}. Invalid: {failures}.")
    if json_report is not None:
        validate_destinations([json_report], paths)
        write_json(json_report, {
            "schema_version": SCHEMA_VERSION,
            "valid_count": success,
            "invalid_count": failures,
            "results": results,
        })
        print(f"JSON report: {json_report}")
    return 2 if failures else 0
