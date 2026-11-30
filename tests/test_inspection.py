import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from seqrun_qc.cli import main


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "compatibility" / "v0.2.0-before.json"


class InspectionTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.report = self.root / "inspection.json"
        self.snapshot = self.root / "saved.json"
        self.snapshot.write_bytes(FIXTURE.read_bytes())

    def test_inspect_old_snapshot_offline(self):
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(["inspect", str(self.snapshot)]), 0)
        output = terminal.getvalue()
        self.assertIn("(schema 1)", output)
        self.assertIn("Rows selected: 3 of 3.", output)
        self.assertIn("'align': incomplete", output)
        self.assertIn("recovers.filtered.bam.bai", output)

    def test_select_preserves_row_order_and_all_duplicate_ids(self):
        original = json.loads(FIXTURE.read_text(encoding="utf-8"))
        original.pop("schema_version")
        for row_number in (5, 6):
            original["rows"].append({
                "row": row_number, "sample_id": "duplicate", "read1": "", "read2": "",
                "issues": ["duplicate sample_id"], "steps": {},
            })
        document = {
            "schema_version": 2, "kind": "seqrun-qc.snapshot",
            "label": "Labeled run", "run": original,
        }
        self.snapshot.write_text(json.dumps(document), encoding="utf-8")
        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main([
                "inspect", str(self.snapshot), "--sample-id", "duplicate",
                "--sample-id", "recovers", "--sample-id", "duplicate",
                "--json-report", str(self.report),
            ]), 0)
        self.assertIn("Run label: 'Labeled run'", terminal.getvalue())
        self.assertIn("Issue: 'duplicate sample_id'", terminal.getvalue())
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result, {
            "schema_version": 1, "snapshot": str(self.snapshot), "snapshot_schema_version": 2,
            "run_label": "Labeled run", "step_names": ["align"],
            "rows": [original["rows"][0], *original["rows"][-2:]],
        })

    def test_missing_ids_and_protected_report_paths_are_errors(self):
        self.report.write_text("original", encoding="utf-8")
        data = self.snapshot.read_bytes()
        alias = self.root / "alias.json"
        alias.hardlink_to(self.snapshot)
        base = ["inspect", str(self.snapshot)]
        with redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main([*base, "--sample-id", "missing", "--json-report", str(self.report)]), 2)
            self.assertEqual(main([*base, "--json-report", str(alias)]), 2)
        self.assertIn("sample IDs not found", errors.getvalue())
        self.assertIn("must differ", errors.getvalue())
        self.assertEqual(self.snapshot.read_bytes(), data)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "original")
