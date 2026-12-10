# PyInstaller の設定。  pyinstaller app/brainpuppet.spec  で dist/brainpuppet/ にアプリができます。
# 必要なもの: pip install . pyinstaller brainflow pyserial
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

datas = collect_data_files("brainpuppet")                     # 画面(web/)、3D モデル、three.js
datas += [("../LICENSE", "."), ("../NOTICE", ".")]                 # 配るときに必ず入れる(Apache 2.0)
binaries = []
hidden = collect_submodules("brainpuppet") + ["serial.tools.list_ports"]
try:                                                          # BrainFlow(Muse・OpenBCI 用)。なくても筋電セットとキーボードは動く
    binaries += collect_dynamic_libs("brainflow")
    datas += collect_data_files("brainflow")
    hidden += collect_submodules("brainflow")
except Exception:
    pass

a = Analysis(["brainpuppet_app.py"], pathex=[".."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "pytest", "IPython"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="brainpuppet", console=True,   # 黒い窓に状態を出す。閉じると終わる
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="brainpuppet", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="brainpuppet.app", bundle_identifier="app.brainpuppet",
                 info_plist={"NSBluetoothAlwaysUsageDescription": "Muse などの脳波計とつなぐために Bluetooth を使います"})
