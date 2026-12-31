#!/bin/sh
set -eu
version=${1:?expected vX.Y.Z}
printf '%s\n' "$version" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' || exit 1
mkdir -p dist
archive="kontiner-messman-$version.tar.gz"
tar -czf "dist/$archive" Makefile README.md LICENSE disk_guard.py test_disk_guard.py \
    disk-guard.conf disk-guard.service disk-guard.timer
cp install.sh dist/
(cd dist && sha256sum "$archive" install.sh > SHA256SUMS)
