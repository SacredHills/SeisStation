#!/usr/bin/env bash
# Builds an AppImage. Needs appimagetool (set APPIMAGETOOL to its path).
source "$(dirname "$0")/common.sh"
TOOL="${APPIMAGETOOL:-appimagetool}"
command -v "$TOOL" >/dev/null || { echo "appimagetool not found: see docs/INSTALLATION.md" >&2; exit 1; }
APPDIR="$(mktemp -d)/SeisStation.AppDir"
trap 'rm -rf "$(dirname "$APPDIR")"' EXIT
mkdir -p "$APPDIR/usr/lib"
cp -a "$BUNDLE" "$APPDIR/usr/lib/seisstation"
install_desktop_files "$APPDIR/usr"
cp "$ROOT/installers/linux/seisstation.desktop" "$APPDIR/seisstation.desktop"
cp "$ROOT/assets/icons/seisstation-256.png" "$APPDIR/seisstation.png"
cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/seisstation/seisstation" "$@"
RUN
chmod +x "$APPDIR/AppRun"
ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" "$OUT/SeisStation-${VERSION}-x86_64.AppImage"
