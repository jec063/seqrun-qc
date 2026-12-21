#!/usr/bin/env bash
# Install each distribution away from the source checkout and compare saved snapshots.
set -euo pipefail

dist_dir=$(cd "$1" && pwd)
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
