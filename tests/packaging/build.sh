#!/bin/bash
# Only invoked by ci.sh in a disposable builder.
set -euo pipefail
[[ -f /.dockerenv && $0 == /ci/build.sh && -f /ci-job ]]
if [[ $1 == observe ]]; then
    {
        date -u --iso-8601=seconds
        pwd -P
        hostname
        id
        umask
        date +%Z
        locale charmap
        dpkg --print-architecture
        python3 --version
        printenv HOME TMPDIR TZ LC_ALL PYTHONHASHSEED DEB_BUILD_OPTIONS SOURCE_DATE_EPOCH
    } | tee /work/build.env
    exit
fi
cd /work
export DEBIAN_FRONTEND=noninteractive
if [[ $1 != rebuild ]]; then export LC_ALL=C.UTF-8; fi

provision() {
    # shellcheck source=/dev/null
    source /etc/os-release
    echo "$PRETTY_NAME $(dpkg --print-architecture)"
    [[ "$ID-$VERSION_ID" == "$1" ]]
    printf 'path-include /usr/share/man/*\npath-include /usr/share/doc/seqrun-qc/*\n' \
        >/etc/dpkg/dpkg.cfg.d/zzdocs
    sed -i 's|http://|https://|g' /etc/apt/sources.list.d/*.sources
    echo 'Acquire::https::CaInfo "/tmp/ca.pem";' >/etc/apt/apt.conf.d/90ca
    apt-get update --error-on=any
    apt-get -y --no-install-recommends install build-essential lintian autopkgtest \
        apt-utils man-db mandoc shellcheck tzdata
    apt-get -y --no-install-recommends build-dep ./source
    # Keep null-backend cleanup from refreshing remote repositories.
    mv /etc/apt/sources.list.d/*.sources /tmp/
    rm /tmp/ca.pem /etc/apt/apt.conf.d/90ca
    if [[ -e /usr/bin/man.REAL ]]; then
        mv /usr/bin/man /tmp/man.stub
        dpkg-divert --local --rename --remove /usr/bin/man
    fi
    dpkg-query -W dpkg debhelper dh-python pybuild-plugin-pyproject lintian autopkgtest shellcheck
    python3 --version
}

# Build in an unprivileged workspace. Only the controller installs packages.
profile_build() {
    local uid=1501 path=/work mask=0022 zone=UTC lang=C.UTF-8 seed=1 jobs=1
    if [[ $1 == varied ]]; then
        uid=2502 path=/independent-longer-path mask=0002 zone=Australia/Sydney
        lang=C seed=871 jobs=3
        mv /work "$path"
        ln -s "$path" /work
    fi
    useradd -m -u "$uid" "builder$uid"
    chown -R "$uid" "$path"
    chmod -R a+rX /ci
    runuser -u "builder$uid" -- env LC_ALL="$lang" TZ="$zone" PYTHONHASHSEED="$seed" \
        TMPDIR="$path/tmp" bash /ci/build.sh rebuild "$jobs" "$mask"
}

build() {
    local flags=()
    if [[ $# -gt 0 ]]; then
        cd -P /work
        umask "$2"
        mkdir "$TMPDIR"
        flags=("-j$1" "--hook-build=bash /ci/build.sh observe")
    fi
    (cd source && dpkg-checkbuilddeps && dpkg-buildpackage -S -us -uc -sa)
    mkdir output
    cp ./*.orig.tar.xz output/
    # dpkg-source otherwise adds group write bits with a cooperative umask.
    (umask 0022; dpkg-source -x ./*.dsc output/seqrun-qc)
    cd output/seqrun-qc
    dpkg-buildpackage -us -uc -sa "${flags[@]}" 2>&1 | tee /tmp/build.log
    if [[ $# -gt 0 ]]; then
        # Repacking the extracted source must preserve the original Debian layer.
        cmp ../../seqrun-qc_*.debian.tar.xz ../seqrun-qc_*.debian.tar.xz
    fi
    grep '^Testing .*/.pybuild/.*/build/seqrun_qc/cli.py$' /tmp/build.log
    grep -E '^Ran [1-9][0-9]* tests? in ' /tmp/build.log
    cd ..
    sha256sum seqrun-qc_*
}

audit() {
    for script in /ci/*.sh; do bash -n "$script"; done
    shellcheck /ci/*.sh
    python3 /ci/test_lintian_gate.py -v
    local rc=0
    lintian --pedantic --display-info --display-experimental ./*.changes \
        | tee /tmp/lintian || rc=$?
    if ((rc)); then echo "Lintian exited $rc"; return "$rc"; fi
    python3 /ci/lintian_gate.py "$1" </tmp/lintian
}

installed() {
    useradd -m tester
    local rc=0
    autopkgtest -B -u tester --no-auto-control ./*.deb ./*.dsc -- null \
        2>&1 | tee /tmp/runner || rc=$?
    echo "autopkgtest exit $rc (4 test failure, 16 testbed, 20 runner)"
    ((rc == 0))
    grep -E '^installed +PASS$' /tmp/runner
    grep -E '^Ran ([3-9]|[1-9][0-9]+) tests in ' /tmp/runner
    grep -x OK /tmp/runner
    [[ $(dpkg-query -W seqrun-qc | cut -f2) == "$(dpkg-deb -f ./*.deb Version)" ]]
    dpkg -V seqrun-qc | tee /tmp/verify
    test ! -s /tmp/verify
}

manual() {
    local page=/usr/share/man/man1/seqrun-qc.1.gz
    dpkg-deb -c ./*.deb | grep -F ".$page"
    gzip -t "$page"
    mandoc -Tlint seqrun-qc/debian/seqrun-qc.1
    mandb -q
    whatis seqrun-qc
    [[ $(man -w seqrun-qc) == "$page" ]]
    MANWIDTH=80 man --warnings seqrun-qc 2>/tmp/warnings | col -b >/tmp/page
    cat /tmp/warnings
    test ! -s /tmp/warnings
    grep -x SYNOPSIS /tmp/page
    awk '/^\.SH EXAMPLES/{f=1} f&&/^\.nf/{g=1;next} /^\.fi/{g=0} g' \
        seqrun-qc/debian/seqrun-qc.1 | sed 's/\\-/-/g' >/tmp/examples
    grep '^seqrun-qc check ' /tmp/examples
    cd /home/tester
    runuser -u tester -- bash -e /tmp/examples
    test -s run.json
}

if [[ $1 == provision ]]; then
    provision "$2"
else
    [[ "$(ls /sys/class/net)" == lo ]]
    case $1 in
        build)
            if [[ -n ${3:-} ]]; then profile_build "$3"; else build; fi ;;
        rebuild) build "$2" "$3" ;;
        audit|installed|manual) cd output; "$1" "$2" ;;
        *) exit 2 ;;
    esac
fi
