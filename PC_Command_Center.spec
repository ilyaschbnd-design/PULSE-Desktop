# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)
datas = []
binaries = []
hiddenimports = []
for package in ("webview", "clr_loader", "pythonnet", "pystray", "PIL", "bottle", "proxy_tools"):
    package_data, package_bins, package_hidden = collect_all(package)
    datas += package_data
    binaries += package_bins
    hiddenimports += package_hidden
for source, target in (("templates", "templates"), ("static", "static"), ("assets", "assets")):
    datas.append((str(ROOT / source), target))
for filename in ("apps.json", "manifest.json", "service-worker.js", "VERSION.txt"):
    datas.append((str(ROOT / filename), "."))

a = Analysis(
    [str(ROOT / "desktop.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="PULSE",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, icon=str(ROOT / "assets" / "PulseCDC.ico"),
    disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name="PULSE")
