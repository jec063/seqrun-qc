#!/bin/bash
set -euxo pipefail
[[ -f /.dockerenv && $$ == 1 && $0 == /input/inside.sh ]]
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
cat /etc/os-release
# Retain package documentation even under Debian slim defaults.
printf "%s\n" "path-include /usr/share/doc/seqrun-qc/*" \
    "path-include /usr/share/man/man1/seqrun-qc.1.gz" > /etc/dpkg/dpkg.cfg.d/zzseqtest
dpkg --print-architecture
dpkg-query -W dpkg apt
test ! -e /usr/bin/python3
test -z "${PYTHONPATH:-}"
if command -v seqrun-qc || dpkg-query -s seqrun-qc; then exit 1; fi
mkdir /work
chown nobody /work
cd /work
user() { runuser -u nobody -- env -i HOME=/work PATH=/usr/bin:/bin "$@"; }
health() {
    apt-get check
    dpkg --audit | tee /tmp/audit
    test ! -s /tmp/audit
    user python3 -I -c 'import json, ssl, sys; print(sys.version)'
}
manifest() {
    find reports -type f -printf '%p %U %G %m\n' | sort
    find reports -type f -print0 | sort -z | xargs -0 sha256sum
}
preserved() {
    manifest > /tmp/now
    cat /tmp/now
    cmp /tmp/before /tmp/now
}
installed() {
    dpkg-query -s seqrun-qc
    test "$(dpkg-query -W -f=' ${Status} ${Version}' seqrun-qc)" = " install ok installed $1"
    test "$(dpkg-query -W -f='${Depends}' seqrun-qc)" = 'python3:any (>= 3.10)'
    dpkg -S /usr/bin/seqrun-qc | grep '^seqrun-qc: '
    gzip -t /usr/share/man/man1/seqrun-qc.1.gz
    test -f /usr/share/doc/seqrun-qc/changelog.Debian.gz
    dpkg -L seqrun-qc | sort > /tmp/list
    xargs stat -c '%n %U:%G %a' </tmp/list
    dpkg -V seqrun-qc | tee /tmp/verify
    test ! -s /tmp/verify
    if test -e /tmp/original; then
        cmp /tmp/original /tmp/list
        preserved
        user python3 -I /input/verify.py read
        preserved
    else
        cp /tmp/list /tmp/original
        user python3 -I /input/verify.py create
        manifest | tee /tmp/before
    fi
    health
}
absent() {
    dpkg-query -s seqrun-qc || true
    if command -v seqrun-qc; then exit 1; fi
    user python3 -I -c 'import importlib.util; assert importlib.util.find_spec("seqrun_qc") is None'
    find /usr/bin /usr/lib/python3 /usr/share/doc /usr/share/man /etc /var/lib \
        -iname '*seqrun[-_]qc*' -print | tee /tmp/remains
    test ! -s /tmp/remains
    preserved
    health
}
install_deb() { apt-get -y --no-install-recommends install "/input/$1.deb"; }
case "$1" in
upgrade)
    install_deb old
    installed "$2~test1"
    install_deb current
    grep -F "upgrade seqrun-qc:all $2~test1 $2" /var/log/dpkg.log
    installed "$2"
    for i in 1 2; do
        echo "Reinstall attempt $i"
        apt-get -y install --reinstall /input/current.deb
        installed "$2"
    done
    ;;
remove|purge)
    install_deb current
    installed "$2"
    if [[ $1 == remove ]]; then
        apt-get -y remove seqrun-qc
        absent
        # A local package without conffiles disappears from apt after remove.
        dpkg --purge seqrun-qc
    else
        apt-get -y purge seqrun-qc
    fi
    absent
    if dpkg-query -s seqrun-qc; then exit 1; fi
    if [[ $1 == purge ]]; then
        install_deb current
        installed "$2"
        printf 'damage' >>reports/before.csv
        if preserved; then exit 1; fi
        echo 'PASS detected disposable report corruption'
    fi
    ;;
*) exit 1 ;;
esac
