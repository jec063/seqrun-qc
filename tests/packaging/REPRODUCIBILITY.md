# Rebuild a private Debian snapshot

Compare two independent builds on **one amd64 distribution at a time**.
Use a trusted, full checkout on Linux with the [packaging CI prerequisites](README.md),
GNU cmp (diffutils), sha256sum and Python 3.11+ for the verifier. The CLI
still requires only Python 3.10+ and its standard library. Allow several GB
of free Docker space. Run targets in sequence on small machines.

```sh
set -eu
work=$(mktemp -d)
rev=$(git rev-parse HEAD)
echo "Private results in $work"
for target in debian-13 ubuntu-24.04 ubuntu-26.04; do
    tests/packaging/reproducible.sh "$target" "$work/$target" "$rev"
done
```

By default the upstream revision equals the selected packaging revision.
For a separate [verified upstream commit](README.md#select-upstream-source),
export QC_UPSTREAM before running the wrapper and keep the same value
when verifying. The commit must be reachable in both fresh clones.

Each destination must be new and outside the repository. An omitted revision
defaults to HEAD. Only committed changes are built. Use the same trusted
revision for the scripts and sources when preparing a new candidate.
The wrapper clones twice without local hard links, checks Git integrity,
then runs the complete CI pipeline in each checkout. Apt needs networking
during provisioning. Docker disconnects the builder and the container checks
for loopback alone before source construction, extraction and rebuilding.
The separate runtime preparation downloads interpreter packages for the
offline lifecycle tests. No generated package passes between builds.

## What must match

Compare the original upstream .orig.tar.xz, Debian .debian.tar.xz, unsigned
.dsc and Architecture all .deb by size, SHA256 and cmp. Use the same source,
version, target, base image and installed build dependencies. Different
distributions can select different compressors, interpreters or toolchains.
Tags and apt suites move. Record the image digest and dependencies before
trying to replay an old build. A changed toolchain needs a new comparison.

Git archive supplies tracked upstream content and commit time. Single-threaded
xz compresses the tar stream. The committed debian/ files supply
the package identity, copyright and build rules. The Debian layer is
created by dpkg-source. Source staging and extraction use umask 0022 because
dpkg-source can add group write permission with 0002. The subsequent build
keeps its own umask and must reproduce the initial Debian tarball.

With no override, dpkg-buildpackage sets SOURCE_DATE_EPOCH from the latest
Debian changelog entry. The hook and .buildinfo must agree with that entry.
Git time and changelog time have different sources and can differ. Leave actual build dates intact.

| Observed setting | reference | varied |
|---|---|---|
| Root and TMPDIR | /work and /work/tmp | /independent-longer-path and its tmp directory |
| User and primary group IDs | 1501 | 2502 |
| HOME | /home/builder1501 | /home/builder2502 |
| Hostname | qc-reference | qc-varied |
| TZ and LC_ALL | UTC and C.UTF-8 | Australia/Sydney and C |
| umask and PYTHONHASHSEED | 0022 and 1 | 0002 and 871 |
| Debian job limit | 1 | 3 |

The build hook records actual UTC time, physical directory, hostname, id,
mask, zone, charmap, architecture, Python, HOME, TMPDIR, TZ, LC_ALL,
PYTHONHASHSEED, DEB_BUILD_OPTIONS and epoch in build.env, in that order.
A job limit alone does not demonstrate concurrent work. This combined
experiment does not vary filesystem traversal.

## Verify retained outputs

```sh
target=debian-13
pair="$work/$target"
python3 tests/packaging/artifacts.py verify "$target" "$rev" "$pair"
(cd "$pair/reference" && sha256sum --strict -c SHA256SUMS)
(cd "$pair/varied" && sha256sum --strict -c SHA256SUMS)
```

The wrapper runs the same Python command with `create` before `verify`.
Creation refuses to overwrite evidence. JSON separates identity and primary
hashes from transaction hashes. SHA256SUMS covers six artifacts and three
local records per run. Verification recomputes the expected manifests,
checks Git and changelog identities, Debian descriptor references, observed
profiles and pair equality. A missing or modified record fails verification.
Raw .buildinfo, .changes, logs and inventories may differ between builds.
For example, Build-Date or Environment changes the .buildinfo hash recorded
by .changes. Keep both originals. The manifests are unsigned and cannot prove
publisher identity or prevent coordinated replacement of evidence.

## Diagnose differences

Read the failed stage in reference.log or varied.log first. If provisioning
failed, check disk space, apt mirrors and base image availability. Retry in
a new directory. A profile directory may exist before its build completes.
Trust a rehearsal only after both lifecycle checks and verification exit zero.

```sh
diff -u "$pair"/{reference,varied}/*.buildinfo
diff -u "$pair"/{reference,varied}/*.changes
diffoscope --max-report-size 30000 "$pair"/{reference,varied}/*.debian.tar.xz
diffoscope --max-report-size 30000 "$pair"/{reference,varied}/*.deb
```

Use Bash and run diagnostic commands separately. Exit 1 means differences.
Start with the first changed input, then follow .dsc and .changes references.
Use tar tvf for entry modes and order, ar tv for Debian binary members and
dpkg-deb -c for installed paths.

For a separate reprotest experiment use a disposable Debian 13 builder with
the build dependencies, reprotest, diffoscope-minimal and tzdata installed.
Disconnect it from networking. Stage the clean source tree with debian/ as /lab/source
and its original tarball in /lab/up. Use a fresh control and results path.

```sh
set -eu
mkdir -p /control /reference/source-root
cp -r /lab/source /control/
cp /lab/up/*.orig.tar.xz /control/
(cd /control/source && dpkg-buildpackage -us -uc -sa)
(cd /control && cp *.deb *.dsc *.orig.tar.xz *.debian.tar.xz /reference/source-root/)
cd /tmp
reprotest --control-build=/reference -vv --store-dir=/tmp/results \
  --variations=-all,+aslr,+build_path,+timezone,+home,+umask \
  -c 'pwd; umask; echo "TZ=$TZ HOME=$HOME LANG=$LANG"; date; cp up/* .; cd source && dpkg-buildpackage -us -uc -sa' \
  /lab '*.deb *.dsc *.orig.tar.xz *.debian.tar.xz' -- null
```

The null backend runs directly in the disposable builder. The external
control avoids disabling ASLR where setarch -R is denied. Keep ASLR enabled.
This test reuses a staged upstream archive and skips extraction. The clean
pair above covers both stages independently. No privileged container is needed.

## When to run

Keep the existing three-target CI gate for changes. Run a Debian pair on
demand for packaging changes, then all three pairs before release review.
Use reprotest for focused investigations. The pair costs two full pipelines.
Keep outputs private. Local verification does not establish hosted execution
or distribution archive acceptance.

See the [definition](https://reproducible-builds.org/docs/definition/),
[epoch specification](https://reproducible-builds.org/specs/source-date-epoch/),
[reprotest manual](https://manpages.debian.org/trixie/reprotest/reprotest.1.en.html)
and [diffoscope](https://diffoscope.org/).
