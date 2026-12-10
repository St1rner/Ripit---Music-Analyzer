# -*- mode: python ; coding: utf-8 -*-
# Cross-platform build spec for Ripit. The code lives in ../app.
#   Windows: pyinstaller packaging/Ripit.spec  -> dist/Ripit/Ripit.exe                (bundles app/bin/)
#   macOS:   packaging/build_mac.sh            -> packaging/dist_mac/Ripit.app        (bundles app/bin_mac/)
#   Linux:   packaging/build_linux.sh          -> packaging/dist_linux/Ripit/Ripit    (bundles app/bin_linux/)
# PyInstaller can't cross-compile: build each app on its own OS (the GitHub
# workflow in .github/workflows/build.yml does all three automatically).
import os
import sys
from PyInstaller.utils.hooks import collect_all

APP = os.path.abspath(os.path.join(SPECPATH, '..', 'app'))   # where the code lives

# The one version number, from app/version.py
_v = {}
exec(open(os.path.join(APP, 'version.py'), encoding='utf-8').read(), _v)
APP_VERSION = _v['__version__']
print(f"Building Ripit {APP_VERSION}")

IS_MAC = sys.platform == 'darwin'
IS_WINDOWS = os.name == 'nt'
BIN_DIR = 'bin' if IS_WINDOWS else ('bin_mac' if IS_MAC else 'bin_linux')

# Bundle the helper tools if they're present; without them the app falls back
# to ffmpeg / yt-dlp installed on the system.
_bin = os.path.join(APP, BIN_DIR)
datas = [(_bin, BIN_DIR)] if os.path.isdir(_bin) else []
if not datas:
    print(f"NOTE: app/{BIN_DIR}/ not found - building without bundled ffmpeg/yt-dlp.")
datas.append((os.path.join(APP, 'assets'), 'assets'))   # app icons (made by: python app/icon.py)
binaries = []
hiddenimports = ['darkdetect']
tmp_ret = collect_all('sv_ttk')   # Sun Valley theme: its .tcl files and button images
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    [os.path.join(APP, 'ripit.py')],
    pathex=[APP],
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

# Windows: version shown in the .exe's Properties > Details
WIN_VERSION_INFO = None
if IS_WINDOWS:
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct,
        VarFileInfo, VarStruct)
    _nums = tuple(int(x) for x in (APP_VERSION.split('.') + ['0'] * 4)[:4])
    WIN_VERSION_INFO = VSVersionInfo(
        ffi=FixedFileInfo(filevers=_nums, prodvers=_nums),
        kids=[StringFileInfo([StringTable('040904B0', [
                  StringStruct('ProductName', 'Ripit'),
                  StringStruct('FileDescription', 'Ripit - AIFF ripper and tagger'),
                  StringStruct('FileVersion', APP_VERSION),
                  StringStruct('ProductVersion', APP_VERSION),
                  StringStruct('OriginalFilename', 'Ripit.exe')])]),
              VarFileInfo([VarStruct('Translation', [1033, 1200])])])

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Ripit',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=not IS_MAC,          # UPX breaks macOS code signatures
    console=False,
    icon=os.path.join(APP, 'assets', 'ripit.ico') if IS_WINDOWS else None,
    version=WIN_VERSION_INFO,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,        # native arch of the Mac you build on (arm64 or x86_64)
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=not IS_MAC,
    upx_exclude=[],
    name='Ripit',
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name='Ripit.app',
        icon=os.path.join(APP, 'assets', 'ripit.icns'),
        bundle_identifier='com.dak.ripit',
        info_plist={
            'CFBundleName': 'Ripit',
            'CFBundleDisplayName': 'Ripit',
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'NSHighResolutionCapable': True,
            'NSRequiresAquaSystemAppearance': False,
        },
    )
