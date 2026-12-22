"""Run from each pybuild wheel staging directory."""

import sys
import unittest
from pathlib import Path

from seqrun_qc import cli

# Only the checkout-version subprocess should add the staged src/ to its path.
module = Path(cli.__file__).resolve()
print(f"Testing {module}", flush=True)
if module != Path.cwd() / "seqrun_qc" / "cli.py":
    sys.exit("Expected the module staged by pybuild")

suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.testsRun:
    sys.exit("No tests discovered")
sys.exit(not result.wasSuccessful())
