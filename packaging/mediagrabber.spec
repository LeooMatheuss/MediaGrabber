# -*- mode: python ; coding: utf-8 -*-
# Receita do PyInstaller para gerar um pacote distribuível (pasta única) do MediaGrabber.
# Uso (dentro do venv):  pip install pyinstaller && pyinstaller packaging/mediagrabber.spec
# Resultado: dist/MediaGrabber/MediaGrabber  (FFmpeg e um runtime JS continuam sendo do sistema).
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = collect_submodules("yt_dlp") + collect_submodules("yt_dlp_ejs")
datas = collect_data_files("yt_dlp") + collect_data_files("yt_dlp_ejs") + collect_data_files("certifi")

a = Analysis(
    ["../mediagrabber/__main__.py"],
    pathex=[".."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtQuick",
              "PySide6.QtQml", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MediaGrabber", console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MediaGrabber")
