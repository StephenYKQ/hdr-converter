# Build: .venv-mac/bin/pyinstaller --noconfirm HDRConverter.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
root = Path(SPECPATH)
apple_gainmap_writer = root/'bin/apple_gainmap_writer'
binaries = [(str(root/'libuhdr.dylib'),'.'), (str(root/'libjpeg.62.dylib'),'.'),
            ('/opt/homebrew/bin/ffmpeg','.'), ('/opt/homebrew/bin/ffprobe','.')]
if not apple_gainmap_writer.is_file():
    raise SystemExit('Run scripts/build_apple_gainmap_writer.sh before building the app.')
binaries.append((str(apple_gainmap_writer), '.'))
a = Analysis(
    [str(root / 'gui.py')], pathex=[str(root)],
    binaries=binaries,
    datas=[(str(root/'assets'),'assets'),
           (str(root/'THIRD_PARTY_NOTICES.md'),'.'), (str(root/'NOTICE.md'),'.'),
           (str(root/'licenses'),'licenses'),
           (str(root/'libultrahdr/LICENSE'),'licenses/libultrahdr'),
           (str(root/'libultrahdr/LICENSE-APACHE'),'licenses/libultrahdr'),
           (str(root/'libultrahdr/LICENSE-MIT'),'licenses/libultrahdr')]
          + collect_data_files('tkinterdnd2'),
    hiddenimports=collect_submodules('imagecodecs') ,
    excludes=['matplotlib','scipy','pandas','IPython','pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='HDRConverter',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, argv_emulation=False, target_arch='arm64',
          codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='HDRConverter')
app = BUNDLE(coll, name='HDR Converter.app', icon=str(root/'assets/HDRConverter.icns'),
             bundle_identifier='com.stecage.hdr-converter',
             info_plist={'CFBundleDisplayName':'HDR Converter','CFBundleShortVersionString':'1.1.0',
                         'CFBundleVersion':'110','NSHighResolutionCapable':True,
                         'LSMinimumSystemVersion':'12.0',
                         'NSHumanReadableCopyright':'HDR Converter · includes open-source components; see THIRD_PARTY_NOTICES.md'})
