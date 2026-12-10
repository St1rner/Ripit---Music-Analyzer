# -*- mode: python ; coding: utf-8 -*-
# Cross-platform build spec for Ripit.
#   Windows: pyinstaller Ripit.spec   -> dist/Ripit/Ripit.exe     (bundles bin/)
#   macOS:   ./build_mac.sh           -> dist_mac/Ripit.app       (bundles bin_mac/)
#   Linux:   ./build_linux.sh         -> dist_linux/Ripit/Ripit   (bundles bin_linux/)
# PyInstaller can't cross-compile: build each app on its own OS (the GitHub
# workflow in .github/workflows/build.yml does all three automatically).
import os
import sys
from PyInstaller.utils.hooks import collect_all

# The one version number, from version.py
_v = {}
exec(open(os.path.join(SPECPATH, 'version.py'), encoding='utf-8').read(), _v)
APP_VERSION = _v['__version__']
print(f"Building Ripit {APP_VERSION}")

IS_MAC = sys.platform == 'darwin'
IS_WINDOWS = os.name == 'nt'
BIN_DIR = 'bin' if IS_WINDOWS else ('bin_mac' if IS_MAC else 'bin_linux')

# Bundle the helper tools if they're present; without them the app falls back
# to ffmpeg / yt-dlp installed on the system.
datas = [(BIN_DIR, BIN_DIR)] if os.path.isdir(BIN_DIR) else []
if not datas:
    print(f"NOTE: {BIN_DIR}/ not found - building without bundled ffmpeg/yt-dlp.")
datas.append(('assets', 'assets'))   # app icons (made by: python icon.py)
binaries = []
hiddenimports = ['PIL._tkinter_finder', 'PIL.ImageTk']   # needed for the header logo (CTkImage)
tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['ripit.py'],
    pathex=[],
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
    icon='assets/ripit.ico' if IS_WINDOWS else None,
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
        icon='assets/ripit.icns',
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
