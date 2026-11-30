import copy
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from seqrun_qc.cli import main
from seqrun_qc.comparison import compare_snapshots
from seqrun_qc.snapshots import STATUSES


def definition(name, output="out.bam"):
    return {
        "name": name, "directory": "{sample_id}/{step}", "done_marker": "done.marker",
        "failed_marker": "failed.txt", "outputs": [output],
    }


def snapshot(steps, samples, invalid=()):
    rows = []
    totals = dict.fromkeys(STATUSES, 0)
    for sample_id, statuses in samples.items():
        results = {}
        for step, status in zip(steps, statuses):
            totals[status] += 1
            done, failed, *outputs = (
                template.format(sample_id=sample_id, step=step["name"])
                for template in (step["done_marker"], step["failed_marker"], *step["outputs"])
            )
            present = {
                "complete": [done, *outputs],
                "failed": [failed],
                "incomplete": [done],
                "pending": [],
            }[status]
            results[step["name"]] = {
                "status": status,
                "evidence": {
                    "directory": f"no-longer-on-disk/{sample_id}",
                    "present": present,
                    "absent": [name for name in (done, failed, *outputs) if name not in present],
                },
            }
        rows.append((sample_id, [], results))
    rows.extend((sample_id, issues, {}) for sample_id, issues in invalid)
    return {
        "schema_version": 1,
        "steps": steps,
        "status_totals": totals,
        "rows": [
            {"row": line, "sample_id": sample_id, "read1": "r1.fq", "read2": "r2.fq",
             "issues": issues, "steps": results}
            for line, (sample_id, issues, results) in enumerate(rows, start=2)
        ],
    }


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.before = self.root / "before.json"
        self.after = self.root / "after.json"
        self.report = self.root / "report.json"
        self.html = self.root / "report.html"
        self.csv = self.root / "report.csv"
        self.args = ["compare", str(self.before), str(self.after)]

    def write_snapshots(self, before, after):
        self.before.write_text(json.dumps(before), encoding="utf-8")
        self.after.write_text(json.dumps(after), encoding="utf-8")

    def test_reordered_rows_and_invalid_samples(self):
        old = snapshot(
            [definition("qc"), definition("removed")],
            {"z": ("complete", "complete"), "a": ("incomplete", "pending"),
             "gone": ("complete", "complete")},
            [("dup", ["duplicate sample_id"]), ("dup", ["duplicate sample_id", "missing read"])],
        )
        new = snapshot(
            [definition("added"), definition("qc")],
            {"new": ("pending", "pending"), "z": ("complete", "failed"),
             "a": ("complete", "complete")},
            [("gone", ["missing read"])],
        )
        result = compare_snapshots(old, new)
        self.assertEqual(result["added_samples"], ["new"])
        self.assertEqual(result["removed_samples"], ["gone"])
        self.assertEqual(result["added_steps"], ["added"])
        self.assertEqual(result["removed_steps"], ["removed"])
        self.assertEqual(result["validation"], {
            "before": {"rows": 5, "rows_with_issues": 2, "issues": 3},
            "after": {"rows": 4, "rows_with_issues": 1, "issues": 1},
        })
        self.assertEqual(
            [(item["sample_id"], item["change"]) for item in result["transitions"]],
            [("a", "recovery"), ("z", "regression")],
        )
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 0)
        original = self.report.read_bytes()
        for document in (old, new):
            document["rows"].reverse()
            for line, row in enumerate(document["rows"], start=2):
                row["row"] = line
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 0)
        self.assertEqual(self.report.read_bytes(), original)

    def test_definition_changes_are_separate_from_regressions(self):
        old = snapshot([definition("align")], {"sample": ("complete",)})
        new = snapshot([definition("align", "new.bam")], {"sample": ("failed",)})
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([*self.args, "--fail-on-regression",
                                   "--json-report", str(self.report)]), 0)
        self.assertIn("Changed step definitions: 'align'", output.getvalue())
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["transitions"], [])
        self.assertEqual(result["changed_definitions"][0]["before"]["outputs"], ["out.bam"])
        self.assertEqual(result["samples"][0]["steps"][0]["change"], "definition_changed")

    def test_fail_on_regression_writes_both_reports(self):
        old = snapshot([definition("align")], {"sample": ("complete",)})
        new = snapshot([definition("align")], {"sample": ("pending",)})
        self.write_snapshots(old, new)
        args = [*self.args, "--json-report", str(self.report), "--html-report", str(self.html)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.assertEqual(main([*args, "--fail-on-regression"]), 1)
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8"))["counts"]["regressions"], 1)
        self.assertIn("Regression", self.html.read_text(encoding="utf-8"))

    def test_compare_csv_writes_transitions_and_keeps_formula_like_ids_as_text(self):
        old = snapshot([definition("＠align")], {"=1+1": ("complete",)})
        new = snapshot([definition("＠align")], {"=1+1": ("incomplete",)})
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--csv-report", str(self.csv),
                                   "--fail-on-regression"]), 1)
        with self.csv.open(newline="", encoding="utf-8") as handle:
            self.assertEqual(list(csv.DictReader(handle)), [{
                "interval": "1", "before_snapshot": str(self.before), "after_snapshot": str(self.after),
                "sample_id": "'=1+1", "step": "'＠align", "before": "complete",
                "after": "incomplete", "change": "regression",
            }])

    def test_csv_is_header_only_for_definition_changes(self):
        old = snapshot([definition("align")], {"sample": ("complete",)})
        new = snapshot([definition("align", "changed.bam")], {"sample": ("incomplete",)})
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--csv-report", str(self.csv),
                                   "--fail-on-regression"]), 0)
        with self.csv.open(newline="", encoding="utf-8") as handle:
            self.assertEqual(list(csv.reader(handle)), [[
                "interval", "before_snapshot", "after_snapshot", "sample_id",
                "step", "before", "after", "change",
            ]])

    def test_sample_filter_scopes_counts_and_regression_exit(self):
        selected = "target<run>"
        old = snapshot(
            [definition("align")], {selected: ("incomplete",), "other-id": ("complete",)},
            [("duplicate", ["duplicate sample_id"]), ("duplicate", ["duplicate sample_id"])],
        )
        new = snapshot([definition("align")], {selected: ("complete",), "other-id": ("failed",)})
        self.write_snapshots(old, new)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([
                *self.args, "--sample-id", selected, "--sample-id", "duplicate",
                "--fail-on-regression", "--json-report", str(self.report),
                "--html-report", str(self.html), "--csv-report", str(self.csv),
            ]), 0)
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["sample_filter"], ["duplicate", selected])
        self.assertEqual(result["counts"], {"transitions": 1, "regressions": 0, "recoveries": 1})
        self.assertEqual(result["status_totals"]["before"]["complete"], 0)
        self.assertEqual(result["validation"]["before"],
                         {"rows": 3, "rows_with_issues": 2, "issues": 2})
        self.assertEqual(result["validation"]["after"]["rows"], 1)
        self.assertIn("Sample filter", output.getvalue())
        html = self.html.read_text(encoding="utf-8")
        self.assertIn("Sample filter <code>duplicate</code>, <code>target&lt;run&gt;</code>", html)
        self.assertNotIn("other-id", html)
        with self.csv.open(newline="", encoding="utf-8") as handle:
            self.assertEqual([row["sample_id"] for row in csv.DictReader(handle)], [selected])

    def test_history_filter_can_match_a_sample_that_appears_later(self):
        final = self.root / "final.json"
        original = snapshot([definition("align")], {"other": ("complete",)})
        middle = snapshot([definition("align")], {"keep": ("complete",), "other": ("failed",)})
        last = snapshot([definition("align")], {"keep": ("pending",), "other": ("complete",)})
        self.write_snapshots(original, middle)
        final.write_text(json.dumps(last), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([
                "history", str(self.before), str(self.after), str(final), "--sample-id", "keep",
                "--fail-on-regression", "--json-report", str(self.report), "--html-report", str(self.html),
            ]), 1)
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["sample_filter"], ["keep"])
        first, second = result["intervals"]
        self.assertEqual(first["added_samples"], ["keep"])
        self.assertEqual(first["status_totals"]["before"]["complete"], 0)
        self.assertEqual(second["transitions"][0]["sample_id"], "keep")
        self.assertEqual(result["counts"], {"transitions": 1, "regressions": 1, "recoveries": 0})
        self.assertIn("Sample filter <code>keep</code>", self.html.read_text(encoding="utf-8"))

    def test_filter_rejects_unknown_sample_ids_before_writing(self):
        data = snapshot([definition("align")], {"known": ("complete",)})
        self.write_snapshots(data, data)
        self.report.write_text("original", encoding="utf-8")
        for command in (self.args, ["history", str(self.before), str(self.after), str(self.before)]):
            with self.subTest(command=command[0]), redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(main([*command, "--sample-id", "known", "--sample-id", "missing",
                                       "--json-report", str(self.report)]), 2)
                self.assertIn("sample IDs not found in the supplied snapshots: 'missing'", errors.getvalue())
                self.assertEqual(self.report.read_text(encoding="utf-8"), "original")

    def test_history_keeps_regressions_that_recover_in_a_later_snapshot(self):
        final = self.root / "final & evidence.json"
        sample = '<img src=x onerror="alert(1)">'
        original = snapshot([definition("align")], {sample: ("complete",)})
        interrupted = snapshot([definition("align")], {sample: ("incomplete",)})
        self.write_snapshots(original, interrupted)
        final.write_text(json.dumps(original), encoding="utf-8")
        args = ["history", str(self.before), str(self.after), str(final),
                "--json-report", str(self.report), "--html-report", str(self.html),
                "--csv-report", str(self.csv)]
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args), 0)
            self.assertEqual(main([*args, "--fail-on-regression"]), 1)
        self.assertIn("complete -> incomplete (regression)", output.getvalue())
        self.assertIn("incomplete -> complete (recovery)", output.getvalue())
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["snapshots"], [str(self.before), str(self.after), str(final)])
        self.assertEqual(result["counts"], {"transitions": 2, "regressions": 1, "recoveries": 1})
        self.assertEqual(
            [interval["transitions"][0]["change"] for interval in result["intervals"]],
            ["regression", "recovery"],
        )
        html = self.html.read_text(encoding="utf-8")
        self.assertIn("Run snapshot history", html)
        self.assertIn("Run 1 → Run 2", html)
        self.assertIn("Run 2 → Run 3", html)
        self.assertIn('class="status regression">Regression', html)
        self.assertIn('class="status recovery">Recovery', html)
        self.assertIn("final &amp; evidence.json", html)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", html)
        self.assertNotIn(sample, html)
        with self.csv.open(newline="", encoding="utf-8") as handle:
            self.assertEqual(
                [(row["interval"], row["before_snapshot"], row["after_snapshot"], row["change"])
                 for row in csv.DictReader(handle)],
                [("1", str(self.before), str(self.after), "regression"),
                 ("2", str(self.after), str(final), "recovery")],
            )

    def test_history_errors_leave_report_untouched(self):
        original = snapshot([definition("align")], {"sample": ("complete",)})
        self.write_snapshots(original, original)
        self.report.write_text("original", encoding="utf-8")
        invalid = self.root / "invalid.json"
        invalid.write_text('{"schema_version": 99}', encoding="utf-8")
        base = ["history", str(self.before), str(self.after)]
        cases = (
            ([*base, "--json-report", str(self.report)], "at least three"),
            ([*base, str(invalid), "--json-report", str(self.report)], "unsupported schema version"),
            ([*base, str(self.before), "--json-report", str(self.after)], "must differ"),
            ([*base, str(self.before), "--json-report", str(self.report),
              "--html-report", str(self.report)], "must differ"),
            ([*base, str(self.before), "--html-report", str(self.after)], "must differ"),
        )
        before = self.after.read_bytes()
        for args, message in cases:
            with self.subTest(message=message), redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(args), 2)
                self.assertIn(message, error.getvalue())
                self.assertEqual(self.report.read_text(encoding="utf-8"), "original")
                self.assertEqual(self.after.read_bytes(), before)

    def test_rejects_invalid_snapshots_without_writing_a_report(self):
        valid = snapshot([definition("align")], {"sample": ("pending",)})
        unsupported = {**valid, "schema_version": 99}
        invalid_status = copy.deepcopy(valid)
        invalid_status["rows"][0]["steps"]["align"]["status"] = "unknown"
        duplicate = copy.deepcopy(valid)
        duplicate["rows"].append({**duplicate["rows"][0], "row": 3})
        bad_totals = {**valid, "status_totals": dict.fromkeys(STATUSES, 0)}
        self.after.write_text(json.dumps(valid), encoding="utf-8")
        self.report.write_text("original", encoding="utf-8")
        cases = (
            ("{", "invalid snapshot"),
            (json.dumps(unsupported), "unsupported schema version"),
            (json.dumps(invalid_status), "invalid status"),
            (json.dumps(duplicate), "duplicate valid sample ID"),
            (json.dumps(bad_totals), "status totals do not match"),
        )
        for contents, message in cases:
            with self.subTest(message=message), redirect_stderr(io.StringIO()) as error:
                self.before.write_text(contents, encoding="utf-8")
                self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 2)
                self.assertIn(message, error.getvalue())
                self.assertEqual(self.report.read_text(encoding="utf-8"), "original")

    def test_rejects_complete_status_when_required_bam_is_absent(self):
        align = {
            **definition("align", "{sample_id}.{step}.bam"),
            "done_marker": "{sample_id}.done",
            "failed_marker": "{step}.failed",
        }
        valid = snapshot([align], {"sample": ("complete",)})
        invalid = copy.deepcopy(valid)
        evidence = invalid["rows"][0]["steps"]["align"]["evidence"]
        evidence["present"].remove("sample.align.bam")
        evidence["absent"].append("sample.align.bam")
        self.write_snapshots(valid, invalid)
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 2)
        message = error.getvalue()
        self.assertIn(f"invalid snapshot {self.after}", message)
        self.assertIn("sample 'sample', step 'align'", message)
        self.assertIn("saved status 'complete' contradicts file evidence (expected 'incomplete')", message)
        self.assertFalse(self.report.exists())

    def test_rejects_omitted_duplicate_and_unexpected_evidence_filenames(self):
        valid = snapshot([definition("align")], {"sample": ("complete",)})
        for absent in ([], ["failed.txt", "out.bam"], ["unrelated.txt"]):
            with self.subTest(absent=absent), redirect_stderr(io.StringIO()) as error:
                invalid = copy.deepcopy(valid)
                invalid["rows"][0]["steps"]["align"]["evidence"]["absent"] = absent
                self.write_snapshots(invalid, valid)
                self.assertEqual(main(self.args), 2)
                self.assertIn("file evidence must list each expected filename exactly once", error.getvalue())

    def test_reports_cannot_overwrite_snapshots_or_each_other(self):
        data = snapshot([definition("align")], {"sample": ("complete",)})
        self.write_snapshots(data, data)
        original = self.before.read_bytes()
        alias = self.root / "alias.json"
        alias.symlink_to(self.before)
        for target in (self.report, alias):
            with self.subTest(target=target), redirect_stderr(io.StringIO()):
                self.assertEqual(main([*self.args, "--json-report", str(self.report),
                                       "--html-report", str(target)]), 2)
                self.assertFalse(self.report.exists())
                self.assertEqual(self.before.read_bytes(), original)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main([*self.args, "--json-report", str(self.report),
                                   "--csv-report", str(self.report)]), 2)
        self.assertFalse(self.report.exists())

    def test_html_escapes_untrusted_snapshot_values(self):
        sample = '<script>alert("sample")</script>'
        step = "<mark>step</mark>"
        raw_evidence = '<img src=x onerror="alert(1)"> & evidence'
        before = snapshot([definition(step)], {sample: ("complete",)})
        after = snapshot([definition(step)], {sample: ("failed",)})
        after["rows"][0]["steps"][step]["evidence"]["directory"] = raw_evidence
        self.write_snapshots(before, after)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--html-report", str(self.html)]), 0)
        html = self.html.read_text(encoding="utf-8")
        self.assertNotIn(sample, html)
        self.assertNotIn(step, html)
        self.assertNotIn(raw_evidence, html)
        self.assertIn("&lt;script&gt;alert(&quot;sample&quot;)&lt;/script&gt;", html)
        self.assertIn("&lt;mark&gt;step&lt;/mark&gt;", html)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt; &amp; evidence", html)
