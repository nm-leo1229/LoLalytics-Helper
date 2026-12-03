# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['lobby_manager.py'],
    pathex=[],
    binaries=[],
    datas=[('data', 'data'), ('champion_aliases.json', '.'), ('ignored_champions.json', '.'), ('ap_champions.json', '.'), ('credits.json', '.'), ('assets', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['scraper'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='LoLalyticsHelper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
