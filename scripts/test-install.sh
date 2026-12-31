#!/bin/sh
set -eu
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export DESTDIR="$work/root" PATH="$work:$PATH" ASSETS="$work/assets"
mkdir "$ASSETS"
cp dist/* "$ASSETS/"
cat > "$work/curl" <<'MOCK'
#!/bin/sh
set -eu
while [ "$1" != -o ]; do shift; done
case "$2" in
    /dev/null) echo https://github.com/savana-id/kontiner-messman/releases/tag/v0.1.0 ;;
    *) cp "$ASSETS/${3##*/}" "$2" ;;
esac
MOCK
chmod +x "$work/curl"
sh dist/install.sh
test -x "$DESTDIR/usr/local/sbin/disk-guard"
test -f "$DESTDIR/etc/systemd/system/disk-guard.timer"
echo START_PERCENT=90 >> "$DESTDIR/etc/disk-guard.conf"
sh dist/install.sh --version v0.1.0 --install-only
grep -qx START_PERCENT=90 "$DESTDIR/etc/disk-guard.conf"
printf 'corrupt' >> "$ASSETS/kontiner-messman-v0.1.0.tar.gz"
export DESTDIR="$work/rejected"
if sh dist/install.sh --version v0.1.0; then exit 1; fi
test ! -e "$DESTDIR"
