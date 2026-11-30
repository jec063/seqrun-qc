"""Summarize changes between consecutive saved run snapshots."""

from .comparison import compare_snapshots
from .html_report import render_history_html
from .reports import validate_destinations, write_json, write_transition_csv
from .sample_selection import require_found_samples, select_run
from .snapshots import SCHEMA_VERSION, load_snapshot


def history(paths, *, json_report=None, html_report=None, csv_report=None, fail_on_regression=False,
            sample_ids=()):
    if len(paths) < 3:
        raise ValueError("history requires at least three snapshots in run order")
    destinations = [path for path in (json_report, html_report, csv_report) if path is not None]
    if destinations:
        validate_destinations(destinations, paths)

    counts = dict(transitions=0, regressions=0, recoveries=0)
    intervals = []
    selected = set(sample_ids)
    found = set()
    snapshot = load_snapshot(paths[0])
    labels = [snapshot.label]
    before_run = select_run(snapshot.run, selected)
    if selected:
        found.update(row["sample_id"] for row in before_run["rows"])
    for path in paths[1:]:
        snapshot = load_snapshot(path)
        labels.append(snapshot.label)
        after_run = select_run(snapshot.run, selected)
        if selected:
            found.update(row["sample_id"] for row in after_run["rows"])
        interval = compare_snapshots(before_run, after_run)
        interval.pop("samples")
        interval.pop("schema_version")
        for key in counts:
            counts[key] += interval["counts"][key]
        intervals.append(interval)
        before_run = after_run

    result = {
        "schema_version": SCHEMA_VERSION,
        "snapshots": [str(path) for path in paths],
        "counts": counts,
        "intervals": intervals,
    }
    if selected:
        require_found_samples(selected, found)
        result["sample_filter"] = sorted(selected)
    if any(label is not None for label in labels):
        result["run_labels"] = labels
    if json_report is not None:
        write_json(json_report, result)
    if html_report is not None:
        html_report.write_text(render_history_html(result), encoding="utf-8", errors="xmlcharrefreplace")
    if csv_report is not None:
        write_transition_csv(csv_report, (
            (before_path, after_path, interval["transitions"])
            for before_path, after_path, interval in zip(paths, paths[1:], intervals)
        ))
    if selected:
        print("Sample filter: " + ", ".join(map(repr, result["sample_filter"])))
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
    if html_report is not None:
        print(f"HTML report: {html_report}")
    if csv_report is not None:
        print(f"CSV report: {csv_report}")
    return int(fail_on_regression and counts["regressions"] > 0)
