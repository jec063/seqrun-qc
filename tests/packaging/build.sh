#!/bin/bash
# Only invoked by ci.sh in a disposable builder.
set -euo pipefail
[[ -f /.dockerenv && $0 == /ci/build.sh && -f /ci-job ]]
cd /work
export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive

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
        apt-utils man-db mandoc shellcheck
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

build() {
    (cd source && dpkg-checkbuilddeps && dpkg-buildpackage -S -us -uc -sa)
    mkdir output
    cp ./*.orig.tar.xz output/
    dpkg-source -x ./*.dsc output/seqrun-qc
    cd output/seqrun-qc
    dpkg-buildpackage -us -uc -sa 2>&1 | tee /tmp/build.log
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
        build) build ;;
        audit|installed|manual) cd output; "$1" "$2" ;;
        *) exit 2 ;;
    esac
fi
