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
        self.steps = [definition("align"), definition("qc")]
        self.args = ["gate", str(self.saved), "--require-complete", "align"]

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

    def test_bad_step_invalid_snapshot_and_report_alias_are_errors(self):
        self.save({"one": ("complete", "pending")})
        original = self.saved.read_bytes()
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.args, "--require-complete", "unknown"]), 2)
            self.assertEqual(main([*self.args, "--json-report", str(self.saved)]), 2)
        self.assertIn("unknown required steps", error.getvalue())
        self.assertIn("must differ", error.getvalue())
        self.assertEqual(self.saved.read_bytes(), original)
        self.saved.write_text('{"schema_version": 2}', encoding="utf-8")
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main([*self.args, "--json-report", str(self.report)]), 2)
        self.assertIn("unsupported schema version", error.getvalue())
        self.assertFalse(self.report.exists())
