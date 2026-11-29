"""Print the crashing thread of recent macOS crash reports (used by the build workflow)."""
import json
import sys
from pathlib import Path

reports = sorted((Path.home() / "Library" / "Logs" / "DiagnosticReports").glob("*.ips"),
                 key=lambda p: p.stat().st_mtime)
if not reports:
    print("no crash reports found")
for path in reports[-int(sys.argv[1]) if len(sys.argv) > 1 else -3:]:
    try:
        body = json.loads(path.read_text(errors="replace").split("\n", 1)[1])
        images = body.get("usedImages", [])
        print(f"=== {path.name}: {body.get('exception')} {body.get('termination', {}).get('indicator', '')}")
        for index, thread in enumerate(body.get("threads", [])):
            if not thread.get("triggered"):
                continue
            print(f"thread {index} {thread.get('name') or thread.get('queue', '')}")
            for frame in thread.get("frames", [])[:45]:
                image = images[frame["imageIndex"]].get("name", "?")
                print(f"  {image:32} {frame.get('symbol', hex(frame.get('imageOffset', 0)))}")
    except (OSError, ValueError, KeyError, IndexError) as exc:
        print(f"{path.name}: unreadable ({exc})")
