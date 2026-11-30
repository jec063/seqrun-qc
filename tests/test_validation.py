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

    def test_schema_command_describes_default_and_legacy_documents(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["schema"]), 0)
        current = json.loads(output.getvalue())
        self.assertEqual(current["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(current["required"], ["schema_version", "kind", "run"])
        self.assertEqual(current["properties"]["kind"]["const"], "seqrun-qc.snapshot")
        self.assertIn("label", current["properties"])

        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["schema", "--snapshot-version", "1"]), 0)
        legacy = json.loads(output.getvalue())
        self.assertEqual(legacy["required"], ["schema_version", "steps", "status_totals", "rows"])
        self.assertEqual(legacy["properties"]["schema_version"]["const"], 1)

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

    def test_offline_migration_preserves_run_data_in_both_directions(self):
        original = self.valid.read_bytes()
        converted = self.root / "schema2.json"
        restored = self.root / "schema1.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["migrate", str(self.valid), "--json-report", str(converted)]), 0)
            self.assertEqual(main(["migrate", str(converted), "--json-report", str(restored),
                                   "--snapshot-version", "1"]), 0)
            self.assertEqual(main(["validate", str(self.valid), str(converted),
                                   "--json-report", str(self.report)]), 0)
        data = json.loads(converted.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["kind"], "seqrun-qc.snapshot")
        self.assertEqual({"schema_version": 1, **data["run"]}, json.loads(original))
        self.assertEqual(json.loads(restored.read_text(encoding="utf-8")), json.loads(original))
        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual([entry["snapshot_schema_version"] for entry in report["results"]], [1, 2])
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["migrate", str(self.valid), "--json-report", str(self.valid)]), 2)
        self.assertEqual(self.valid.read_bytes(), original)

    def test_rejects_mislabeled_or_malformed_schema2_snapshots(self):
        run = json.loads(self.valid.read_text(encoding="utf-8"))
        run.pop("schema_version")
        bad = self.root / "bad.json"
        for fields, message in (
            ({"kind": "wrong"}, "snapshot kind must be"),
            ({"run": []}, "requires a run object"),
            ({"run": {**run, "schema_version": 1}}, "without a schema_version field"),
            ({"label": None}, "run label must be"),
        ):
            document = {"schema_version": 2, "kind": "seqrun-qc.snapshot", "run": run, **fields}
            bad.write_text(json.dumps(document), encoding="utf-8")
            with self.subTest(fields=fields.keys()), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["validate", str(bad)]), 2)
                self.assertIn(message, err.getvalue())

    def test_labeled_runs_appear_in_reports_without_affecting_evaluation(self):
        run = json.loads(self.valid.read_text(encoding="utf-8"))
        run.pop("schema_version")
        labeled = self.root / "labeled.json"
        label = "Demo <before>"
        document = {"schema_version": 2, "kind": "seqrun-qc.snapshot", "run": run, "label": label}
        labeled.write_text(json.dumps(document), encoding="utf-8")
        html = self.root / "report.html"
        for command, args, code in (
            ("compare", [str(self.valid), str(labeled), "--fail-on-regression"], 0),
            ("history", [str(self.valid), str(labeled), str(self.valid), "--fail-on-regression"], 0),
            ("gate", [str(labeled), "--require-complete", "align"], 1),
        ):
            with self.subTest(command=command), redirect_stdout(io.StringIO()):
                self.assertEqual(main([command, *args, "--json-report", str(self.report),
                                       "--html-report", str(html)]), code)
                report = json.loads(self.report.read_text(encoding="utf-8"))
                expected = {"compare": {"before": None, "after": label},
                            "history": [None, label, None], "gate": label}
                key = "run_label" if command == "gate" else "run_labels"
                self.assertEqual(report[key], expected[command])
                rendered = html.read_text(encoding="utf-8")
                self.assertIn("Demo &lt;before&gt;", rendered)
                self.assertNotIn(label, rendered)

        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["validate", str(labeled), "--json-report", str(self.report)]), 0)
        result = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(result["results"][0]["run_label"], label)

        with redirect_stdout(io.StringIO()) as terminal:
            self.assertEqual(main(["migrate", str(labeled), "--json-report", str(self.report)]), 0)
            self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), document)
            self.assertEqual(main(["migrate", str(labeled), "--json-report", str(self.report),
                                   "--snapshot-version", "1"]), 0)
        self.assertIn("Schema 1 copy omits the run label.", terminal.getvalue())
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), {"schema_version": 1, **run})
