#!/bin/bash
set -euo pipefail
image=${1:?base image}
id=$(docker run -d "$image" sleep infinity)
trap 'docker rm -f "$id" >/dev/null' EXIT
docker cp /etc/ssl/certs/ca-certificates.crt "$id":/tmp/ca.pem
docker exec "$id" sh -exc '
sed -i "s|http://|https://|g" /etc/apt/sources.list.d/*.sources
mv /etc/apt/apt.conf.d/docker-clean /tmp/
apt-get -o Acquire::https::CaInfo=/tmp/ca.pem update --error-on=any
apt-get -o Acquire::https::CaInfo=/tmp/ca.pem --download-only --no-install-recommends -y install python3
rm /tmp/ca.pem'
docker commit "$id" "${2:-qc-ready:${image#*:}}"
