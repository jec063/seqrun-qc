#!/bin/bash
set -euo pipefail
target=${1:?choose debian-13, ubuntu-24.04 or ubuntu-26.04}
case "$target" in
    debian-13) image=debian:trixie-slim ;;
    ubuntu-24.04) image=ubuntu:24.04 ;;
    ubuntu-26.04) image=ubuntu:26.04 ;;
    *) echo "Unsupported target: $target" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/../.."
profile=${QC_PROFILE:-}
record=${QC_RECORD:-}
case "$profile" in
    reference|varied) mkdir "${record:?new private output directory required}" ;;
    "") [[ -z $record ]] ;;
    *) exit 2 ;;
esac
tmp=$(mktemp -d)
runtime="qc-runtime:$(basename "$tmp")"
builder=
stage=source
start=$SECONDS
summary=${GITHUB_STEP_SUMMARY:-/dev/null}

report() {
    echo "$target $*" | tee -a "$summary"
}
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if ((rc)); then report "FAIL $stage (exit $rc)"; fi
    if [[ -n $builder ]]; then docker rm -f "$builder" >/dev/null; fi
    if docker image inspect "$runtime" >/dev/null 2>&1; then docker image rm "$runtime"; fi
    rm -rf "$tmp"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

next() {
    report "PASS $stage ($((SECONDS-start))s)"
    stage=$1
    start=$SECONDS
    echo "Starting $stage"
}

# Use the reviewed snapshot for packaging-only changes. Test changed upstream
# files from HEAD under a distinct development version.
base=15252c15ebc23ed4bda1ab54c1ce56f83f63edb6
head=$(git rev-parse HEAD)
source_commit=$base
paths=(. ':!debian' ':!tests/packaging' ':!.github/workflows/debian-packaging.yml')
if ! git diff --quiet "$base" "$head" -- "${paths[@]}"; then source_commit=$head; fi
mkdir -p "$tmp/work/source"
root=$tmp/work/source
# Keep source preparation independent of the invoking shell’s creation mask.
umask 0022
git archive "$head" debian | tar -x -C "$root"
for f in control changelog; do
    sed 's/@MAINTAINER@/Local CI Only <ci@example.invalid>/' "$root/debian/$f.in" >"$root/debian/$f"
    rm "$root/debian/$f.in"
done
if [[ $source_commit != "$base" ]]; then
    sed -i "1s/-1)/+ci.${head:0:12}-1)/;s/$base/$head/" "$root/debian/changelog"
fi
echo 'CI only. Rights unresolved. Do not distribute.' >"$root/debian/copyright"
version=$(dpkg-parsechangelog -l"$root/debian/changelog" -S Version)
orig=$tmp/work/seqrun-qc_${version%-*}.orig.tar.xz
git archive --prefix="seqrun-qc-${version%-*}/" "$source_commit" -- "${paths[@]}" | xz -T1 >"$orig"
tar -xf "$orig" --strip-components=1 -C "$root"
chmod -R a+rX "$tmp/work"
report "HEAD $head upstream $source_commit package $version image $image"
next environment
builder=$(docker run -d --hostname "qc-${profile:-ci}" "$image" sleep infinity)
docker image inspect --format '{{json .RepoDigests}}' "$image"
docker cp "$tmp/work" "$builder:/work"
docker cp tests/packaging "$builder:/ci"
docker cp /etc/ssl/certs/ca-certificates.crt "$builder:/tmp/ca.pem"
docker exec "$builder" touch /ci-job
next dependencies
docker exec "$builder" bash /ci/build.sh provision "$target"
docker network disconnect bridge "$builder"
[[ $(docker inspect -f '{{len .NetworkSettings.Networks}}' "$builder") == 0 ]]
for check in build audit installed manual; do
    next "$check"
    docker exec "$builder" bash /ci/build.sh "$check" "$target" "$profile"
done
deb=seqrun-qc_${version}_all.deb
docker cp "$builder:/work/output/$deb" "$tmp/$deb"
if [[ -n $record ]]; then
    docker exec -w /work/output "$builder" sh -c 'tar cf - seqrun-qc_*' \
        | tar xf - -C "$record"
    docker exec "$builder" dpkg-query -W >"$record/packages.tsv"
    docker exec "$builder" cat /work/build.env >"$record/build.env"
    {
        git rev-parse HEAD 'HEAD^{tree}' "$source_commit" "$source_commit^{tree}"
        echo "$target" "$version" "$image"
        docker inspect -f '{{.Image}}' "$builder"
        docker image inspect -f '{{index .RepoDigests 0}}' "$image"
    } >"$record/revision"
fi
docker rm -f "$builder"
builder=
next runtime
bash tests/packaging/prepare.sh "$image" "$runtime"
next lifecycle
bash tests/packaging/lifecycle.sh "$runtime" "$tmp/$deb"
report "PASS lifecycle ($((SECONDS-start))s)"
