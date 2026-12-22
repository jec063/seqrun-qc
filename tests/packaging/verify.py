"""Exercise only the installed CLI from an unprivileged temporary workspace."""
import csv
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from seqrun_qc import cli


def run(code, *args):
    result = subprocess.run(["seqrun-qc", *args], capture_output=True, text=True)
    print(args, result.returncode, result.stderr, flush=True)
    assert result.returncode == code, result
    assert "Traceback" not in result.stderr + result.stdout
    if code == 2:
        assert result.stderr.strip()
    return result.stdout


assert os.getuid() and sys.prefix == sys.base_prefix
assert shutil.which("seqrun-qc") == "/usr/bin/seqrun-qc"
assert cli.__file__ == "/usr/lib/python3/dist-packages/seqrun_qc/cli.py"
expected = subprocess.check_output(
    ["dpkg-query", "-W", "-f=${Version}", "seqrun-qc"], text=True
).rsplit("-", 1)[0]
assert version("seqrun-qc") == expected
assert importlib.util.find_spec("pip") is None
print(cli.__file__, version("seqrun-qc"))
assert run(0, "--version").strip() == "seqrun-qc " + expected
assert "check" in run(0, "--help")
run(2, "--unknown")
run(2, "validate", "missing.json")
if sys.argv[1] == "create":
    shutil.copytree("/input/demo", "demo")
    Path("reports").mkdir()
    for name in ("before", "after", "final"):
        run(int(name != "final"), "check", "demo/rerun/samples.csv",
            f"demo/rerun/{name}", "--config", "demo/flat/steps.json",
            "--report", f"reports/{name}.csv", "--json-report", f"reports/{name}.json")
        with open(f"reports/{name}.csv") as stream:
            assert len(list(csv.DictReader(stream))) == 3
    Path("demo").rename("moved")
    run(0, "compare", "reports/before.json", "reports/after.json",
        "--html-report", "reports/diff.html")
    assert "regresses" in Path("reports/diff.html").read_text()
    run(0, "migrate", "/input/compatibility/v0.2.0-before.json",
        "--json-report", "reports/migrated.json")
    assert json.loads(Path("reports/migrated.json").read_text())["schema_version"] == 2

before, after, final = ("reports/" + n + ".json" for n in ("before", "after", "final"))
assert not Path("demo").exists()
run(0, "validate", before, after, final, "reports/migrated.json")
run(1, "compare", before, after, "--fail-on-regression")
run(0, "history", before, after, final)
run(1, "gate", after, "--require-complete", "align")
run(0, "gate", final, "--require-complete", "align")
run(0, "inspect", after, "--sample-id", "regresses")
assert "properties" in json.loads(run(0, "schema"))
