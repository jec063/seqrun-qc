# Offline package lifecycle checks

Run from the repository root on Linux with Bash, Docker, dpkg-deb and GNU
core utilities. Use trusted base images and local packages. The preparation
step needs network access and a system CA bundle. It caches Python archives
in a disposable image without installing Python.

```sh
bash tests/packaging/prepare.sh debian:trixie-slim
bash tests/packaging/lifecycle.sh qc-ready:trixie-slim /path/to/snapshot.deb
```

Repeat with ubuntu:24.04 and ubuntu:26.04 and the matching qc-ready tags
and binaries. Preparation replaces the corresponding local qc-ready tag.
Each lifecycle run starts three new containers without networking.

* Upgrade a temporary lower revision and reinstall twice. The lower revision
  repacks the same binary with adjusted control, changelog and checksums.
* Remove, then purge.
* Purge directly, reinstall and confirm the checksum guard detects a
  deliberately changed disposable report.

The container entry point checks package status, inventory and database
health. It opts into package documentation on slim images. The application
checks run as nobody with an empty environment except HOME and PATH.
Only the scripts, packages and synthetic fixtures are mounted read-only.
No checkout is mounted. Successful runs print PASS for all three scenarios.
Keep logs private. UNRELEASED builds are local review artifacts.

The inventory check includes the compressed section 1 manual and the Debian
changelog. Each container enables those paths even on minimized images.
To test CLI behavior independently of package transactions, use the matching
source and binary artifacts with the native runner in a disposable testbed.
The installed DEP-8 test uses only the package, Python and synthetic fixtures.

## Reproduce the packaging workflow

For two independent builds and private checksums, see the [reproducibility guide](REPRODUCIBILITY.md).

On an amd64 Linux machine use Bash, Git with full history, Docker Engine,
dpkg-dev, GNU coreutils, tar, gzip, xz and a system CA bundle. Use a fresh
trusted checkout. Run from the repository root.

```sh
tests/packaging/ci.sh debian-13
tests/packaging/ci.sh ubuntu-24.04
tests/packaging/ci.sh ubuntu-26.04
```

Run all three with a nonzero status if any target fails.

```sh
status=0
for target in debian-13 ubuntu-24.04 ubuntu-26.04; do
    tests/packaging/ci.sh "$target" >"$target.log" 2>&1 || status=1
done
exit "$status"
```

Local logs contain synthetic reports and transaction details. Keep them
private. Docker access is powerful. Run untrusted changes only on isolated
disposable runners. Never execute the null backend on the host.

### What runs

The workflow checks every pull request, pushes to main and packaging/debian
and manual dispatches. No path filters or reduced checks. The hosted log
filter retains stage results and Lintian tags and requires evidence of at
least 59 regression tests. Additions do not require a count change. A
deliberate reduction needs review. Run locally for complete failure traces.

1. ci.sh exports the committed upstream files and debian/ separately.
   The source archive excludes debian/, tests/packaging and the packaging
   workflow. The Debian layer uses the checked-in control, changelog and
   copyright directly. See the revision selection instructions below.
2. Docker starts the target image and checks its identity. Apt installs
   build-essential and test tools, then resolves Build-Depends from control
   with apt-get build-dep. The Docker bridge is disconnected before building.
   The builder verifies loopback-only networking, extracts the unsigned
   source and builds it again without Git. The existing pybuild guard must
   see the staged module and nonzero test discovery.
3. ShellCheck, gate unit tests and Lintian run in the target. The complete
   .changes manifest covers the source and binary. Read the diagnostic
   before editing lintian_gate.py. One initial-upload-closes-no-bugs
   reflects a local snapshot without an ITP. Only Noble accepts one source
   newer-standards-version because its checker predates Policy 4.7.0.
   Remove resolved exceptions after confirming all target versions. Review
   new tags for real defects first. Any proposed exception needs exact scope,
   count, rationale and a regression test. Never regenerate from logs.
4. Native autopkgtest uses the isolated builder as a disposable null testbed.
   Inspect the installed test summary and three unittest results. Check the
   runner exit even after PASS. For infrastructure failures check apt sources,
   apt-utils, offline cleanup and the unprivileged account. External apt
   sources are moved aside before the runner refreshes local indices.
   Manual checks include restoring Ubuntu's diverted man command, enabling
   documentation on slim images, rendering and running examples.
5. Each run stages a new runtime image with cached interpreter archives and
   exercises all three lifecycle paths offline. A failure names the stage.
   Find the last START marker and preceding apt or assertion output. Repeat
   the target command or use the standalone lifecycle invocation above with
   a matching private package. The upgrade uses identical application code.

The workflow has no upload, release or signing step. Package files and
runtime images are temporary. Changes to mirror contents and floating base
tags can affect timings and tool findings. Verify the recorded image digest
and versions before comparing runs. Repeat-build analysis, archive acceptance
and public distribution remain separate. Keep the package UNRELEASED until a release is authorized.

## Select upstream source

The default source commit is the packaging checkout's HEAD. To reuse an
upstream archive identity across packaging-only revisions, fetch the reviewed
release commit into the full clone. Verify its full object ID against the
approved release record before setting QC_UPSTREAM. For example, after a
corresponding tag exists, run the following in Bash using a trusted tag.

```sh
set -eu
version=$(dpkg-parsechangelog -S Version)
export QC_UPSTREAM=$(git rev-parse --verify "refs/tags/v${version%-*}^{commit}")
git show -s --format='%H %s' "$QC_UPSTREAM"
tests/packaging/ci.sh debian-13
```

A full commit ID also works before tagging. The script requires identical
upstream file content in the selected revision and packaging checkout,
and a matching Python version in pyproject.toml. Git tags alone do not
authenticate the publisher. Keep the selected commit and original archive
unchanged for later Debian revisions of the same upstream release.

For a new upstream version, update pyproject.toml and the first entry in
debian/changelog together. Use a real changelog date and the appropriate
Debian revision. Review debian/copyright and the maintainer mailbox.
The package uses ordinary 3.0 (quilt) metadata. With the corresponding
orig.tar.xz in the parent directory and build dependencies installed,
run `dpkg-buildpackage -us -uc -sa` from a clean source tree.

The Python sdist carries application tests and examples. Debian development
helpers require the full Git checkout. Use the Git-based instructions here
for Debian source packages.
