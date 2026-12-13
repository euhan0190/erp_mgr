# -*- mode: python ; coding: utf-8 -*-
# erpmgr 데스크톱 — PyInstaller onedir(창 모드). 빌드: desktop\build.ps1
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "desktop" / "run.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "erpmgr" / "static"), "erpmgr/static"),
           (str(ROOT / "erpmgr" / "catalog"), "erpmgr/catalog")],
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("erpmgr")
    + ["webview.platforms.edgechromium", "webview.platforms.winforms"],
    excludes=["tkinter", "pytest", "IPython", "matplotlib", "numpy", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="erpmgr", console=False,
          icon=str(ROOT / "desktop" / "erpmgr.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="erpmgr")
