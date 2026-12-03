# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
root = Path(SPECPATH)
a = Analysis([str(root / 'blue_cloud.py')], pathex=[str(root)],
    binaries=[], datas=[(str(root / 'spritesheet.png'), '.'), (str(root / 'blue_cloud.ico'), '.')],
    hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='BlueCloud', debug=False,
    bootloader_ignore_signals=False, strip=False, upx=True, console=False,
    disable_windowed_traceback=False, icon=[str(root / 'blue_cloud.ico')])
