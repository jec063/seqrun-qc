#!/usr/bin/env bash
# Install each distribution away from the source checkout and compare saved snapshots.
set -euo pipefail

dist_dir=$(cd "$1" && pwd)
license=$(realpath "$(dirname "$0")/../LICENSE")
fixtures=$(cd "$(dirname "$0")/fixtures/compatibility" && pwd)
work_dir=$(mktemp -d)
trap 'rm -rf "$work_dir"' EXIT
unset PYTHONPATH
cd "$work_dir"

shopt -s nullglob
wheels=("$dist_dir/"*.whl)
sources=("$dist_dir/"*.tar.gz)
if [[ ${#wheels[@]} -ne 1 || ${#sources[@]} -ne 1 ]]; then
  echo "Expected one wheel and one source distribution in $dist_dir" >&2
  exit 1
fi

python - "$license" "${wheels[0]}" "${sources[0]}" <<'PYTHON'
from pathlib import Path
import sys
import tarfile
import zipfile

license_file, wheel, source = map(Path, sys.argv[1:])
with zipfile.ZipFile(wheel) as archive:
    notices = [n for n in archive.namelist() if n.endswith("/LICENSE")]
    assert len(notices) == 1 and archive.read(notices[0]) == license_file.read_bytes()
with tarfile.open(source) as archive:
    files = {n.partition("/")[2]: n for n in archive.getnames()}
    assert archive.extractfile(files["LICENSE"]).read() == license_file.read_bytes()
    assert "THIRD_PARTY.md" in files
    assert not any(n.startswith(("tests/packaging/", "debian/")) for n in files)
PYTHON

for package in "${wheels[0]}" "${sources[0]}"; do
  venv="$work_dir/${package##*/}.venv"
  python -m venv "$venv"
  "$venv/bin/python" -m pip --disable-pip-version-check install "$package"
  "$venv/bin/python" -m pip check
  expected=$("$venv/bin/python" -c 'from importlib.metadata import version; print(version("seqrun-qc"))')
  actual=$("$venv/bin/seqrun-qc" --version)
  test "$actual" = "seqrun-qc $expected"
  "$venv/bin/seqrun-qc" compare "$fixtures/v0.2.0-before.json" "$fixtures/v0.2.0-after.json" \
    --json-report "$venv/comparison.json"
  "$venv/bin/python" - "$venv/comparison.json" <<'PYTHON'
import json
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert data["counts"] == {"transitions": 2, "regressions": 1, "recoveries": 1}, data["counts"]
PYTHON
done

tar -xzf "${sources[0]}"
source_name=${sources[0]##*/}
cd "${source_name%.tar.gz}"
"$work_dir/$source_name.venv/bin/python" -m unittest discover -s tests -q
