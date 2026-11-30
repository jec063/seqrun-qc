import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from seqrun_qc.cli import main


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "compatibility"


def csv_records(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        records = list(reader)
    for row in records:
        for key in ("align_evidence", "qc_evidence"):
            directory, separator, evidence = row[key].partition(": present")
            row[key] = directory.replace("\\", "/") + separator + evidence
    return reader.fieldnames, records


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def test_v010_config_preserves_column_order_and_csv_evidence(self):
        report = self.work / "current.csv"
        result = subprocess.run(
            [
                sys.executable, "-c", "from seqrun_qc.cli import main; raise SystemExit(main())",
                "check", "demo/custom/samples.csv", "demo/custom/output",
                "--config", "demo/custom/steps.json", "--report", str(report),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(csv_records(report), csv_records(FIXTURES / "v0.1.0-custom.csv"))

    def test_v020_snapshot_can_be_compared_with_a_new_snapshot(self):
        current = self.work / "current.json"
        comparison = self.work / "comparison.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([
                "check", str(ROOT / "demo/rerun/samples.csv"), str(ROOT / "demo/rerun/after"),
                "--config", str(ROOT / "demo/flat/steps.json"),
                "--report", str(self.work / "current.csv"), "--json-report", str(current),
            ]), 1)
            self.assertEqual(main([
                "compare", str(FIXTURES / "v0.2.0-before.json"), str(current),
                "--json-report", str(comparison), "--fail-on-regression",
            ]), 1)
        result = json.loads(comparison.read_text(encoding="utf-8"))
        self.assertEqual(result["changed_definitions"], [])
        self.assertEqual(
            [(change["sample_id"], change["change"]) for change in result["transitions"]],
            [("recovers", "recovery"), ("regresses", "regression")],
        )

    def test_v020_snapshots_support_history_with_written_regression_report(self):
        before = str(FIXTURES / "v0.2.0-before.json")
        after = str(FIXTURES / "v0.2.0-after.json")
        history = self.work / "history.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([
                "history", before, after, before, "--json-report", str(history),
                "--fail-on-regression",
            ]), 1)
        report = json.loads(history.read_text(encoding="utf-8"))
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["snapshots"], [before, after, before])
        self.assertEqual(report["counts"], {"transitions": 4, "regressions": 2, "recoveries": 2})
        self.assertEqual(len(report["intervals"]), 2)

    def test_v060_policy_can_gate_a_v020_snapshot(self):
        gate = self.work / "gate.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([
                "gate", str(FIXTURES / "v0.2.0-after.json"),
                "--policy", str(ROOT / "demo/rerun/gate-policy.json"),
                "--json-report", str(gate),
            ]), 1)
        report = json.loads(gate.read_text(encoding="utf-8"))
        self.assertEqual(report["schema_version"], 1)
        self.assertFalse(report["passed"])
        self.assertEqual(report["valid_samples"], report["minimum_valid_samples"])
        self.assertEqual(report["invalid_rows"], [])
        unmet, = report["unmet_steps"]
        self.assertEqual((unmet["sample_id"], unmet["step"], unmet["status"]),
                         ("regresses", "align", "incomplete"))
        self.assertIn("regresses.filtered.bam", unmet["evidence"]["absent"])
