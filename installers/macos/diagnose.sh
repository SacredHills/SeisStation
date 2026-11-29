#!/usr/bin/env bash
# After a failed launch on a build machine: show why, and which parts of the interface are involved.
set -u
cd "$(dirname "$0")/../.."
sleep 20                                     # macOS writes crash reports a moment later
python tools/mac_crash_report.py
try() {     # name, map renderer, drum renderer, command...
    local name=$1 map=$2 drum=$3; shift 3
    local home="${RUNNER_TEMP:-/tmp}/diag-$name"
    python -c "import sys; from pathlib import Path; from app.app_controller import AppController
c = AppController(Path(sys.argv[1])); c.settings.set('map', renderer=sys.argv[2])
c.settings.set('drum', renderer=sys.argv[3]); c.shutdown()" "$home" "$map" "$drum"
    "$@" --simulate --home "$home" >"$home.out" 2>&1 &
    local pid=$!
    sleep 40
    if kill -0 $pid 2>/dev/null; then echo "RESULT $name: still running"; kill $pid; else
        echo "RESULT $name: exited"; tail -n 25 "$home.out"; fi
    wait $pid 2>/dev/null
}
program=/Applications/SeisStation.app/Contents/MacOS/seisstation
try basic-map-2d basic 2d "$program"
try web-map-2d maplibre 2d "$program"
try basic-map-3d basic auto "$program"
try source-default maplibre auto python -m app.main
sleep 20
python tools/mac_crash_report.py 2
