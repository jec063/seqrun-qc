#!/bin/bash
set -euo pipefail
image=${1:?prepared image}
deb=${2:?snapshot deb}
here=$(dirname "$(realpath "$0")")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
version=$(dpkg-deb -f "$deb" Version)
test "$(dpkg-deb -f "$deb" Package)" = seqrun-qc
low=$version~test1
dpkg --compare-versions "$low" lt "$version"
dpkg-deb -R "$deb" "$tmp/tree"
cd "$tmp/tree"
sed -i "s/^Version: .*/Version: $low/" DEBIAN/control
doc=usr/share/doc/seqrun-qc/changelog.Debian.gz
gzip -dc "$doc" | sed "1s/([^)]*)/($low)/" | gzip -n >new.gz
mv new.gz "$doc"
find usr -type f -print0 | sort -z | xargs -0 md5sum >DEBIAN/md5sums
cd - >/dev/null
mkdir "$tmp/input"
dpkg-deb --root-owner-group -b "$tmp/tree" "$tmp/input/old.deb"
cp "$deb" "$tmp/input/current.deb"
cp -r "$here"/{inside.sh,verify.py,../../demo,../fixtures/compatibility} "$tmp/input/"
chmod -R a+rX "$tmp/input"
sha256sum "$tmp/input/"*.deb
for scenario in upgrade remove purge; do
    echo "START $scenario"
    docker run --rm --network none -v "$tmp/input:/input:ro" "$image" \
        bash /input/inside.sh "$scenario" "$version"
    echo "PASS $scenario"
done
