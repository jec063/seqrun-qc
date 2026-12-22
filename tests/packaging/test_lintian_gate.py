import io
import unittest
from contextlib import redirect_stdout

from lintian_gate import check

KNOWN = "W: seqrun-qc: copyright-without-copyright-notice\n"
OTHER = "W: seqrun-qc: initial-upload-closes-no-bugs [path:1]\n"
NOBLE = "W: seqrun-qc source: newer-standards-version 4.7.0\n"


class Gate(unittest.TestCase):
    def test_known_and_resolved(self):
        log = io.StringIO()
        with redirect_stdout(log):
            check("ubuntu-24.04", KNOWN + OTHER + NOBLE)
            check("debian-13", KNOWN)
        self.assertIn("3 known warnings", log.getvalue())
        self.assertIn("Resolved warning: binary initial-upload-closes-no-bugs", log.getvalue())

    def test_regressions(self):
        for line in ("W: seqrun-qc: new-tag", "E: seqrun-qc: error-tag",
                     KNOWN, NOBLE, OTHER.replace("qc:", "qc source:")):
            with self.subTest(line=line), self.assertRaises(ValueError):
                check("debian-13", KNOWN + line)

    def test_invalid(self):
        for output in ("", "  ", "broken", KNOWN + "W: incomplete"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                check("debian-13", output)


if __name__ == "__main__":
    unittest.main()
