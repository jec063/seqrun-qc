import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from seqrun_qc.cli import main

from test_comparison import definition, snapshot


class GateTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.saved = root / "run.json"
        self.report = root / "gate.json"
        self.html = root / "gate.html"
        self.policy = root / "policy.json"
        self.steps = [definition("align"), definition("qc")]
        self.args = ["gate", str(self.saved), "--require-complete", "align"]
        self.policy_args = ["gate", str(self.saved), "--policy", str(self.policy)]

    def save(self, samples, invalid=()):
        self.saved.write_text(json.dumps(snapshot(self.steps, samples, invalid)), encoding="utf-8")

    def test_only_selected_steps_are_required_for_every_sample(self):
        self.save({"one": ("complete", "pending"), "two": ("complete", "failed")})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 0)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertTrue(report["passed"])
        self.assertEqual(report["required_steps"], ["align"])
        self.assertEqual(report["valid_samples"], 2)
        self.assertEqual(report["unmet_steps"], [])

        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--require-complete", "qc",
                                   "--json-report", str(self.report)]), 1)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertFalse(report["passed"])
        self.assertEqual(report["required_steps"], ["align", "qc"])
        self.assertEqual(
            [(item["sample_id"], item["step"], item["status"]) for item in report["unmet_steps"]],
            [("one", "qc", "pending"), ("two", "qc", "failed")],
        )
        self.assertEqual(report["unmet_steps"][1]["evidence"]["present"], ["failed.txt"])

    def test_invalid_rows_and_empty_runs_fail_the_gate(self):
        self.save({"one": ("complete", "pending")}, [("bad", ["missing read2 path"])])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 1)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(report["invalid_rows"], [
            {"row": 3, "sample_id": "bad", "issues": ["missing read2 path"]},
        ])
        self.save({})
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(self.args), 1)
        self.assertIn("At least one valid sample is required.", terminal.getvalue())

    def test_sample_filter_ignores_unselected_blockers_and_marks_reports(self):
        self.save({"ready": ("complete", "pending"), "blocked": ("failed", "pending")},
                  [("bad", ["missing read2 path"])])
        args = [*self.args, "--json-report", str(self.report), "--html-report", str(self.html)]
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main([*args, "--sample-id", "ready"]), 0)
        self.assertIn("Sample filter: 'ready'", terminal.getvalue())
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(report["sample_filter"], ["ready"])
        self.assertEqual(report["valid_samples"], 1)
        self.assertEqual(report["invalid_rows"], [])
        self.assertEqual(report["unmet_steps"], [])
        self.assertIn("Sample filter <code>ready</code>", self.html.read_text(encoding="utf-8"))

        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*args, "--sample-id", "ready", "--sample-id", "bad"]), 1)
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(report["invalid_rows"][0]["sample_id"], "bad")

    def test_policy_sample_filter_controls_minimum_and_rejects_overrides(self):
        self.save({"one": ("complete", "pending"), "two": ("complete", "pending")})
        policy = {"schema_version": 1, "required_steps": ["align"], "minimum_valid_samples": 2,
                  "sample_ids": ["one"]}
        self.policy.write_text(json.dumps(policy), encoding="utf-8")
        args = [*self.policy_args, "--json-report", str(self.report)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 1)
        original = self.report.read_text(encoding="utf-8")
        result = json.loads(original)
        self.assertEqual(result["sample_filter"], ["one"])
        self.assertEqual(result["valid_samples"], 1)
        for options, message in (
            ([*args, "--sample-id", "two"], "cannot be combined with policy sample_ids"),
            ([*self.args, "--sample-id", "unknown", "--json-report", str(self.report)], "sample IDs not found"),
        ):
            with self.subTest(options=options), redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(options), 2)
                self.assertIn(message, error.getvalue())
                self.assertEqual(self.report.read_text(encoding="utf-8"), original)

        policy.pop("sample_ids")
        self.policy.write_text(json.dumps(policy), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*args, "--sample-id", "one", "--sample-id", "two"]), 0)

    def test_html_explains_failures_and_escapes_saved_values(self):
        sample = "<sample&>"
        issue = 'missing "read<2>"'
        self.save({sample: ("incomplete", "pending")}, [("bad <row>", [issue])])
        args = [*self.args, "--html-report", str(self.html)]
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(args), 1)
        report = self.html.read_text(encoding="utf-8")
        self.assertIn(f"HTML report: {self.html}", terminal.getvalue())
        self.assertIn('class="status failed">Failed', report)
        self.assertIn("Invalid sample-sheet rows", report)
        self.assertIn("&lt;sample&amp;&gt;", report)
        self.assertIn("bad &lt;row&gt;", report)
        self.assertIn("missing &quot;read&lt;2&gt;&quot;", report)
        self.assertIn("absent [failed.txt, out.bam]", report)
        self.assertNotIn(sample, report)
        self.assertNotIn(issue, report)

        self.save({"ready": ("complete", "pending")})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        report = self.html.read_text(encoding="utf-8")
        self.assertIn('class="status complete">Passed', report)
        self.assertNotIn("<h2>Unmet required steps</h2>", report)

    def test_bad_step_invalid_snapshot_and_report_alias_are_errors(self):
        self.save({"one": ("complete", "pending")})
        original = self.saved.read_bytes()
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.args, "--require-complete", "unknown"]), 2)
            self.assertEqual(main([*self.args, "--json-report", str(self.saved)]), 2)
        self.assertIn("unknown required steps", error.getvalue())
        self.assertIn("must differ", error.getvalue())
        self.assertEqual(self.saved.read_bytes(), original)
        self.saved.write_text('{"schema_version": 99}', encoding="utf-8")
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 2)
        self.assertIn("unsupported schema version", error.getvalue())
        self.assertFalse(self.report.exists())

    def test_policy_requires_minimum_even_when_required_steps_are_complete(self):
        self.save({"one": ("complete", "pending")})
        policy = {"schema_version": 1, "required_steps": ["align"], "minimum_valid_samples": 2}
        self.policy.write_text(json.dumps(policy), encoding="utf-8")
        args = [*self.policy_args, "--json-report", str(self.report), "--html-report", str(self.html)]
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(args), 1)
        self.assertIn("At least 2 valid samples are required.", terminal.getvalue())
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertFalse(result["passed"])
        self.assertEqual(result["minimum_valid_samples"], 2)
        self.assertEqual(result["unmet_steps"], [])
        self.assertIn("The run needs at least 2 valid samples", self.html.read_text(encoding="utf-8"))

        self.save({"one": ("complete", "pending"), "two": ("complete", "failed")})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        self.assertTrue(json.loads(self.report.read_text(encoding="utf-8"))["passed"])

    def test_policy_defaults_to_one_sample_and_keeps_row_validation(self):
        self.policy.write_text('{"schema_version": 1, "required_steps": ["align"]}', encoding="utf-8")
        self.save({"one": ("complete", "pending")})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.policy_args), 0)
        self.save({"one": ("complete", "pending")}, [("bad", ["missing read2 path"])])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.policy_args), 1)

    def test_invalid_policies_leave_existing_report_untouched(self):
        self.save({"one": ("complete", "pending")})
        self.report.write_text("original", encoding="utf-8")
        for content, message in (
            ('{', "invalid gate policy"),
            ('{"schema_version": 2}', "unsupported policy schema version"),
            ('{"schema_version": 1, "required_steps": []}', "nonempty list"),
            ('{"schema_version": 1, "required_steps": ["align", "align"]}', "duplicates"),
            ('{"schema_version": 1, "required_steps": ["unknown"]}', "unknown required steps"),
            ('{"schema_version": 1, "required_steps": ["align"], "minimum_valid_samples": true}',
             "positive integer"),
            ('{"schema_version": 1, "required_steps": ["align"], "minimum_samples": 3}',
             "unknown policy fields"),
            ('{"schema_version": 1, "required_steps": ["align"], "sample_ids": []}', "sample_ids must"),
            ('{"schema_version": 1, "required_steps": ["align"], "sample_ids": ["one", "one"]}',
             "sample_ids must not contain duplicates"),
            ('{"schema_version": 1, "required_steps": ["align"], "required_steps": ["qc"]}',
             "duplicate field"),
        ):
            with self.subTest(content=content), redirect_stderr(io.StringIO()) as error:
                self.policy.write_text(content, encoding="utf-8")
                self.assertEqual(main([*self.policy_args, "--json-report", str(self.report)]), 2)
                self.assertIn(message, error.getvalue())
                self.assertEqual(self.report.read_text(encoding="utf-8"), "original")

    def test_policy_cannot_be_overwritten_or_combined_with_step_flags(self):
        original = '{"schema_version": 1, "required_steps": ["align"]}'
        self.policy.write_text(original, encoding="utf-8")
        self.save({"one": ("complete", "pending")})
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.policy_args, "--json-report", str(self.policy)]), 2)
            self.assertEqual(main([*self.policy_args, "--json-report", str(self.report),
                                   "--html-report", str(self.policy)]), 2)
            self.assertEqual(main([*self.policy_args, "--json-report", str(self.report),
                                   "--html-report", str(self.report)]), 2)
        self.assertIn("must differ", error.getvalue())
        self.assertEqual(self.policy.read_text(encoding="utf-8"), original)
        self.assertFalse(self.report.exists())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main([*self.policy_args, "--require-complete", "align"])
        self.assertEqual(error.exception.code, 2)
