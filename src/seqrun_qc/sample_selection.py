"""Exact sample selection and counters for a selected part of a run."""

from .snapshots import STATUSES


def matching_rows(rows, sample_ids):
    if sample_ids:
        return [row for row in rows if row["sample_id"] in sample_ids]
    return rows


def require_found_samples(requested, found):
    missing = requested.difference(found)
    if missing:
        names = ", ".join(map(repr, sorted(missing)))
        raise ValueError(f"sample IDs not found in the supplied snapshots: {names}")


def select_run(run, sample_ids):
    if not sample_ids:
        return run
    rows = matching_rows(run["rows"], sample_ids)
    totals = dict.fromkeys(STATUSES, 0)
    for row in rows:
        for result in row["steps"].values():
            totals[result["status"]] += 1
    return {**run, "rows": rows, "status_totals": totals}
