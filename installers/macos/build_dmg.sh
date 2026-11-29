#!/usr/bin/env bash
# Builds SeisStation.app and a .dmg for the processor of the Mac it runs on.
#   installers/macos/build_dmg.sh        (needs: pip install -r requirements-dev.txt)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/__init__.py)"
ARCH="$(uname -m)"
OUT="$ROOT/dist/installers"

# the application icon, in Apple's format
ICONSET="$ROOT/build/seisstation.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET" "$OUT"
for size in 16 32 128 256 512; do
    sips -z $size $size assets/icons/seisstation.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    if [ $size -lt 512 ]; then
        double=$((size * 2))
        sips -z $double $double assets/icons/seisstation.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
    fi
done
iconutil -c icns "$ICONSET" -o "$ROOT/build/seisstation.icns"

pyinstaller --noconfirm installers/seisstation.spec
APP="$ROOT/dist/SeisStation.app"
codesign --verify --deep "$APP"      # PyInstaller signs it locally ("ad hoc"), without an Apple identity

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"      # drag the application onto this to install it
DMG="$OUT/SeisStation-${VERSION}-macos-${ARCH}.dmg"
# the image service on build machines is sometimes briefly busy
for attempt in 1 2 3; do
    hdiutil create -volname SeisStation -srcfolder "$STAGE" -ov -format UDZO "$DMG" && break
    [ $attempt -lt 3 ] || exit 1
    sleep 10
done
echo "Built $DMG"
