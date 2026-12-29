# Construit dist/JuiceMaker/JuiceMaker.exe :  python installeur/preparer.py && pyinstaller installeur/JuiceMaker.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

racine = Path(SPECPATH).parent

a = Analysis(
    [str(racine / "juice.py")],
    pathex=[str(racine)],
    # Ces scripts sont exécutés par un autre Python (celui des projets) : il leur faut de vrais fichiers.
    datas=[
        (str(racine / "juicemaker/web"), "juicemaker/web"),
        (str(racine / "juicemaker/sonde.py"), "juicemaker"),
        (str(racine / "build/embarque"), "embarque"),
        (str(racine / "juicemaker/greffon"), "juicemaker/greffon"),
        (str(racine / "juicemaker/integrees"), "juicemaker/integrees"),
        (str(racine / "juicemaker/soignees"), "juicemaker/soignees"),
    ],
    binaries=collect_dynamic_libs("ctranslate2"),
    hiddenimports=["ctranslate2", "sentencepiece", "webview.platforms.edgechromium", "webview.platforms.winforms"],
    excludes=["tkinter", "PIL", "torch", "transformers", "PyQt5", "PyQt6", "PySide6"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="JuiceMaker", console=False,
    icon=str(racine / "installeur/icone.ico"),
)
COLLECT(exe, a.binaries, a.datas, name="JuiceMaker")
