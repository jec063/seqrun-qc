#!/bin/bash
# Run locally. The private output directory must not already exist.
set -euo pipefail
target=${1:?target required}
output=$(realpath -m "${2:?new private output directory required}")
cd "$(dirname "$0")/../.."
revision=$(git rev-parse "${3:-HEAD}^{commit}")
case "$output/" in
    "$PWD/"*) echo "Choose a directory outside the checkout" >&2; exit 2 ;;
esac
mkdir -m 700 "$output"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for profile in reference varied; do
    echo "Building $revision ($profile)"
    git clone -q --no-local . "$tmp/$profile"
    (
        cd "$tmp/$profile"
        git checkout -q --detach "$revision"
        git fsck --full
        export QC_PROFILE=$profile QC_RECORD="$output/$profile"
        tests/packaging/ci.sh "$target"
    ) 2>&1 | tee "$output/$profile.log"
done
python3 tests/packaging/artifacts.py create "$target" "$revision" "$output"
python3 tests/packaging/artifacts.py verify "$target" "$revision" "$output"
