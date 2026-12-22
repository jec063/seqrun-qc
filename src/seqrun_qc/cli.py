"""Check paired-end input paths and inspect local pipeline artifacts."""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path

from .comparison import compare
from .gate import gate
from .history import history
from .inspection import inspect_snapshot
from .pipeline import expand_template, step_status, validate_placeholders
from .reports import format_evidence, validate_destinations, write_json
from .schema import snapshot_schema
from .snapshots import SNAPSHOT_VERSION, SNAPSHOT_VERSIONS, STATUSES, encode_snapshot, reject_json_constant
from .validation import migrate_snapshot, validate_snapshots

DONE_MARKER = "done.marker"
FAILURE_RECORD = "failed.txt"
REQUIRED_COLUMNS = ("sample_id", "read1", "read2")


@dataclass(frozen=True)
class Step:
    outputs: tuple[str, ...]
    directory: str | None = None
    done_marker: str = DONE_MARKER
    failed_marker: str = FAILURE_RECORD


DEFAULT_STEPS = {
    "trim": Step(("read1.trimmed.fastq", "read2.trimmed.fastq")),
    "qc": Step(("metrics.tsv",)),
}


# Check the device stem explicitly on every host, including POSIX.
_WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]")


def validate_component(value, field):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value.endswith((".", " "))
        or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]', value)
        or _WINDOWS_DEVICE.fullmatch(value.partition(".")[0].rstrip(" ").upper())
    ):
        raise ValueError(f"{field} must be a nonempty, safe single path component")


def validate_directory(value, field):
    if value.startswith("/") or ".." in value.split("/"):
        raise ValueError(f"{field} must be relative to OUTPUT_DIR without parent traversal")
    for component in value.split("/"):
        if component != ".":
            validate_component(component, field)


def validate_template(value, field, validate=validate_component):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    validate_placeholders(value, field)
    validate(value, field)
    return value


def validate_filenames(done, failed, outputs, label):
    markers = {done.casefold(), failed.casefold()}
    if len(markers) != 2:
        raise ValueError(f"{label} has colliding done and failed marker filenames")
    seen = set()
    for index, output in enumerate(outputs, start=1):
        key = output.casefold()
        if key in markers:
            raise ValueError(f"{label} output {index} collides with a reserved marker: {output!r}")
        if key in seen:
            raise ValueError(f"{label} has duplicate output filename {output!r}")
        seen.add(key)


def load_steps(config):
    try:
        with config.open(encoding="utf-8") as handle:
            document = json.load(handle, parse_constant=reject_json_constant)
        if not isinstance(document, dict):
            raise ValueError("expected a JSON object with a steps list")
        entries = document.get("steps")
        if not isinstance(entries, list) or not entries:
            raise ValueError("steps must be a nonempty list")

        steps = {}
        names = set()
        for index, entry in enumerate(entries, start=1):
            label = f"step {index}"
            if not isinstance(entry, dict):
                raise ValueError(f"{label} must be an object")
            name = entry.get("name")
            validate_component(name, f"{label} name")
            if name.casefold() in names:
                raise ValueError(f"{label} has duplicate step name {name!r}")
            names.add(name.casefold())

            outputs = entry.get("outputs")
            if not isinstance(outputs, list) or not outputs:
                raise ValueError(f"{label} outputs must be a nonempty list")
            directory = None
            if "directory" in entry:
                directory = validate_template(
                    entry["directory"], f"{label} directory", validate_directory
                )
            done = validate_template(entry.get("done_marker", DONE_MARKER), f"{label} done_marker")
            failed = validate_template(
                entry.get("failed_marker", FAILURE_RECORD), f"{label} failed_marker"
            )
            filenames = tuple(
                validate_template(filename, f"{label} output {index}")
                for index, filename in enumerate(outputs, start=1)
            )
            validate_filenames(done, failed, filenames, label)
            steps[name] = Step(filenames, directory, done, failed)
        return steps
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"invalid config {config}: {exc}") from exc


def read_samples(sheet):
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = next(reader, [])
        if len(header) != len(set(header)) or not set(REQUIRED_COLUMNS) <= set(header):
            raise ValueError("CSV header must contain unique sample_id, read1 and read2 columns")
        samples = []
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            sample = {
                key: value.strip()
                for key, value in zip(header, values)
                if key in REQUIRED_COLUMNS
            }
            sample["row"] = line
            sample["issues"] = []
            if len(values) != len(header):
                sample["issues"].append("column count differs from header")
            samples.append(sample)

    counts = Counter(sample.get("sample_id", "") for sample in samples)
    for sample in samples:
        sample_id = sample.get("sample_id", "")
        issues = sample["issues"]
        if not sample_id:
            issues.append("blank sample_id")
        elif not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", sample_id):
            issues.append("sample_id must be a safe directory name (letters, digits, _, -, .)")
        if sample_id and counts[sample_id] > 1:
            issues.append("duplicate sample_id")
        for mate in ("read1", "read2"):
            value = sample.get(mate, "")
            if not value:
                issues.append(f"missing {mate} path")
            elif not (sheet.parent / value).is_file():
                issues.append(f"missing {mate} file: {value}")
    return samples


def locate_step(output_dir, root, sample_id, name, step):
    label = f"sample {sample_id!r}, step {name!r}"

    if step.directory is None:
        directory = output_dir / sample_id / name
    else:
        relative = expand_template(step.directory, sample_id, name)
        validate_directory(relative, f"{label} directory")
        directory = output_dir / relative

    done, failed, *outputs = (
        expand_template(template, sample_id, name)
        for template in (step.done_marker, step.failed_marker, *step.outputs)
    )
    for filename in (done, failed, *outputs):
        validate_component(filename, f"{label} filename {filename!r}")
    validate_filenames(done, failed, outputs, label)

    for path in (directory, *(directory / filename for filename in (done, failed, *outputs))):
        try:
            resolved = path.resolve()
        except RuntimeError as exc:
            raise ValueError(f"{label}: cannot resolve path {path}") from exc
        if not resolved.is_relative_to(root):
            raise ValueError(f"{label}: path escapes OUTPUT_DIR: {path}")
    return directory, outputs, done, failed


def inspect_step(directory, outputs, done_marker=DONE_MARKER, failed_marker=FAILURE_RECORD):
    names = (done_marker, failed_marker, *outputs)
    present = [name for name in names if (directory / name).is_file()]
    missing = [name for name in names if name not in present]
    return {
        "status": step_status(present, outputs, done_marker, failed_marker),
        "evidence": {"directory": str(directory), "present": present, "absent": missing},
    }


def collect_snapshot(sheet, output_dir, steps):
    if not output_dir.is_dir():
        raise ValueError(f"pipeline output directory does not exist: {output_dir}")
    root = output_dir.resolve()
    rows = read_samples(sheet)
    totals = dict.fromkeys(STATUSES, 0)
    inputs = {sheet, output_dir}
    for row in rows:
        for key in REQUIRED_COLUMNS:
            row.setdefault(key, "")
        for key in ("read1", "read2"):
            if row[key] and "\x00" not in row[key]:
                inputs.add(sheet.parent / row[key])
        row["steps"] = {}
        if row["issues"]:
            continue
        for name, step in steps.items():
            directory, outputs, done, failed = locate_step(
                output_dir, root, row["sample_id"], name, step
            )
            result = inspect_step(directory, outputs, done, failed)
            row["steps"][name] = result
            totals[result["status"]] += 1
            inputs.update(directory / filename for filename in (done, failed, *outputs))

    definitions = []
    for name, step in steps.items():
        definition = asdict(step)
        if definition["directory"] is None:
            definition["directory"] = "{sample_id}/{step}"
        definitions.append({"name": name, **definition})
    return {
        "steps": definitions,
        "status_totals": totals,
        "rows": rows,
    }, inputs


def write_csv(report, snapshot):
    fields = ["row", *REQUIRED_COLUMNS, "issues"]
    for step in snapshot["steps"]:
        name = step["name"]
        fields.extend((f"{name}_status", f"{name}_evidence"))
    with report.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in snapshot["rows"]:
            record = {key: row[key] for key in ("row", *REQUIRED_COLUMNS)}
            record["issues"] = "; ".join(row["issues"])
            for name, result in row["steps"].items():
                record[f"{name}_status"] = result["status"]
                record[f"{name}_evidence"] = format_evidence(result["evidence"])
            writer.writerow(record)


def check(sheet, output_dir, report, steps=DEFAULT_STEPS, *, json_report=None, config=None,
          snapshot_version=SNAPSHOT_VERSION, run_label=None):
    if run_label is not None and json_report is None:
        raise ValueError("--run-label requires --json-report")
    snapshot, inputs = collect_snapshot(sheet, output_dir, steps)
    if config is not None:
        inputs.add(config)
    destinations = [report] if json_report is None else [report, json_report]
    if json_report is not None:
        document = encode_snapshot(snapshot, snapshot_version, label=run_label)
    validate_destinations(destinations, inputs)
    write_csv(report, snapshot)
    if json_report is not None:
        write_json(json_report, document)

    rows = snapshot["rows"]
    invalid = [row for row in rows if row["issues"]]
    totals = snapshot["status_totals"]
    print(f"{len(rows)} rows checked, {len(invalid)} need correction.")
    for row in invalid:
        print(f"  Row {row['row']} ({row['sample_id'] or 'blank ID'}): {'; '.join(row['issues'])}")
    print("Steps: " + ", ".join(f"{totals[status]} {status}" for status in STATUSES) + ".")
    print(f"CSV report: {report}")
    if json_report is not None:
        print(f"JSON report: {json_report}")
    return int(bool(invalid) or any(totals[status] for status in STATUSES[1:]))


def _project_version():
    # A src checkout may shadow an unrelated installation on sys.path.
    source = Path(__file__).resolve().parents[1]
    project = source.parent / "pyproject.toml"
    if source.name == "src" and project.is_file():
        if sys.version_info >= (3, 11):
            import tomllib

            with project.open("rb") as stream:
                return tomllib.load(stream)["project"]["version"]
        # Python 3.10 has no tomllib. Read this project's static version line.
        text = project.read_text(encoding="utf-8").split("[project]", 1)[1].split("\n[", 1)[0]
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        if not match:
            raise ValueError("Missing static project version in pyproject.toml")
        return match[1]
    return version("seqrun-qc")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="seqrun-qc")
    parser.add_argument("--version", action="version", version=f"%(prog)s {_project_version()}")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("check", help="check sample inputs and pipeline artifacts")
    command.add_argument("sample_sheet", type=Path)
    command.add_argument("output_dir", type=Path, help="existing pipeline output directory")
    command.add_argument("--report", type=Path, default=Path("seqrun-qc-status.csv"))
    command.add_argument("--json-report", type=Path, help="write a JSON run snapshot")
    command.add_argument("--run-label", metavar="LABEL", help="label the schema 2 JSON snapshot")
    command.add_argument(
        "--snapshot-version", type=int, choices=SNAPSHOT_VERSIONS, default=SNAPSHOT_VERSION,
        help="schema version for the JSON snapshot (default: 2)",
    )
    command.add_argument("--config", type=Path, help="JSON file defining pipeline steps")
    compare_command = commands.add_parser("compare", help="compare two saved run snapshots")
    compare_command.add_argument("before", type=Path)
    compare_command.add_argument("after", type=Path)
    compare_command.add_argument("--json-report", type=Path, help="write comparison results as JSON")
    compare_command.add_argument("--html-report", type=Path, help="write a standalone HTML report")
    compare_command.add_argument("--csv-report", type=Path, help="write status transitions as CSV")
    compare_command.add_argument("--sample-id", metavar="ID", action="append", default=[],
                                 help="compare an exact sample ID (repeat for multiple samples)")
    compare_command.add_argument(
        "--fail-on-regression", action="store_true", help="exit 1 if a complete step regressed"
    )
    history_command = commands.add_parser("history", help="compare consecutive saved snapshots")
    history_command.add_argument("snapshots", metavar="SNAPSHOT", type=Path, nargs="+")
    history_command.add_argument("--json-report", type=Path, help="write run history as JSON")
    history_command.add_argument("--html-report", type=Path, help="write a standalone HTML history report")
    history_command.add_argument("--csv-report", type=Path, help="write status transitions as CSV")
    history_command.add_argument("--sample-id", metavar="ID", action="append", default=[],
                                 help="track an exact sample ID (repeat for multiple samples)")
    history_command.add_argument(
        "--fail-on-regression", action="store_true", help="exit 1 if any interval has a regression"
    )
    gate_command = commands.add_parser("gate", help="require selected steps to be complete")
    gate_command.add_argument("snapshot", type=Path)
    gate_rules = gate_command.add_mutually_exclusive_group(required=True)
    gate_rules.add_argument(
        "--require-complete", metavar="STEP", action="append",
        help="require this step for every valid sample (repeat for multiple steps)",
    )
    gate_rules.add_argument("--policy", type=Path, help="read required steps and sample minimum from JSON")
    gate_command.add_argument("--sample-id", metavar="ID", action="append", default=[],
                              help="gate an exact sample ID (repeat for multiple samples)")
    gate_command.add_argument("--json-report", type=Path, help="write the gate result as JSON")
    gate_command.add_argument("--html-report", type=Path, help="write a standalone HTML gate report")
    validate_command = commands.add_parser("validate", help="validate saved snapshots offline")
    validate_command.add_argument("snapshots", metavar="SNAPSHOT", type=Path, nargs="+")
    validate_command.add_argument("--json-report", type=Path, help="write per-file validation results as JSON")
    migrate_command = commands.add_parser("migrate", help="convert a saved snapshot without modifying it")
    migrate_command.add_argument("snapshot", type=Path)
    migrate_command.add_argument("--json-report", type=Path, required=True, help="write the converted snapshot")
    migrate_command.add_argument(
        "--snapshot-version", type=int, choices=SNAPSHOT_VERSIONS, default=SNAPSHOT_VERSION,
        help="schema version for the converted snapshot (default: 2)",
    )
    schema_command = commands.add_parser("schema", help="print the JSON Schema for run snapshots")
    schema_command.add_argument(
        "--snapshot-version", type=int, choices=SNAPSHOT_VERSIONS, default=SNAPSHOT_VERSION,
        help="snapshot schema version to describe (default: 2)",
    )
    inspect_command = commands.add_parser("inspect", help="show saved sample rows and file evidence")
    inspect_command.add_argument("snapshot", type=Path)
    inspect_command.add_argument(
        "--sample-id", metavar="ID", action="append", default=[],
        help="select an exact sample ID (repeat for multiple samples)",
    )
    inspect_command.add_argument(
        "--json-report", type=Path, help="write the selected snapshot rows as JSON",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            return inspect_snapshot(args.snapshot, args.sample_id, json_report=args.json_report)
        if args.command == "schema":
            print(json.dumps(snapshot_schema(args.snapshot_version), indent=2))
            return 0
        if args.command == "migrate":
            return migrate_snapshot(args.snapshot, args.json_report, args.snapshot_version)
        if args.command == "validate":
            return validate_snapshots(args.snapshots, json_report=args.json_report)
        if args.command == "gate":
            return gate(
                args.snapshot, args.require_complete, policy_path=args.policy,
                json_report=args.json_report, html_report=args.html_report,
                sample_ids=args.sample_id,
            )
        if args.command == "history":
            return history(
                args.snapshots, json_report=args.json_report, html_report=args.html_report,
                csv_report=args.csv_report, fail_on_regression=args.fail_on_regression,
                sample_ids=args.sample_id,
            )
        if args.command == "compare":
            return compare(
                args.before, args.after, json_report=args.json_report,
                html_report=args.html_report, csv_report=args.csv_report,
                fail_on_regression=args.fail_on_regression,
                sample_ids=args.sample_id,
            )
        steps = DEFAULT_STEPS
        if args.config is not None:
            steps = load_steps(args.config)
        return check(
            args.sample_sheet, args.output_dir, args.report, steps,
            json_report=args.json_report, config=args.config, snapshot_version=args.snapshot_version,
            run_label=args.run_label,
        )
    except (OSError, ValueError, RuntimeError, csv.Error) as exc:
        print(f"seqrun-qc: {exc}", file=sys.stderr)
        return 2
