"""Rassemble dans build/embarque ce que le Setup livre avec Juice Maker : uv et les modèles de traduction.

Lancer avant PyInstaller :  python installeur/preparer.py
"""

import os
import shutil
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
os.environ["JUICE_RACINE"] = str(RACINE / "build/preparation")  # rien n'est écrit ailleurs
sys.path.insert(0, str(RACINE))
from juicemaker import outils, traduction  # noqa: E402

EMBARQUE = RACINE / "build/embarque"
EMBARQUE.mkdir(parents=True, exist_ok=True)
shutil.copy2(outils.uv(), EMBARQUE)
traduction.telecharger_modeles(EMBARQUE / "traduction")
