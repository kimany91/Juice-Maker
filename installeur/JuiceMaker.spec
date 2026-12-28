# Construit dist/JuiceMaker/JuiceMaker.exe :  pyinstaller installeur/JuiceMaker.spec
from pathlib import Path

racine = Path(SPECPATH).parent

a = Analysis(
    [str(racine / "juice.py")],
    pathex=[str(racine)],
    # Ces scripts sont exécutés par un autre Python (celui des projets ou du traducteur) : il leur faut de vrais fichiers.
    datas=[
        (str(racine / "juicemaker/web"), "juicemaker/web"),
        (str(racine / "juicemaker/sonde.py"), "juicemaker"),
        (str(racine / "juicemaker/traducteur_service.py"), "juicemaker"),
        (str(racine / "juicemaker/greffon"), "juicemaker/greffon"),
    ],
    hiddenimports=["webview.platforms.edgechromium", "webview.platforms.winforms"],
    excludes=["tkinter", "numpy", "PIL", "PyQt5", "PyQt6", "PySide6"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="JuiceMaker", console=False,
    icon=str(racine / "installeur/icone.ico"),
)
COLLECT(exe, a.binaries, a.datas, name="JuiceMaker")
