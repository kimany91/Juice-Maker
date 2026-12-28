"""Traduction anglais/français sur l'ordinateur : gratuite, sans compte, rien n'est envoyé en ligne.

Moteur CTranslate2 et modèles OPUS-MT (université d'Helsinki, licence Apache 2.0), livrés dans le Setup
(voir installeur/preparer.py) ou, en développement, téléchargés à la première utilisation. Les traductions sont gardées en mémoire et sur le disque.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import outils
from .outils import DONNEES, EMBARQUE, EXE, WINDOWS, ErreurJuice

DOSSIER = DONNEES / "traduction"
SERVICE = Path(__file__).with_name("traducteur_service.py")
HF = "https://huggingface.co/"
MODELES = {
    "en-fr": (HF + "craftwise/ct2-opus-mt-en-fr-int8/resolve/1bd14ddf7b73d0d5ef2dbe4982e2cfdadec9c0f2/", {
        "config.json": "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af",
        "shared_vocabulary.json": "a157eb51a42817dd1ae4bc46cecf66e591ab32641df936da292bd09f2728631b",
        "source.spm": "173e9f493a668fe396d599e28d414a201193094e6ffd7a4678e5aab0f6d3d838",
        "target.spm": "78d0e717c77053f1c4b856d8661d9cb87c64f083a35418c087b9146300e4f585",
        "model.bin": "3714b6de0ccd7067adccd76874d2b15aa60918738caaec5692b8af4bb00de597",
    }),
    "fr-en": (HF + "craftwise/ct2-opus-mt-fr-en-int8/resolve/a85209987bcca46b0c206c619e435145da62d193/", {
        "config.json": "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af",
        "shared_vocabulary.json": "a157eb51a42817dd1ae4bc46cecf66e591ab32641df936da292bd09f2728631b",
        "source.spm": "78d0e717c77053f1c4b856d8661d9cb87c64f083a35418c087b9146300e4f585",
        "target.spm": "173e9f493a668fe396d599e28d414a201193094e6ffd7a4678e5aab0f6d3d838",
        "model.bin": "10a8db66d56d69042d4a902b86950915c547173147fd9949a972c3b2d97c2ddc",
    }),
}
PAQUETS = ["ctranslate2==4.9.5", "sentencepiece==0.2.3"]
INACTIVITE = 600

# Mots d'interface isolés : hors contexte, un traducteur automatique se trompe souvent.
INTERFACE = {
    "submit": "Envoyer", "launch": "Lancer", "run": "Lancer", "start": "Démarrer", "stop": "Arrêter", "clear": "Effacer",
    "settings": "Paramètres", "generate": "Générer", "upload": "Importer", "download": "Télécharger", "save": "Enregistrer",
    "cancel": "Annuler", "open": "Ouvrir", "close": "Fermer", "input": "Entrée", "output": "Sortie", "about": "À propos",
    "home": "Accueil", "search": "Rechercher", "share": "Partager", "deploy": "Déployer", "reset": "Réinitialiser", "undo": "Annuler",
    "redo": "Rétablir", "retry": "Réessayer", "advanced": "Avancé", "options": "Options", "examples": "Exemples", "size": "Taille",
    "width": "Largeur", "height": "Hauteur", "quality": "Qualité", "speed": "Vitesse", "seed": "Graine aléatoire", "steps": "Étapes",
    "model": "Modèle", "model name": "Nom du modèle", "language": "Langue", "file": "Fichier", "folder": "Dossier", "path": "Chemin",
    "format": "Format", "device": "Appareil", "verbose": "Affichage détaillé", "count": "Nombre", "scale": "Échelle", "name": "Nom",
    "delete": "Supprimer", "edit": "Modifier", "copy": "Copier", "paste": "Coller", "next": "Suivant", "previous": "Précédent",
    "back": "Retour", "add": "Ajouter", "remove": "Retirer", "apply": "Appliquer", "login": "Connexion", "logout": "Déconnexion",
    "sign in": "Connexion", "sign up": "Créer un compte", "new game": "Nouvelle partie", "play": "Jouer", "pause": "Pause",
    "score": "Score", "best": "Record", "help": "Aide", "loading": "Chargement", "loading...": "Chargement…", "select": "Sélectionner",
    "browse": "Parcourir", "browse files": "Parcourir", "yes": "Oui", "no": "Non", "ok": "OK", "prompt": "Consigne",
    "negative prompt": "Consigne négative", "batch size": "Taille du lot", "threads": "Fils d'exécution", "quiet": "Silencieux",
    "force": "Forcer", "debug": "Mode débogage", "timeout": "Délai maximal", "port": "Port", "host": "Hôte", "theme": "Thème",
    "installation": "Installation", "usage": "Utilisation", "features": "Fonctionnalités", "requirements": "Prérequis",
    "license": "Licence", "contributing": "Contribuer", "getting started": "Pour commencer", "quick start": "Démarrage rapide",
    "table of contents": "Sommaire", "credits": "Remerciements", "overview": "Présentation", "screenshots": "Captures d'écran",
}

FRANCAIS = re.compile(r"\b(le|la|les|des|une|est|sont|pour|avec|dans|sur|vous|votre|cette|qui|et|ou|du|au|aux)\b", re.I)
ANGLAIS = re.compile(r"\b(the|a|an|of|to|is|are|for|with|in|on|your|this|that|and|or|be|it|you|from|by|if|not)\b", re.I)
# À ne jamais traduire : code, adresses, options, noms de fichiers, identifiants, gabarits.
INTACT = re.compile(
    r"`[^`]+`|https?://\S+|(?<!\w)--?[A-Za-z][\w-]*|%\(?\w*\)?[sd]|\{[^}]*\}|<[^>]+>|\b[\w-]*\w\.(?:[a-z]\w{1,5})\b(?:/\S*)?"
    r"|\b\w+_\w+\b|\b[a-z]+[A-Z]\w*\b|\b[A-Z]\w*[A-Z]\w*\d\w*\b|(?<!\w)[~.]?/[\w./-]+")


def telecharger_modeles(dossier: Path) -> None:
    for sens, (base, fichiers) in MODELES.items():
        for nom, empreinte in fichiers.items():
            cible = dossier / sens / nom
            if cible.exists() and hashlib.sha256(cible.read_bytes()).hexdigest() == empreinte:
                continue
            outils.telecharger_fichier(base + nom, cible)
            if hashlib.sha256(cible.read_bytes()).hexdigest() != empreinte:
                cible.unlink()
                raise ErreurJuice("Le traducteur téléchargé est abîmé. Réessaie.")


class Traducteur:
    def __init__(self):
        self.verrou = threading.Lock()
        self.processus: subprocess.Popen | None = None
        self.derniere_utilisation = 0.0
        self.memoire: dict[str, str] | None = None
        self.etape = ""

    @property
    def python(self) -> Path:
        return DOSSIER / "env" / ("Scripts" if WINDOWS else "bin") / f"python{EXE}"

    def installe(self) -> bool:
        if EMBARQUE:
            return True
        return (DOSSIER / "pret").exists() and self.python.exists()

    def installer(self) -> None:
        if self.installe():
            return
        DOSSIER.mkdir(parents=True, exist_ok=True)
        self.etape = "Préparation du traducteur"

        def executer(*commande, tolerer=False):
            resultat = subprocess.run([str(c) for c in commande], env=outils.env_de_base(), capture_output=True, stdin=subprocess.DEVNULL,
                                      creationflags=outils.SANS_CONSOLE, cwd=DOSSIER)
            if resultat.returncode and not tolerer:
                (DOSSIER / "erreur.txt").write_bytes(resultat.stderr)
                raise ErreurJuice("Le traducteur n'a pas pu être installé. Vérifie ta connexion internet puis réessaie.")

        outils.supprimer_dossier(DOSSIER / "env")
        outils.creer_env_python(DOSSIER / "env", "3.12", executer)
        executer(outils.uv(), "pip", "install", "--no-config", "--python", self.python, *PAQUETS)
        outils.runtime_msvc(self.python)
        self.etape = "Téléchargement du traducteur (une seule fois)"
        telecharger_modeles(DOSSIER)
        (DOSSIER / "pret").write_text("ok")
        self.etape = ""

    # ---------------------------------------------------------------- service

    def _demander(self, textes: list[str], sens: str) -> list[str]:
        self.installer()
        if self.processus is None or self.processus.poll() is not None:
            commande = outils.commande_interne("--traducteur", str(EMBARQUE / "traduction")) if EMBARQUE \
                else [str(self.python), str(SERVICE), str(DOSSIER)]
            DOSSIER.mkdir(parents=True, exist_ok=True)
            self.processus = outils.demarrer(
                commande, env=outils.env_de_base(), cwd=DOSSIER,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(DOSSIER / "erreurs.txt", "wb"))
        try:
            self.processus.stdin.write(json.dumps({"textes": textes, "sens": sens}).encode() + b"\n")
            self.processus.stdin.flush()
            reponse = json.loads(self.processus.stdout.readline() or b'{"erreur": "arret"}')
        except (OSError, ValueError) as erreur:
            reponse = {"erreur": str(erreur)}
        if "erreur" in reponse:
            self.arreter()
            print("Traducteur :", reponse["erreur"], file=sys.stderr)
            raise ErreurJuice("Le traducteur s'est arrêté. Réessaie.")
        return reponse["textes"]

    def arreter(self) -> None:
        if self.processus is not None:
            outils.tuer(self.processus)
            self.processus = None

    def surveiller(self) -> None:
        while True:
            time.sleep(60)
            if self.processus and time.time() - self.derniere_utilisation > INACTIVITE and self.verrou.acquire(blocking=False):
                self.arreter()
                self.verrou.release()

    # ---------------------------------------------------------------- traduction

    def _charger_memoire(self) -> dict[str, str]:
        if self.memoire is None:
            try:
                self.memoire = json.loads((DOSSIER / "memoire.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.memoire = {}
        return self.memoire

    def en_francais(self, textes: list[str]) -> list[str]:
        """Traduit une liste de textes. Ce qui est déjà en français, ou n'est pas de l'anglais, revient tel quel."""
        with self.verrou:
            self.derniere_utilisation = time.time()
            memoire = self._charger_memoire()
            manquants = [t for t in dict.fromkeys(textes) if t not in memoire and a_traduire(t)]
            if manquants:
                self._traduire_lot(manquants, memoire)
                if len(memoire) > 40_000:
                    for cle in list(memoire)[:10_000]:
                        del memoire[cle]
                DOSSIER.mkdir(parents=True, exist_ok=True)
                outils.ecrire_json(DOSSIER / "memoire.json", memoire)
            return [memoire.get(t, t) for t in textes]

    def _traduire_lot(self, textes: list[str], memoire: dict[str, str]) -> None:
        plans, phrases = [], []
        for texte in textes:
            simple = texte.strip().rstrip(":").strip()
            if simple.lower() in INTERFACE:
                memoire[texte] = texte.replace(simple, INTERFACE[simple.lower()])
                continue
            masque, gardes = masquer(texte)
            morceaux = re.split(r"(?<=[.!?:;])(\s+)(?=[A-Z{\"'(])|(\s*\n\s*)", masque)
            morceaux = [m for m in morceaux if m]
            indices = []
            for m in morceaux:
                if re.search(r"[A-Za-z]{2}", re.sub(r"\{\d+\}", "", m)):
                    indices.append(len(phrases))
                    phrases.append(m.strip())
                else:
                    indices.append(None)
            plans.append((texte, gardes, morceaux, indices))
        traduites = self._demander(phrases, "en-fr") if phrases else []
        for texte, gardes, morceaux, indices in plans:
            resultat = "".join(m if i is None else re.match(r"\s*", m)[0] + traduites[i] + re.search(r"\s*$", m)[0]
                               for m, i in zip(morceaux, indices))
            memoire[texte] = demasquer(resultat, gardes, texte)

    def en_anglais(self, texte: str) -> str:
        with self.verrou:
            self.derniere_utilisation = time.time()
            return self._demander([texte], "fr-en")[0]


def a_traduire(texte: str) -> bool:
    lettres = re.findall(r"[^\W\d_]", texte)
    if len(lettres) < 2 or len(texte) > 6000:
        return False
    if sum(c.isascii() for c in lettres) < 0.8 * len(lettres):
        return False  # chinois, russe… : le modèle ne connaît que l'anglais
    if re.fullmatch(r"\S*[\d_./\\]\S*", texte.strip()):
        return False  # un nombre, un chemin, un identifiant
    return len(FRANCAIS.findall(texte)) <= len(ANGLAIS.findall(texte))


def masquer(texte: str) -> tuple[str, list[str]]:
    gardes: list[str] = []

    def garder(m):
        gardes.append(m[0])
        return "{%d}" % len(gardes)
    return INTACT.sub(garder, texte), gardes


def demasquer(traduit: str, gardes: list[str], original: str) -> str:
    """Remet les morceaux protégés. S'il en manque un, mieux vaut garder le texte d'origine."""
    for i, garde in enumerate(gardes, 1):
        repere = re.compile(r"\{\s*%d\s*\}" % i)
        if not repere.search(traduit):
            return original
        traduit = repere.sub(lambda _: garde, traduit, count=1)
    return traduit


traducteur = Traducteur()
