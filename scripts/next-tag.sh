#!/bin/sh
set -eu
latest=$(git tag --list --sort=version:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | tail -1)
if [ -z "$latest" ]; then
    echo v0.1.0
elif [ "$(git rev-list -1 "$latest")" = "$(git rev-parse HEAD)" ]; then
    echo "$latest"
else
    echo "${latest%.*}.$((${latest##*.} + 1))"
fi
