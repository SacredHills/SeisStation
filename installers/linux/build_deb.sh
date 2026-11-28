#!/usr/bin/env bash
# Builds a .deb containing the self-contained application in /opt/seisstation.
source "$(dirname "$0")/common.sh"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
chmod 755 "$STAGE"
mkdir -p "$STAGE/opt" "$STAGE/usr/bin" "$STAGE/DEBIAN"
cp -a "$BUNDLE" "$STAGE/opt/seisstation"
ln -s /opt/seisstation/seisstation "$STAGE/usr/bin/seisstation"
install_desktop_files "$STAGE/usr"
SIZE="$(du -sk "$STAGE/opt" | cut -f1)"
cat > "$STAGE/DEBIAN/control" <<CONTROL
Package: seisstation
Version: $VERSION
Section: science
Priority: optional
Architecture: amd64
Installed-Size: $SIZE
Depends: libc6 (>= 2.35), libegl1, libgl1, libopengl0, libfontconfig1, libfreetype6, libdbus-1-3, libglib2.0-0 | libglib2.0-0t64, libnss3, libnspr4, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1, libx11-xcb1, libxcomposite1, libxdamage1, libxrandr2, libxtst6, libxkbfile1, libasound2 | libasound2t64, libpulse0
Conflicts: seismograph
Replaces: seismograph
Maintainer: SacredHills <noreply@users.noreply.github.com>
Homepage: https://github.com/SacredHills/SEISMORA
Description: Digital and mechanical drum seismograph for Raspberry Shake
 Live waveforms, spectrograms, a 3D drum recorder, event detection,
 recording, SAC export and USGS earthquake information.
CONTROL
# zstd compresses several times faster than the default xz (needs Debian 12 / Ubuntu 22.04 or newer)
dpkg-deb --root-owner-group -Zzstd -z3 --build "$STAGE" "$OUT/seisstation_${VERSION}_amd64.deb"
