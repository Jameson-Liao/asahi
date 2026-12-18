# -*- mode: python ; coding: utf-8 -*-

import glob
import os
import sys
import nidaqmx
import subprocess
from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all

subprocess.run([sys.executable, "src/libs/gen_version.py"])

datas = []
datas += copy_metadata('nidaqmx')

# yaml
for f in glob.glob('src/**/*.yaml', recursive=True):
    print("YAML included:", f, os.path.dirname(f))
    datas.append((f, os.path.dirname(f)))

for ext in ['png', 'PNG', 'jpg', 'JPG', 'ico', 'ICO', 'gif', 'GIF', 'svg', 'SVG', 'jpeg']:
    for f in glob.glob(f'src/ui/**/*.{ext}', recursive=True):
        print(os.path.dirname(f))
        print("STATIC included:", f, os.path.dirname(f))
        datas.append((f, os.path.dirname(f)))

for distinfo in glob.glob('C:/Python3/Lib/site-packages/nidaqmx-*.dist-info/*'):
    distinfo_dir = os.path.basename(os.path.dirname(distinfo))
    datas.append((distinfo, distinfo_dir))

datas.append((os.path.dirname(nidaqmx.__file__), 'nidaqmx'))
datas.append(('src/config/version.ini', 'src/config'))

print(datas)

block_cipher = None

hiddenimports = [
    'src.steps.test_steps',
    'nidaqmx',
    'src.steps.charger_test_steps',
    'getmac',
    'uuid',
    'src.libs.gen_version',
    'src.steps.holder_test_steps',
    'src.steps.eagle_mono_mt3b_steps',
    'src.steps.ble_steps',
    'src.steps.cts_steps',
    'src.steps.event_check_steps',
    'src.steps.holder_led_steps',
    'src.steps.rd_debug_steps',
    'src.steps.eagle_mono_mt1_steps',
    'src.steps.eagle_mono_mt7rf_steps',
    'src.steps.wifi_bt_mp_steps_v2',
    'src.libs.connection',

]

binaries = [
    ('src/lic/license_check.cp314-win_amd64.pyd', 'src/lic'),
    ('src/lic/license.bin', 'src/lic'),
    ('src/ui/cell_widget.cp312-win_amd64.pyd', 'src/ui'),
    ('src/ui/ask_question.cp312-win_amd64.pyd', 'src/ui'),
    ('src/steps/stimulus_steps.cp312-win_amd64.pyd', 'src/steps'),
    ('src/libs/chip/rtl8722f/source/RtlBluetoothMP.dll', 'src/libs/chip/rtl8722f/source')
]

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tensorflow',
        'tensorflow_cpu',
        'keras',
        'jax',
        'jaxlib',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='MTapp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    icon='src/ui/static/utp_icon.ico',
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None
)

coll = COLLECT(
    exe, a.binaries, a.zipfiles, a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='main'
)