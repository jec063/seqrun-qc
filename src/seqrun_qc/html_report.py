"""Render offline reports with escaped snapshot values."""

from html import escape

from .reports import format_evidence
from .snapshots import STATUSES

STYLE = """
* { box-sizing: border-box; }
body { margin: 0; background: #f4f6fa; color: #19243a; font: 1rem/1.45 system-ui, sans-serif; }
main { max-width: 88rem; margin: auto; padding: 1.5rem; }
h1, h2 { line-height: 1.15; }
.summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr)); gap: .75rem; }
.summary p { margin: 0; border-radius: .5rem; background: white; padding: .8rem 1rem; }
.summary strong { display: block; font-size: 1.6rem; }
.table-wrap { overflow: auto; border: 1px solid #d6deea; border-radius: .5rem; }
table { border-collapse: collapse; background: white; width: 100%; }
th, td { padding: .65rem .75rem; text-align: left; vertical-align: top; border-bottom: 1px solid #d6deea;
         overflow-wrap: anywhere; }
thead th { background: #e8edf5; }
tbody tr:last-child > * { border-bottom: 0; }
.samples { min-width: 45rem; }
.samples td:nth-child(3), .samples td:nth-child(4) { width: 32%; }
.status { display: inline-block; background: #e8edf5; border-radius: .4rem; padding: .1rem .4rem; }
.complete, .recovery { color: #125533; background: #e0f3e9; }
.failed, .regression { color: #871b25; background: #fbe5e7; }
.incomplete, .definition_changed { color: #744600; background: #fff1d1; }
.evidence { display: block; margin-top: .3rem; color: #3b4960; }
.changes { display: grid; grid-template-columns: minmax(9rem, max-content) 1fr; gap: .35rem 1rem; }
.changes dd { margin: 0; overflow-wrap: anywhere; }
.interval { margin-top: 1rem; padding: .8rem 1rem; background: white;
            border: 1px solid #d6deea; border-radius: .5rem; }
.interval summary { cursor: pointer; font-weight: 650; }
.interval table { min-width: 34rem; }
.runs th:first-child { min-width: 13rem; }
"""


def render_page(title, heading, contents):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{STYLE}</style>
</head>
<body><main>
<h1>{escape(heading)}</h1>
{contents}
</main></body>
</html>
"""


def render_counts(counts):
    return f"""<div class="summary">
<p><strong>{counts['transitions']}</strong>Status transitions</p>
<p><strong>{counts['regressions']}</strong>Regressions</p>
<p><strong>{counts['recoveries']}</strong>Recoveries</p>
</div>"""


def render_sample_filter(report):
    if "sample_filter" not in report:
        return ""
    names = ", ".join(f"<code>{escape(name)}</code>" for name in report["sample_filter"])
    return f"<p>Sample filter {names}</p>"


def badge(value):
    escaped = escape(value)
    label = escaped.replace("_", " ").capitalize()
    return f'<strong class="status {escaped}">{label}</strong>'


def cell_result(result):
    if result is None:
        return "—"
    status = escape(result["status"])
    evidence = escape(format_evidence(result["evidence"]))
    return f'<strong class="status {status}">{status}</strong><span class="evidence">{evidence}</span>'


def render_changes(comparison, *, omit_empty=False):
    changed = [item["step"] for item in comparison["changed_definitions"]]
    changes = []
    for label, names in (
        ("Added samples", comparison["added_samples"]),
        ("Removed samples", comparison["removed_samples"]),
        ("Added steps", comparison["added_steps"]),
        ("Removed steps", comparison["removed_steps"]),
        ("Changed step definitions", changed),
    ):
        if names or not omit_empty:
            changes.append(f"<dt>{label}</dt><dd>{', '.join(map(escape, names)) or 'None'}</dd>")
    return f'<dl class="changes">{"".join(changes)}</dl>' if changes else ""


def render_html(comparison):
    validation = comparison["validation"]
    totals = comparison["status_totals"]
    labels = comparison.get("run_labels", {})

    headers = ("Sample rows", "Rows with issues", "Validation issues", *STATUSES)
    count_rows = []
    for side in ("before", "after"):
        values = [validation[side][key] for key in ("rows", "rows_with_issues", "issues")]
        values.extend(totals[side][status] for status in STATUSES)
        cells = "".join(f"<td>{value}</td>" for value in values)
        heading = side.title()
        if labels.get(side) is not None:
            heading += f"<br>{escape(labels[side])}"
        count_rows.append(f'<tr><th scope="row">{heading}</th>{cells}</tr>')

    sample_rows = []
    for sample in comparison["samples"]:
        sample_id = escape(sample["sample_id"])
        for step in sample["steps"]:
            name = escape(step["step"])
            sample_rows.append(
                f'<tr><th scope="row">{sample_id}</th><td>{name}</td>'
                f'<td>{cell_result(step["before"])}</td><td>{cell_result(step["after"])}</td>'
                f'<td>{badge(step["change"])}</td></tr>'
            )

    sample_header = ("Sample", "Step", "Before", "After", "Change")
    sample_body = "".join(sample_rows) or '<tr><td colspan="5">No valid samples to compare.</td></tr>'
    contents = f"""{render_sample_filter(comparison)}{render_counts(comparison["counts"])}
<h2>Run counts</h2>
<div class="table-wrap"><table>
<thead><tr><th scope="col">Snapshot</th>{''.join(f'<th scope="col">{label.title()}</th>' for label in headers)}</tr></thead>
<tbody>{''.join(count_rows)}</tbody>
</table></div>
<h2>Sample and configuration changes</h2>
{render_changes(comparison)}
<h2>Sample results</h2>
<div class="table-wrap"><table class="samples">
<thead><tr>{''.join(f'<th scope="col">{label}</th>' for label in sample_header)}</tr></thead>
<tbody>{sample_body}</tbody>
</table></div>
"""
    return render_page("seqrun-qc run comparison", "Run snapshot comparison", contents)


def render_history_interval(index, interval):
    rows = []
    for item in interval["transitions"]:
        rows.append(
            f'<tr><th scope="row">{escape(item["sample_id"])}</th><td>{escape(item["step"])}</td>'
            f'<td>{badge(item["before"])}</td><td>{badge(item["after"])}</td>'
            f'<td>{badge(item["change"])}</td></tr>'
        )
    body = "".join(rows) or '<tr><td colspan="5">No status transitions.</td></tr>'
    return f"""<details open class="interval">
<summary>Run {index} → Run {index + 1}</summary>
{render_changes(interval, omit_empty=True)}
<div class="table-wrap"><table>
<thead><tr><th scope="col">Sample</th><th scope="col">Step</th><th scope="col">Before</th>
<th scope="col">After</th><th scope="col">Change</th></tr></thead>
<tbody>{body}</tbody>
</table></div>
</details>"""


def render_history_html(history):
    intervals = history["intervals"]
    labels = history.get("run_labels")
    run_rows = []
    for index, path in enumerate(history["snapshots"]):
        interval, side = (intervals[index - 1], "after") if index else (intervals[0], "before")
        totals = interval["status_totals"][side]
        validation = interval["validation"][side]
        values = [validation["rows"], validation["rows_with_issues"], validation["issues"]]
        values.extend(totals[status] for status in STATUSES)
        cells = "".join(f"<td>{value}</td>" for value in values)
        heading = f"Run {index + 1}"
        if labels is not None and labels[index] is not None:
            heading += f"<br>{escape(labels[index])}"
        run_rows.append(f'<tr><th scope="row">{heading}<br>{escape(path)}</th>{cells}</tr>')

    contents = f"""{render_sample_filter(history)}{render_counts(history["counts"])}
<h2>Snapshots in run order</h2>
<div class="table-wrap"><table class="runs">
<thead><tr><th scope="col">Snapshot</th><th scope="col">Sample rows</th>
<th scope="col">Rows with issues</th><th scope="col">Validation issues</th>
{''.join(f'<th scope="col">{status.title()}</th>' for status in STATUSES)}</tr></thead>
<tbody>{''.join(run_rows)}</tbody>
</table></div>
<h2>Changes between runs</h2>
{"".join(render_history_interval(index, interval) for index, interval in enumerate(intervals, start=1))}
"""
    return render_page("seqrun-qc run history", "Run snapshot history", contents)


def render_gate_html(report):
    passed = report["passed"]
    status_class = "complete" if passed else "failed"
    status = "Passed" if passed else "Failed"
    valid_samples = report["valid_samples"]
    minimum = report.get("minimum_valid_samples", 1)
    required = ", ".join(f"<code>{escape(name)}</code>" for name in report["required_steps"])
    invalid_rows = report["invalid_rows"]
    unmet_steps = report["unmet_steps"]
    sections = [f"""<p><strong class="status {status_class}">{status}</strong></p>
{render_sample_filter(report)}
<div class="summary">
<p><strong>{valid_samples}</strong>Valid samples</p>
<p><strong>{minimum}</strong>Minimum valid samples</p>
<p><strong>{len(invalid_rows)}</strong>Invalid rows</p>
<p><strong>{len(unmet_steps)}</strong>Unmet required steps</p>
</div>
<p>Required steps {required}</p>"""]
    if "run_label" in report:
        sections.insert(0, f'<p>Run <strong>{escape(report["run_label"])}</strong></p>')
    if valid_samples < minimum:
        sections.append(f"<p>The run needs at least {minimum} valid samples to pass.</p>")
    if invalid_rows:
        rows = []
        for row in invalid_rows:
            sample = escape(row["sample_id"]) or "(blank)"
            issues = "<br>".join(map(escape, row["issues"]))
            rows.append(f'<tr><th scope="row">{row["row"]}</th><td>{sample}</td><td>{issues}</td></tr>')
        sections.append(f"""<h2>Invalid sample-sheet rows</h2>
<div class="table-wrap"><table>
<thead><tr><th scope="col">Row</th><th scope="col">Sample</th><th scope="col">Issues</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>""")
    if unmet_steps:
        rows = []
        for step in unmet_steps:
            sample = escape(step["sample_id"])
            name = escape(step["step"])
            evidence = escape(format_evidence(step["evidence"]))
            rows.append(f'<tr><th scope="row">{sample}</th><td>{name}</td>'
                        f'<td>{badge(step["status"])}</td><td>{evidence}</td></tr>')
        sections.append(f"""<h2>Unmet required steps</h2>
<div class="table-wrap"><table>
<thead><tr><th scope="col">Sample</th><th scope="col">Step</th>
<th scope="col">Status</th><th scope="col">Evidence</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>""")
    return render_page("seqrun-qc gate report", "QC gate", "\n".join(sections))
