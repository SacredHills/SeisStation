# PyInstaller build (one folder) for Windows, Linux and macOS.
#   pyinstaller --noconfirm installers/seisstation.spec
# On macOS run installers/macos/build_dmg.sh instead, which also makes the icon and disk image.
import re
import sys
from pathlib import Path

import obspy
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent

datas = [(str(ROOT / "assets"), "assets"), (str(ROOT / "docs"), "docs"),
         (str(ROOT / "app" / "database" / "migrations"), "app/database/migrations"),
         (str(ROOT / "LICENSE"), "."), (str(ROOT / "README.md"), "."),
         (str(ROOT / "THIRD_PARTY_NOTICES.md"), ".")]
# ObsPy needs its data files (TauP models, ...) and its entry-point metadata
datas += collect_data_files("obspy", excludes=["**/tests/**", "**/*.pyc"])
datas += copy_metadata("obspy")

hidden = collect_submodules("app")
for package in ("obspy.io.mseed", "obspy.io.sac", "obspy.taup", "obspy.core", "obspy.signal",
                "obspy.geodetics", "obspy.clients.seedlink"):
    hidden += collect_submodules(package, filter=lambda name: ".tests" not in name)
hidden += ["PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.QtMultimedia",
           "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore"]

# ObsPy finds files relative to its modules ("core/util/../.."), so that folder must exist on disk
datas += [(str(Path(obspy.__file__).parent / "core" / "util" / "version.py"), "obspy/core/util")]

# ObsPy loads its C libraries by path with ctypes, so they must be listed explicitly
OBSPY = Path(obspy.__file__).parent
binaries = [(str(path), "obspy/lib") for path in (OBSPY / "lib").iterdir()
            if path.suffix in (".so", ".pyd", ".dll")]
if not binaries:
    raise SystemExit("ObsPy native libraries were not found")

a = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pytest"],
    runtime_hooks=[str(ROOT / "installers" / "rthook_obspy.py")],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="seisstation", console=False,
    icon=str(ROOT / "assets" / "icons" / "seisstation.ico") if sys.platform == "win32" else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="seisstation", upx=False)

if sys.platform == "darwin":
    VERSION = re.search(r'__version__ = "(.*?)"', (ROOT / "app" / "__init__.py").read_text()).group(1)
    app = BUNDLE(
        coll, name="SeisStation.app", icon=str(ROOT / "build" / "seisstation.icns"),
        bundle_identifier="com.sacredhills.seisstation", version=VERSION,
        info_plist={
            "CFBundleDisplayName": "SeisStation",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "14.0",           # what the bundled Qt requires
            "NSLocalNetworkUsageDescription":
                "SeisStation receives live data from your Raspberry Shake on the local network.",
        })
