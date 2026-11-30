"""Summarize changes between consecutive saved run snapshots."""

from .comparison import compare_snapshots
from .reports import validate_destinations, write_json
from .snapshots import SCHEMA_VERSION, load_snapshot


def history(paths, *, json_report=None, fail_on_regression=False):
    if len(paths) < 3:
        raise ValueError("history requires at least three snapshots in run order")
    if json_report is not None:
        validate_destinations([json_report], paths)

    counts = dict(transitions=0, regressions=0, recoveries=0)
    intervals = []
    before = load_snapshot(paths[0])
    for path in paths[1:]:
        after = load_snapshot(path)
        interval = compare_snapshots(before, after)
        interval.pop("samples")
        interval.pop("schema_version")
        for key in counts:
            counts[key] += interval["counts"][key]
        intervals.append(interval)
        before = after

    result = {
        "schema_version": SCHEMA_VERSION,
        "snapshots": [str(path) for path in paths],
        "counts": counts,
        "intervals": intervals,
    }
    if json_report is not None:
        write_json(json_report, result)
    print(f"{len(paths)} snapshots, {counts['transitions']} status transitions, "
          f"{counts['regressions']} regressions, {counts['recoveries']} recoveries.")
    for before_path, after_path, interval in zip(paths, paths[1:], intervals):
        totals = interval["counts"]
        print(f"  {str(before_path)!r} -> {str(after_path)!r}: "
              f"{totals['regressions']} regressions, {totals['recoveries']} recoveries.")
        for transition in interval["transitions"]:
            print(f"    {transition['sample_id']!r} / {transition['step']!r}: "
                  f"{transition['before']} -> {transition['after']} ({transition['change']})")
    if json_report is not None:
        print(f"JSON report: {json_report}")
    return int(fail_on_regression and counts["regressions"] > 0)
