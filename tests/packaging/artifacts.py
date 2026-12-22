"""Compare two local CI runs and verify their unsigned provenance."""
import argparse
import hashlib
import json
import lzma
import os
import re
import subprocess
import tomllib
from email.parser import Parser
from email.utils import parsedate_to_datetime
from pathlib import Path

IMAGES = {"debian-13": "debian:trixie-slim", "ubuntu-24.04": "ubuntu:24.04",
          "ubuntu-26.04": "ubuntu:26.04"}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def digest(path):
    require(path.is_file() and not path.is_symlink(), f"Missing regular file: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def descriptor(directory, name, version, expected):
    fields = Parser().parsestr((directory / name).read_text())
    require(fields["Source"] == "seqrun-qc" and fields["Version"] == version,
            f"Wrong identity in {name}")
    remaining = set(expected)
    for line in fields["Checksums-Sha256"].strip().splitlines():
        checksum, size, filename = line.split()
        require(filename in remaining, f"Duplicate or unexpected reference: {filename}")
        remaining.remove(filename)
        path = directory / filename
        require(digest(path) == checksum and path.stat().st_size == int(size),
                f"Invalid {name} reference: {filename}")
    require(not remaining, f"Missing references in {name}: {remaining}")
    return fields


def check_profile(directory, epoch):
    # Read the hook's observations, not the environment requested by the caller.
    (stamp, path, host, user, mask, zone, encoding, arch, python, home, tmp,
     tz, locale, seed, parallel, observed_epoch) = (directory / "build.env").read_text().splitlines()
    if directory.name == "reference":
        uid, root = "1501", "/work"
        expected = ("0022", "UTC", "C.UTF-8", "1", "parallel=1")
    else:
        uid, root = "2502", "/independent-longer-path"
        expected = ("0002", "Australia/Sydney", "C", "871", "parallel=3")
    require((mask, tz, locale, seed, parallel) == expected, "Unexpected build profile")
    require(path == root + "/output/seqrun-qc" and tmp == root + "/tmp"
            and home == "/home/builder" + uid and host == "qc-" + directory.name
            and user.startswith(f"uid={uid}(") and f"gid={uid}(" in user,
            "Unexpected builder or build path")
    require(arch == "amd64" and observed_epoch == epoch, "Architecture or epoch mismatch")


def inventory(directory, target, revision):
    head, tree, upstream, source_tree, build, image_id, digest_ref = (
        directory / "revision").read_text().splitlines()
    distro, version, image = build.split()
    require(distro == target and image == IMAGES[target], "Wrong distribution")
    require(head == revision and tree == git("rev-parse", revision + "^{tree}"),
            "Wrong packaging revision")
    require(re.fullmatch("[0-9a-f]{40}", upstream), "Invalid source commit")
    require(source_tree == git("rev-parse", upstream + "^{tree}"), "Wrong source tree")
    changelog = git("show", revision + ":debian/changelog")
    declared = changelog.splitlines()[0].split()[1].strip("()")
    require(upstream == os.environ.get("QC_UPSTREAM", head), "Unexpected upstream revision")
    require(not git("diff", "--name-only", upstream, head, "--", ".", ":!debian",
                    ":!tests/packaging", ":!.github/workflows/debian-packaging.yml"),
            "Upstream content differs")
    require(version == declared, "Wrong Debian version")
    project = tomllib.loads(git("show", upstream + ":pyproject.toml"))["project"]
    require(project["name"] == "seqrun-qc" and project["version"] == version.rsplit("-", 1)[0],
            "Wrong upstream project or version")
    prefix = "seqrun-qc_" + version
    orig = prefix.rsplit("-", 1)[0] + ".orig.tar.xz"
    packaging = prefix + ".debian.tar.xz"
    binary, dsc = prefix + "_all.deb", prefix + ".dsc"
    primary = [orig, packaging, dsc, binary]
    info, changes = (prefix + "_amd64." + ext for ext in ("buildinfo", "changes"))
    names = primary + [info, changes]
    require({p.name for p in directory.glob("seqrun-qc_*")} == set(names),
            f"Incomplete or unexpected artifact set in {directory}")
    files = {n: {"sha256": digest(directory / n), "bytes": (directory / n).stat().st_size}
             for n in names}
    with lzma.open(directory / orig) as archive:
        source_id = subprocess.check_output(["git", "get-tar-commit-id"], input=archive.read(1024))
    require(source_id.decode().strip() == upstream, "Original archive revision mismatch")
    descriptor(directory, dsc, version, [orig, packaging])
    fields = descriptor(directory, info, version, [binary, dsc])
    descriptor(directory, changes, version, primary + [info])
    require(fields["Build-Architecture"] == "amd64", "Unexpected build architecture")
    epoch = re.search(r'SOURCE_DATE_EPOCH="(\d+)"', fields["Environment"])[1]
    date = next(line for line in changelog.splitlines() if line.startswith(" -- ")).rsplit("  ", 1)[1]
    require(int(epoch) == int(parsedate_to_datetime(date).timestamp()), "Wrong changelog epoch")
    check_profile(directory, epoch)
    packages = dict(line.split("\t", 1) for line in (directory / "packages.tsv").read_text().splitlines())
    tools = {k: packages[k] for k in ("dpkg", "dpkg-dev", "debhelper", "dh-python",
                                      "pybuild-plugin-pyproject", "python3", "python3-setuptools",
                                      "python3-wheel", "tar", "xz-utils")}
    identity = dict(project=project["name"], application=project["version"], debian=version,
                    packaging_commit=head, packaging_tree=tree, upstream_commit=upstream,
                    upstream_tree=source_tree, target=target, architecture="amd64",
                    image=image, image_id=image_id, image_digest=digest_ref,
                    tools=tools, source_date_epoch=int(epoch))
    return identity, primary, files, fields["Installed-Build-Depends"]


def run(args):
    require(re.fullmatch("[0-9a-f]{40}", args.revision), "Expected a full Git commit")
    left, right = [args.directory / name for name in ("reference", "varied")]
    a, names, first, deps = inventory(left, args.target, args.revision)
    b, _, second, other = inventory(right, args.target, args.revision)
    require(a == b and deps == other, "Different source, image or build toolchain")
    for name in names:
        print("Comparing", name, first[name], second[name], flush=True)
        require(first[name] == second[name], f"Primary artifact mismatch: {name}")
        subprocess.run(["cmp", left / name, right / name], check=True)
    for directory, records in ((left, first), (right, second)):
        manifest = dict(identity=a, status="private unsigned pair matched",
                        primary={k: records[k] for k in names},
                        transaction={k: v for k, v in records.items() if k not in names})
        for extra in ("revision", "build.env", "packages.tsv"):
            records[extra] = {"sha256": digest(directory / extra)}
        sums = "".join(f"{v['sha256']}  {k}\n" for k, v in sorted(records.items()))
        for filename, content in (("manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n"),
                                  ("SHA256SUMS", sums)):
            path = directory / filename
            if args.mode == "create":
                with path.open("x") as stream:
                    stream.write(content)
            require(path.read_bytes() == content.encode(), f"Invalid {path}")
        subprocess.run(["sha256sum", "--strict", "--check", "SHA256SUMS"], cwd=directory, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["create", "verify"])
    parser.add_argument("target", choices=IMAGES)
    parser.add_argument("revision", help="expected full packaging commit")
    parser.add_argument("directory", type=Path)
    run(parser.parse_args())
