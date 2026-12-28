"""IA gratuite sur l'ordinateur, pour les projets qui réclament une clé OpenAI ou Anthropic.

llama-server (llama.cpp) parle le même langage que ces deux services. On télécharge une fois un
modèle ouvert, partagé par toutes les apps, puis on dirige les projets vers lui.
Les versions et leurs empreintes sont fixées ici : ce qui est installé est ce qui a été testé.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import outils
from .outils import DONNEES, EXE, WINDOWS, ErreurJuice

DOSSIER = DONNEES / "ia"
VERSION = "b13751"
MOTEURS = {
    ("windows", "x64"): ("win-vulkan-x64.zip", "f34d777f0580c6553a7d36689059e48eca683378660fa3c3f533f607824ce004"),
    ("windows", "arm64"): ("win-vulkan-arm64.zip", "c2b9ce6fb1d1b18dad082deb0f8617ece0c8deb1ff8c607974c8479679dbbcf2"),
    ("linux", "x64"): ("ubuntu-x64.tar.gz", "f740b64cefd0de80e83fb9075fad7be447b48fa2e68417ea1158219d8cb97f2c"),
    ("darwin", "arm64"): ("macos-arm64.tar.gz", "2a02258c145384f428207ac4b315861250a4b798a005188d2a7f48309a881b41"),
}
MODELE = "Qwen3.5-4B-Q4_K_M.gguf"
MODELE_URL = ("https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/"
              "e87f176479d0855a907a41277aca2f8ee7a09523/" + MODELE)
MODELE_EMPREINTE = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"
MODELE_TAILLE = 2740937888
INACTIVITE = 300  # secondes sans app d'IA ouverte avant de libérer la mémoire

SERVICES = {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"}


class IALocale:
    def __init__(self):
        self.verrou = threading.Lock()
        self.processus: subprocess.Popen | None = None
        self.port = 0
        self.derniere_utilisation = 0.0

    # ---------------------------------------------------------------- installation

    @property
    def moteur(self) -> Path:
        return DOSSIER / VERSION / f"llama-server{EXE}"

    def installee(self) -> bool:
        return self.moteur.exists() and (DOSSIER / MODELE).exists()

    def installer(self, progres) -> None:
        """progres(part) est appelé avec la part téléchargée, de 0 à 1. Il peut lever pour annuler."""
        with self.verrou:
            DOSSIER.mkdir(parents=True, exist_ok=True)
            if not self.moteur.exists():
                self._installer_moteur()
            if not (DOSSIER / MODELE).exists():
                self._telecharger_modele(progres)

    def _installer_moteur(self) -> None:
        systeme = "windows" if WINDOWS else "darwin" if sys.platform == "darwin" else "linux"
        choix = MOTEURS.get((systeme, outils._architecture()))
        if not choix:
            raise ErreurJuice("L'IA locale n'existe pas pour ce type d'ordinateur.")
        nom = f"llama-{VERSION}-bin-{choix[0]}"
        contenu = outils.telecharger(f"https://github.com/ggml-org/llama.cpp/releases/download/{VERSION}/{nom}")
        outils.verifier_empreinte(contenu, choix[1], nom)
        provisoire = DOSSIER / "moteur-provisoire"
        outils.supprimer_dossier(provisoire)
        provisoire.mkdir()
        if nom.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
                archive.extractall(provisoire)
        else:
            with tarfile.open(fileobj=io.BytesIO(contenu)) as archive:
                archive.extractall(provisoire, filter="data")
        trouve = next(provisoire.rglob(f"llama-server{EXE}"), None)
        if not trouve:
            raise ErreurJuice("Le moteur d'IA téléchargé est incomplet.")
        outils.supprimer_dossier(self.moteur.parent)
        shutil.move(str(trouve.parent), self.moteur.parent)
        outils.supprimer_dossier(provisoire)
        if WINDOWS and not (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/msvcp140.dll").exists():
            # PC sans Visual C++ : on reprend les DLL déjà installées à côté de Python.
            for motif in ("msvcp140*.dll", "vcruntime140*.dll"):
                for dll in (outils.OUTILS / "python").glob(f"*/{motif}"):
                    shutil.copy2(dll, self.moteur.parent / dll.name)

    def _telecharger_modele(self, progres) -> None:
        """Téléchargement repris là où il s'était arrêté : le fichier fait près de 3 Go."""
        partiel = DOSSIER / (MODELE + ".partiel")
        reste = MODELE_TAILLE - (partiel.stat().st_size if partiel.exists() else 0)
        if shutil.disk_usage(DOSSIER).free < reste + 500_000_000:
            raise ErreurJuice("Il faut environ 3,5 Go de libre sur le disque pour installer l'IA de ce projet.")
        essais = 0
        while (deja := partiel.stat().st_size if partiel.exists() else 0) < MODELE_TAILLE:
            requete = urllib.request.Request(
                MODELE_URL, headers={"User-Agent": "juice-maker", "Range": f"bytes={deja}-"})
            try:
                with urllib.request.urlopen(requete, timeout=60) as reponse:
                    mode = "ab" if reponse.status == 206 else "wb"
                    deja = deja if mode == "ab" else 0
                    with open(partiel, mode) as f:
                        while bloc := reponse.read(1 << 20):
                            f.write(bloc)
                            deja += len(bloc)
                            essais = 0
                            progres(deja / MODELE_TAILLE)
            except OSError as erreur:
                essais += 1
                if essais >= 5:
                    raise ErreurJuice("Le téléchargement de l'IA a été interrompu. Vérifie ta connexion et "
                                      "réessaie : il reprendra où il s'est arrêté.") from erreur
                time.sleep(2 * essais)
        empreinte = hashlib.sha256()
        with open(partiel, "rb") as f:
            while bloc := f.read(1 << 22):
                empreinte.update(bloc)
        if empreinte.hexdigest() != MODELE_EMPREINTE:
            partiel.unlink()
            raise ErreurJuice("Le modèle d'IA téléchargé est abîmé. Réessaie.")
        os.replace(partiel, DOSSIER / MODELE)

    # ---------------------------------------------------------------- fonctionnement

    def demarrer(self) -> str:
        """Démarre le serveur si besoin et renvoie son adresse une fois le modèle chargé."""
        with self.verrou:
            self.derniere_utilisation = time.time()
            if not self.installee():
                raise ErreurJuice("L'IA locale n'est pas installée. Réinstalle l'app depuis le menu Plus.")
            if self.processus is None or self.processus.poll() is not None:
                self.port = outils.port_libre()
                journal = open(DOSSIER / "journal.txt", "wb")
                self.processus = outils.demarrer(
                    [str(self.moteur), "-m", str(DOSSIER / MODELE), "--host", "127.0.0.1",
                     "--port", str(self.port), "-c", "16384", "-np", "1", "--jinja",
                     "--reasoning-budget", "0"],
                    cwd=self.moteur.parent, env=outils.env_de_base(), stdin=subprocess.DEVNULL,
                    stdout=journal, stderr=subprocess.STDOUT)
                journal.close()
            adresse = f"http://127.0.0.1:{self.port}"
            sans_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            limite = time.time() + 120
            while time.time() < limite:
                if self.processus.poll() is not None:
                    raise ErreurJuice("L'IA locale n'a pas pu démarrer. Elle demande environ 4 Go de mémoire libre.")
                try:
                    with sans_proxy.open(adresse + "/health", timeout=3) as reponse:
                        if reponse.status == 200:
                            return adresse
                except OSError:
                    time.sleep(0.4)
            raise ErreurJuice("L'IA locale met trop de temps à démarrer sur cet ordinateur.")

    def arreter(self) -> None:
        if self.processus is not None:
            outils.tuer(self.processus)
            self.processus = None

    def surveiller(self, utilisee) -> None:
        """Libère la mémoire quand plus aucune app ne s'en sert."""
        while True:
            time.sleep(20)
            if utilisee():
                self.derniere_utilisation = time.time()
            elif self.processus and time.time() - self.derniere_utilisation > INACTIVITE:
                with self.verrou:
                    self.arreter()

    @staticmethod
    def variables(adresse: str) -> dict[str, str]:
        """Réglages reconnus par les clients officiels (Python et JavaScript)."""
        return dict(
            JUICE_IA=adresse, OPENAI_API_KEY="juice-maker", OPENAI_BASE_URL=adresse + "/v1",
            OPENAI_API_BASE=adresse + "/v1", ANTHROPIC_API_KEY="juice-maker", ANTHROPIC_BASE_URL=adresse,
            NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")


ia = IALocale()
