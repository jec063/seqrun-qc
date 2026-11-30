import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from seqrun_qc.cli import main


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "compatibility" / "v0.2.0-before.json"


class ValidationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.report = self.root / "report.json"
        self.valid = self.root / "old.json"
        self.valid.write_bytes(FIXTURE.read_bytes())

    def test_old_snapshot_validates_despite_an_incomplete_pipeline_step(self):
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(["validate", str(self.valid), "--json-report", str(self.report)]), 0)
        self.assertIn("Valid: 1. Invalid: 0.", terminal.getvalue())
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), {
            "schema_version": 1,
            "valid_count": 1,
            "invalid_count": 0,
            "results": [{"path": str(self.valid), "valid": True, "snapshot_schema_version": 1}],
        })

    def test_reports_mixed_errors_and_continues_in_argument_order(self):
        malformed = self.root / "malformed.json"
        unsupported = self.root / "unsupported.json"
        missing = self.root / "missing.json"
        contradiction = self.root / "contradiction.json"
        malformed.write_text("{", encoding="utf-8")
        unsupported.write_text('{"schema_version": 99}', encoding="utf-8")
        snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))
        snapshot["rows"][0]["steps"]["align"]["status"] = "complete"
        contradiction.write_text(json.dumps(snapshot), encoding="utf-8")
        inputs = [malformed, unsupported, self.valid, contradiction, missing]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(["validate", *map(str, inputs), "--json-report", str(self.report)]), 2)
        self.assertIn("unsupported schema version", errors.getvalue())
        self.assertIn("contradicts file evidence", errors.getvalue())
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["valid_count"], 1)
        self.assertEqual(result["invalid_count"], 4)
        self.assertEqual([entry["path"] for entry in result["results"]], list(map(str, inputs)))
        self.assertEqual([entry["valid"] for entry in result["results"]],
                         [False, False, True, False, False])

    def test_invalid_destinations_leave_snapshots_unchanged(self):
        original = self.valid.read_bytes()
        alias = self.root / "alias.json"
        alias.hardlink_to(self.valid)
        for path in (self.valid, alias):
            with self.subTest(path=path), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(main(["validate", str(self.valid), "--json-report", str(path)]), 2)
                self.assertIn("must differ", errors.getvalue())
                self.assertEqual(self.valid.read_bytes(), original)
