"""Juice Maker se met à jour tout seul.

Le nouveau Setup est téléchargé en silence depuis les « Releases » du dépôt et contrôlé. Il s'installe à l'ouverture
suivante, ou quand on clique sur « Mettre à jour » : jamais pendant qu'on se sert d'une app.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import __version__, outils
from .outils import INSTALLE, WINDOWS

SOURCE = os.environ.get("JUICE_MISES_A_JOUR") or "https://github.com/kimany91/Juice-Maker/releases"  # remplacée dans les tests
DOSSIER = outils.DONNEES / "mise-a-jour"
SETUP = "JuiceMaker-Setup.exe"
TOUTES_LES = 3 * 3600


def nombres(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


class MiseAJour:
    def __init__(self):
        self.verrou = threading.Lock()
        self.etape = ""
        self.demandee = False  # on a cliqué sur « Mettre à jour » : le Setup se lance à la fermeture

    @staticmethod
    def fiche() -> dict:
        """La mise à jour déjà téléchargée, ou {} : version, sha256, essayee."""
        try:
            fiche = json.loads((DOSSIER / "prete.json").read_text(encoding="utf-8"))
            neuve = nombres(fiche["version"]) > nombres(__version__)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}
        return fiche if neuve and (DOSSIER / SETUP).exists() else {}

    def etat(self) -> dict:
        return dict(version=self.fiche().get("version", ""), etape=self.etape)

    # ---------------------------------------------------------------- téléchargement

    def surveiller(self) -> None:
        """Regarde au démarrage, puis de temps en temps. Sans internet, on n'en parle pas : ce sera pour plus tard."""
        if not (INSTALLE and WINDOWS):
            return
        if DOSSIER.exists() and not self.fiche():
            outils.supprimer_dossier(DOSSIER)  # le Setup de la version qui tourne maintenant
        while True:
            try:
                self.verifier()
            except Exception as erreur:  # noqa: BLE001 - une mise à jour manquée ne doit rien casser
                print("Mise à jour :", erreur, flush=True)
            time.sleep(TOUTES_LES)

    def verifier(self) -> bool:
        """Télécharge la dernière version si elle est plus récente. Vrai si une mise à jour est prête."""
        with self.verrou:
            derniere = json.loads(outils.telecharger(f"{SOURCE}/latest/download/version.json"))
            version, empreinte = str(derniere["version"]), str(derniere["sha256"]).lower()
            if not re.fullmatch(r"\d+(\.\d+){1,3}", version) or not re.fullmatch(r"[0-9a-f]{64}", empreinte):
                raise outils.ErreurJuice("la fiche de la dernière version est illisible.")
            if nombres(version) <= nombres(__version__):
                return False
            if self.fiche().get("version") == version:
                return True
            self.etape = "telechargement"
            try:
                DOSSIER.mkdir(parents=True, exist_ok=True)
                (DOSSIER / "prete.json").unlink(missing_ok=True)
                outils.telecharger_fichier(f"{SOURCE}/download/v{version}/{SETUP}", DOSSIER / SETUP, maximum=2 << 30)
                if self.empreinte() != empreinte:
                    (DOSSIER / SETUP).unlink()
                    raise outils.ErreurJuice("le Setup téléchargé est abîmé.")
                outils.ecrire_json(DOSSIER / "prete.json", dict(version=version, sha256=empreinte, essayee=False))
            finally:
                self.etape = ""
            return True

    @staticmethod
    def empreinte() -> str:
        with open(DOSSIER / SETUP, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    # ---------------------------------------------------------------- installation

    def a_l_ouverture(self) -> bool:
        """Installe ce qui attendait. Une seule tentative : si le Setup échoue, Juice Maker doit s'ouvrir quand même."""
        fiche = self.fiche()
        return bool(fiche) and not fiche.get("essayee") and self.installer()

    def installer(self) -> bool:
        """Lance le Setup, qui attend la fin de Juice Maker, le remplace et le rouvre. Il faut quitter juste après."""
        fiche = self.fiche()
        try:
            if not fiche or self.empreinte() != fiche["sha256"]:
                outils.supprimer_dossier(DOSSIER)
                return False
            outils.ecrire_json(DOSSIER / "prete.json", dict(fiche, essayee=True))
            # Le Juice Maker rouvert par le Setup hérite de ces variables : seulement celles du départ, nettoyées.
            env = {c: v for c, v in outils.env_de_base().items() if c in os.environ}
            subprocess.Popen([str(DOSSIER / SETUP), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/OUVRIR", f"/APRES={os.getpid()}",
                              f"/LOG={DOSSIER / 'setup.log'}"], env=env, cwd=Path.home(), close_fds=True)
            return True
        except OSError as erreur:  # bloqué par l'antivirus ou par Windows
            print("Mise à jour :", erreur, flush=True)
            return False


mise_a_jour = MiseAJour()
