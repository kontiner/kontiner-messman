#!/bin/sh
set -eu

die() { echo "Messman: $*" >&2; exit 1; }
download() {
    curl -q -fsSL --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 3 "$@"
}

main() {
    version=${MESSMAN_VERSION:-latest}
    releases=${MESSMAN_RELEASES_URL:-https://github.com/savana-id/kontiner-messman/releases}
    releases=${releases%/}
    target=setup
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --version) [ "$#" -ge 2 ] || die "missing version"; version=$2; shift 2 ;;
            --install-only) target=install; shift ;;
            --help|-h) echo "Usage: install.sh [--version latest|vX.Y.Z] [--install-only]"; return ;;
            *) die "unknown argument $1" ;;
        esac
    done
    for tool in curl make tar sha256sum install; do
        command -v "$tool" >/dev/null || die "missing $tool"
    done
    /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3,10))' || die "Python 3.10+ required"
    if [ -z "${DESTDIR:-}" ]; then
        [ "$(id -u)" = 0 ] || die "run with sudo sh"
        if [ "$target" = setup ]; then
            [ -d /run/systemd/system ] || die "systemd must be running"
        fi
    fi
    if [ "$version" = latest ]; then
        url=$(download -o /dev/null -w '%{url_effective}' "$releases/latest")
        version=${url##*/}
    fi
    case "$version" in *[!v0-9.]*|'') die "invalid release version" ;; esac
    echo "$version" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' || die "invalid release version"
    base="$releases/download/$version"
    archive="kontiner-messman-$version.tar.gz"
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    echo "Installing Kontiner Messman $version"
    download -o "$work/$archive" "$base/$archive"
    download -o "$work/SHA256SUMS" "$base/SHA256SUMS"
    (
        cd "$work"
        awk -v file="$archive" '$2 == file {print $1 "  " file}' SHA256SUMS | sha256sum -c -
        tar -xzf "$archive" --no-same-owner
        make "$target"
    )
}

main "$@"
