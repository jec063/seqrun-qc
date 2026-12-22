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
Keep logs private. The snapshot has temporary metadata and is local only.

The inventory check includes the compressed section 1 manual and the Debian
changelog. Each container enables those paths even on minimized images.
To test CLI behavior independently of package transactions, use the matching
source and binary artifacts with the native runner in a disposable testbed.
The installed DEP-8 test uses only the package, Python and synthetic fixtures.
