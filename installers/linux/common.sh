# Shared by the Linux packaging scripts.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/app/__init__.py")"
BUNDLE="$ROOT/dist/seismograph"
OUT="$ROOT/dist/installers"
if [ ! -x "$BUNDLE/seismograph" ]; then
    echo "Run 'pyinstaller --noconfirm installers/seismograph.spec' first." >&2
    exit 1
fi
mkdir -p "$OUT"

install_desktop_files() {  # $1 = prefix/usr
    install -Dm644 "$ROOT/installers/linux/seismograph.desktop" "$1/share/applications/seismograph.desktop"
    for size in 16 32 48 64 128 256; do
        install -Dm644 "$ROOT/assets/icons/seismograph-$size.png" \
            "$1/share/icons/hicolor/${size}x${size}/apps/seismograph.png"
    done
}
