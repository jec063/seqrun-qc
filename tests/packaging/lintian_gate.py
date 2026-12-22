"""Check one complete .changes audit. Never learn a baseline from the build."""
import re
import sys
from collections import Counter

# Counts apply to each source or binary, not to the whole upload.
COMMON = {
    ("binary", "copyright-without-copyright-notice"): 1,  # rights pending
    ("binary", "initial-upload-closes-no-bugs"): 1,  # no public ITP
}
EXTRA = {
    "debian-13": {},
    "ubuntu-24.04": {("source", "newer-standards-version"): 1},  # knows 4.6.2
    "ubuntu-26.04": {},
}


def check(target, output):
    expected = Counter(COMMON | EXTRA[target])
    warnings = Counter()
    errors = []
    lines = output.splitlines()
    if not lines:
        raise ValueError("empty Lintian audit")
    for line in lines:
        match = re.fullmatch(r"([EWIPX]): seqrun-qc( source)?: ([a-z0-9-]+)(?: .*)?", line)
        if not match:
            raise ValueError(f"unrecognized Lintian output: {line!r}")
        severity, source, tag = match.groups()
        if severity == "E":
            errors.append(line)
        elif severity == "W":
            warnings[("source" if source else "binary", tag)] += 1
    for key, count in (expected - warnings).items():
        print("Resolved warning:", *key, count)
    for key, count in (warnings - expected).items():
        errors.append(f"Unexpected warning: {key} (+{count})")
    if errors:
        raise ValueError("\n".join(errors))
    print(f"Lintian: {sum(warnings.values())} known warnings, no regressions")


if __name__ == "__main__":
    check(sys.argv[1], sys.stdin.read())
