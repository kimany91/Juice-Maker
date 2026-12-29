"""Transforme un zip GitHub en app prête à lancer.

Étapes : décompresser, analyser, créer l'environnement, installer les dépendances, puis interroger
le projet pour construire son interface. Chaque app est entièrement contenue dans apps/<id> :
    projet/   le code            env/    l'environnement Python
    cache/    modèles d'IA…      juice.json, journal.txt
"""

from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from . import bases, lecture, milvus, outils, services, version_prete
from .analyse import PAQUETS, analyser, lire_texte
from .formulaires import champs_depuis_aide, formulaire
from .ia_locale import SERVICES, ia
from .outils import APPS, CACHE, EXE, WINDOWS, ErreurJuice

NOMBRE_COULEURS = 8
SONDE = Path(__file__).with_name("sonde.py")
GREFFON = Path(__file__).with_name("greffon")

# Certains projets calculent leur version avec git, absent d'un zip : on leur en donne une.
SANS_GIT = dict(SETUPTOOLS_SCM_PRETEND_VERSION="1.0.0", POETRY_DYNAMIC_VERSIONING_BYPASS="1.0.0",
                PDM_BUILD_SCM_VERSION="1.0.0", PBR_VERSION="1.0.0")


class Annulee(Exception):
    pass


class App:
    """Une app installée (ou en cours d'installation)."""

    def __init__(self, dossier: Path, infos: dict):
        self.dossier = dossier
        self.infos = infos
        self.etape = ""
        self.progression = 0.0
        self.journal: list[str] = []
        self.annulee = False
        self.processus: subprocess.Popen | None = None
        self.verrou = threading.RLock()

    @property
    def id(self) -> str:
        return self.dossier.name

    @property
    def projet(self) -> Path:
        return self.dossier / "projet"

    @property
    def env(self) -> Path:
        return self.dossier / "env"

    @property
    def bin(self) -> Path:
        return self.env / ("Scripts" if WINDOWS else "bin")

    @property
    def python(self) -> Path:
        return self.bin / f"python{EXE}"

    def enregistrer(self) -> None:
        with self.verrou:
            outils.ecrire_json(self.dossier / "juice.json", self.infos)

    def avancer(self, etape: str, progression: float) -> None:
        if self.annulee:
            raise Annulee
        self.etape, self.progression = etape, progression
        self.noter(f"— {etape}")

    def noter(self, ligne: str) -> None:
        self.journal.append(ligne)
        try:
            with open(self.dossier / "journal.txt", "a", encoding="utf-8") as f:
                f.write(ligne + "\n")
        except OSError:
            pass

    def variables(self) -> dict[str, str]:
        """Environnement dans lequel tournent l'installation et le projet."""
        env = outils.env_de_base()
        chemins = [str(d) for d in (outils.EMBARQUE, outils.OUTILS) if d]
        if any(c["type"] == "node" for c in self.infos.get("composants", [])):
            chemins.insert(0, str(outils.node()[0].parent))
        if self.env.exists():
            chemins.insert(0, str(self.bin))
            env["VIRTUAL_ENV"] = str(self.env)
        env["PATH"] = os.pathsep.join([*chemins, env.get("PATH", "")])
        cache = self.dossier / "cache"
        env.update(
            HF_HOME=str(cache / "huggingface"), TORCH_HOME=str(cache / "torch"),
            XDG_CACHE_HOME=str(cache), MPLCONFIGDIR=str(cache / "matplotlib"),
            GRADIO_TEMP_DIR=str(cache / "gradio"), GRADIO_ANALYTICS_ENABLED="False",
            HF_HUB_DISABLE_SYMLINKS_WARNING="1", HF_HUB_DISABLE_TELEMETRY="1",
        )
        env.update(self.infos.get("auto", {}))
        env.update({k: v for k, v in self.infos.get("reglages", {}).items() if v})
        env.update(services.variables(self))
        if self.infos.get("sur_mesure"):
            from . import epingles
            env.update(epingles.variables(self))
        return env

    @property
    def utilise_ia(self) -> bool:
        """Vrai si l'IA locale remplace le service payant (sauf si l'utilisateur a mis sa propre clé)."""
        return bool(self.infos.get("ia")) and not any(self.infos.get("reglages", {}).get(s) for s in SERVICES)

    def commande(self, *arguments, dossier: Path | None = None, tolerer: bool = False,
                 variables: dict | None = None) -> tuple[int, str]:
        """Exécute une commande d'installation en notant tout ce qu'elle affiche."""
        if self.annulee:
            raise Annulee
        arguments = [str(a) for a in arguments]
        self.noter("$ " + " ".join(arguments))
        processus = outils.demarrer(
            arguments, cwd=dossier or self.projet, env={**self.variables(), **(variables or {})},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.processus = processus
        lignes = []
        for brute in processus.stdout:
            ligne = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", brute.decode("utf-8", "replace")).rstrip()
            if ligne:
                lignes.append(ligne)
                self.noter(ligne)
                # On ne connaît pas la durée totale : la jauge approche de 88 % sans l'atteindre.
                if self.progression < 88:
                    self.progression += (88 - self.progression) * 0.01
        code = processus.wait()
        self.processus = None
        if self.annulee:
            raise Annulee
        if code and not tolerer:
            cause = next((l for l in lignes if re.match(r"\s*(error|erreur|fatal|ERR!|npm (ERR!|error))\b", l, re.I)), (lignes or [""])[-1]).strip()
            # uv donne la vraie raison plus bas : « Caused by: … »
            raisons = [m[1] for l in lignes if (m := re.match(r"\s*(?:caused by|cause):\s*(.+)", l, re.I))]
            cause = " — ".join([cause[:200], *raisons[-1:]])
            raise ErreurJuice(expliquer("\n".join(lignes)) or f"Une étape de l'installation a échoué : {cause[:500] or f'code {code}'}")
        return code, "\n".join(lignes)


# --------------------------------------------------------------------------- messages d'erreur


EXPLICATIONS = [
    (r"No space left|not enough space|ENOSPC|os error 112",
     "Il n'y a plus assez de place sur le disque."),
    (r"Microsoft Visual C\+\+ 14|vcvarsall|Unable to find.*cl\.exe|link\.exe",
     "Une dépendance doit être compilée et il manque les « Microsoft C++ Build Tools ». "
     "Installe-les depuis visualstudio.microsoft.com, puis relance l'installation."),
    (r"invalid peer certificate|certificate verify failed|SELF_SIGNED_CERT|UNABLE_TO_VERIFY",
     "Un antivirus ou un filtre bloque les téléchargements sécurisés. Mets son analyse HTTPS en pause, puis réessaie."),
    (r"os error 448|untrusted mount point",
     "Windows bloque l'accès à Python. Ferme Juice Maker, rouvre-le avec l'icône du bureau, puis réessaie."),
    (r"os error 4551|Application Control policy|contrôle d.application",
     "Le « Contrôle intelligent des applications » de Windows bloque un programme dont ce projet a besoin, parce qu'il ne le connaît pas."),
    (r"Access is denied|Accès refusé|os error 5\b|os error 32\b",
     "Windows a refusé l'accès à un fichier, souvent à cause de l'antivirus. Autorise Juice Maker, puis réessaie."),
    (r"dns error|ENOTFOUND|ETIMEDOUT|error sending request|Could not resolve host|ECONNRESET",
     "Le téléchargement a échoué. Vérifie ta connexion internet puis réessaie."),
    (r"No matching distribution|no version of|not found in the package registry|No solution found",
     "Les versions demandées par ce projet n'existent plus ou sont incompatibles entre elles."),
    (r"Failed to build|failed to build|subprocess-exited-with-error",
     "Une dépendance n'a pas pu être compilée sur cet ordinateur."),
]


def expliquer(texte: str) -> str:
    return next((message for motif, message in EXPLICATIONS if re.search(motif, texte)), "")


# --------------------------------------------------------------------------- décompression


def identifiant(nom: str) -> str:
    base = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:32].strip("-") or "app"
    candidat, numero = base, 2
    while (APPS / candidat).exists():
        candidat, numero = f"{base}-{numero}", numero + 1
    return candidat


def decompresser(archive: Path, destination: Path) -> str:
    """Extrait un zip et renvoie le nom du dossier racine, que GitHub ajoute toujours.

    Les noms sont contrôlés un par un : un zip piégé ne peut rien écrire hors de destination.
    """
    try:
        with zipfile.ZipFile(archive) as z:
            membres = []
            for info in z.infolist():
                nom = info.filename.replace("\\", "/")
                parties = PurePosixPath(nom).parts
                if info.is_dir() or not parties or parties[0] == "__MACOSX":
                    continue
                if nom.startswith("/") or ".." in parties or re.match(r"[A-Za-z]:", nom):
                    raise ErreurJuice("Ce zip contient des chemins dangereux, je refuse de l'ouvrir.")
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    continue  # lien symbolique
                if WINDOWS:
                    parties = tuple(re.sub(r'[<>:"|?*]', "_", p).rstrip(" .") or "_" for p in parties)
                membres.append((info, parties))
            if not membres:
                raise ErreurJuice("Ce zip est vide.")
            racine = membres[0][1][0]
            commun = all(len(p) > 1 and p[0] == racine for _, p in membres)
            place = sum(i.file_size for i, _ in membres)
            if place > shutil.disk_usage(destination.parent).free:
                raise ErreurJuice("Il n'y a pas assez de place sur le disque pour ce projet.")
            for info, parties in membres:
                cible = destination.joinpath(*(parties[1:] if commun else parties))
                chemin = outils.chemin_long(cible) if not WINDOWS else "\\\\?\\" + str(cible.absolute())
                os.makedirs(os.path.dirname(chemin), exist_ok=True)
                with z.open(info) as source, open(chemin, "wb") as sortie:
                    shutil.copyfileobj(source, sortie, 1 << 20)
                if not WINDOWS and (info.external_attr >> 16) & 0o111:
                    os.chmod(chemin, 0o755)
            return racine if commun else ""
    except zipfile.BadZipFile as erreur:
        raise ErreurJuice("Ce fichier n'est pas un zip valide. Retélécharge-le depuis GitHub.") from erreur
    except (NotImplementedError, RuntimeError) as erreur:
        raise ErreurJuice("Ce zip est protégé par mot de passe ou utilise un format inconnu.") from erreur


# --------------------------------------------------------------------------- Python


ORDRE_PYTHON = ["3.11", "3.10", "3.12", "3.9"]
DEBUTS_PYTHON = {"3.8": "2020-06-01", "3.9": "2021-06-01", "3.10": "2022-06-01", "3.11": "2023-06-01", "3.12": "2024-03-01"}


def creer_env(app: App, version: str) -> None:
    app.avancer(f"Préparation de Python {version}", max(app.progression, 15))
    outils.supprimer_dossier(app.env)
    outils.creer_env_python(app.env, version, app.commande)
    # Beaucoup de vieux projets utilisent encore pkg_resources, retiré des setuptools récents.
    app.infos["python_env"] = version
    pip_installer(app, ["setuptools<81", "wheel", "pip"], epoque=False)
    outils.runtime_msvc(app.python)


def options_epoque(date: str, python: str) -> list[str]:
    """Versions des dépendances telles qu'elles étaient à la date du projet.

    Peu d'auteurs notent les versions exactes : avec celles d'aujourd'hui, leur code casse. PyTorch reste
    récent, pour reconnaître les cartes graphiques sorties depuis.
    """
    try:
        jour = datetime.date.fromisoformat(date) + datetime.timedelta(days=1)
    except ValueError:
        return []
    # Plus tôt, presque rien n'existait déjà compilé pour cette version de Python.
    jour = max(jour, datetime.date.fromisoformat(DEBUTS_PYTHON.get(python, "2025-03-01")))
    if (datetime.date.today() - jour).days < 30:
        return []
    libres = [a for nom in ("torch", "torchvision", "torchaudio") for a in ("--exclude-newer-package", f"{nom}=false")]
    return ["--exclude-newer", jour.isoformat(), *libres]


def pip_installer(app: App, arguments: list[str], tolerer=False, dossier=None,
                  variables=None, epoque=True) -> tuple[int, str]:
    commande = [outils.uv(), "pip", "install", "--no-config", "--python", app.python]
    options = options_epoque(app.infos.get("date", ""), app.infos.get("python_env", "")) if epoque else []
    if options:
        code, sortie = app.commande(*commande, *options, *arguments, tolerer=True, dossier=dossier, variables=variables)
        if not code:
            return code, sortie
        app.noter("— Nouvel essai avec les versions actuelles")
    return app.commande(*commande, *arguments, tolerer=tolerer, dossier=dossier, variables=variables)


def nettoyer_requirements(texte: str, avec_git: bool) -> str:
    """Corrige ce qui bloque souvent : chemins de la machine de l'auteur, dépôts git sans git."""
    lignes = []
    for ligne in texte.replace("\x00", "").splitlines():
        ligne = re.sub(r"\s*@\s*file:\S+", "", ligne)
        if not avec_git:
            m = re.match(r"^(\s*)(?:-e\s+)?(?:([\w.\[\],-]+)\s*@\s*)?git\+(https://github\.com/[^@#\s]+)"
                         r"(?:@([^#\s]+))?(?:#(\S*))?(.*)$", ligne)
            if m:
                nom = m[2] or (re.search(r"egg=([\w.-]+)", m[5] or "") or [None, ""])[1]
                url = f"{m[3].removesuffix('.git')}/archive/{m[4] or 'HEAD'}.zip"
                ligne = f"{nom} @ {url}{m[6]}" if nom else url + m[6]
        lignes.append(ligne)
    return "\n".join(lignes) + "\n"


def installer_python(app: App, composant: dict) -> None:
    dossier = app.projet / composant["dossier"]
    arguments: list[str] = []
    for nom in composant["fichiers"]:
        original = dossier / nom
        propre = original.with_name(f".juice-{original.name}")
        propre.write_text(nettoyer_requirements(lire_texte(original), bool(shutil.which("git"))),
                          encoding="utf-8")
        arguments += ["-r", propre.relative_to(dossier).as_posix()]
    arguments += composant["paquets"]

    versions = [composant["python"]]
    if arguments:
        # Avec de vieilles versions figées, un autre Python règle souvent le problème.
        versions += [v for v in ORDRE_PYTHON if v != composant["python"]][:1]
    reussi = not arguments
    for version in versions:
        creer_env(app, version)
        if not arguments:
            break
        app.avancer("Installation des dépendances", 30)
        # --torch-backend choisit la version de PyTorch adaptée à la carte graphique.
        code, sortie = pip_installer(app, ["--torch-backend", "auto", *arguments], True, dossier)
        if code:
            code, sortie = pip_installer(app, arguments, True, dossier)
        if not code:
            composant["python"], reussi = version, True
            break
        if re.search(EXPLICATIONS[0][0] + "|" + EXPLICATIONS[2][0], sortie):
            raise ErreurJuice(expliquer(sortie))
    if not reussi:
        creer_env(app, composant["python"])
        _installer_une_par_une(app, composant, dossier)

    page = app.infos["lecture"]
    if composant["installable"]:
        app.avancer("Installation du projet", 80)
        # « pip install projet[cpu,cli] » dans le README : ces suppléments sont nécessaires.
        cible = f".[{','.join(page['extras'])}]" if page["extras"] else "."
        seul = ["--no-deps"] if composant["fichiers"] and not page["extras"] else []
        code, sortie = pip_installer(app, ["-e", cible, *seul], True, dossier, SANS_GIT)
        if code and cible != ".":
            code, sortie = pip_installer(app, ["-e", "."], True, dossier, SANS_GIT)
        commandes = [e for e in app.infos["entrees"] if e["commande"][0].startswith("{bin}")]
        if code and commandes and not composant["fichiers"]:
            raise ErreurJuice(expliquer(sortie) or "Le projet n'a pas pu être installé.")

    supplements = sorted({p for e in app.infos["entrees"] for p in e.get("paquets", [])})
    if supplements:
        pip_installer(app, supplements, True)
    suivre_page_github(app, dossier)
    installer_imports_manquants(app, composant)
    if composant.get("ffmpeg"):
        installer_ffmpeg(app)


def suivre_page_github(app: App, dossier: Path) -> None:
    """Fait les étapes supplémentaires que l'auteur décrit : paquets, modèles, données."""
    page = app.infos["lecture"]
    paquets = page["paquets"] + [a for f in page["fichiers"] if (dossier / f).is_file() for a in ("-r", f)]
    if paquets:
        app.avancer("Suivi des étapes de la page GitHub", max(app.progression, 83))
        if pip_installer(app, ["--torch-backend", "auto", *paquets], True, dossier)[0]:
            for paquet in page["paquets"]:
                pip_installer(app, [paquet], True, dossier)
    for commande in page["python"]:
        app.avancer("Téléchargement des données du projet", max(app.progression, 85))
        if commande[1:2] == ["huggingface_hub.cli.hf"]:
            pip_installer(app, ["huggingface_hub"], True)
        app.commande(app.python, *commande, tolerer=True, dossier=dossier)
    for fichier in page["telechargements"]:
        cible = dossier / fichier["chemin"]
        if cible.exists():
            continue
        app.avancer(f"Téléchargement de {cible.name}", max(app.progression, 85))
        try:
            outils.telecharger_fichier(fichier["url"], cible, continuer=lambda: not app.annulee)
        except ErreurJuice as erreur:
            app.noter(str(erreur))


def _installer_une_par_une(app: App, composant: dict, dossier: Path) -> None:
    """Dernier recours : installe ce qui peut l'être et signale le reste."""
    app.avancer("Certaines versions sont introuvables, j'installe ce qui peut l'être", 45)
    lignes = list(composant["paquets"])
    options: list[str] = []
    for nom in composant["fichiers"]:
        for ligne in lire_texte((dossier / nom).with_name(f".juice-{Path(nom).name}")).splitlines():
            ligne = re.sub(r"(^|\s)#.*$", "", ligne).strip()
            if re.match(r"--(extra-index-url|index-url|find-links)", ligne):
                options += re.split(r"[\s=]+", ligne, maxsplit=1)
            elif ligne and not ligne.startswith("-"):
                lignes.append(ligne)
    echecs = []
    for ligne in lignes:
        if pip_installer(app, [*options, ligne], True, dossier)[0]:
            nom = re.match(r"[\w.-]+(\[[^\]]*\])?", ligne)
            libre = nom[0] if nom and "@" not in ligne and "://" not in ligne else ""
            if not libre or pip_installer(app, [*options, libre], True, dossier)[0]:
                echecs.append(libre or ligne)
    if lignes and len(echecs) == len(lignes):
        raise ErreurJuice(expliquer("\n".join(app.journal[-400:])) or
                          "Aucune dépendance n'a pu être installée.")
    if echecs:
        app.infos["avertissements"].append(
            "Non installé : " + ", ".join(echecs) + ". L'app peut marcher sans, ou pas entièrement.")


def installer_imports_manquants(app: App, composant: dict) -> None:
    """Compare les imports du code à ce qui est réellement installé."""
    noms = composant.get("imports") or []
    if not noms:
        return
    code = ("import importlib.util as u,sys\n"
            "for n in sys.argv[1:]:\n"
            "    try: ok=u.find_spec(n)\n"
            "    except Exception: ok=True\n"
            "    print('' if ok else 'MANQUE:'+n)")
    _, sortie = app.commande(app.python, "-c", code, *noms, tolerer=True, dossier=app.dossier)
    manquants = re.findall(r"^MANQUE:(\S+)$", sortie, re.M)
    if not manquants:
        return
    app.avancer("Ajout des dépendances oubliées", max(app.progression, 82))
    paquets = [PAQUETS.get(n, n) for n in manquants]
    # Sans toucher aux versions déjà en place : un ajout de confort ne doit rien casser.
    _, liste = app.commande(outils.uv(), "pip", "freeze", "--no-config", "--python", app.python, tolerer=True)
    figees = app.dossier / "versions.txt"
    figees.write_text("\n".join(re.findall(r"^[\w.-]+==\S+$", liste, re.M)), encoding="utf-8")
    options = ["--torch-backend", "auto", "--constraint", figees]
    if pip_installer(app, [*options, *paquets], True)[0]:
        for paquet in paquets:
            pip_installer(app, [*options, paquet], True)


def installer_ffmpeg(app: App) -> None:
    if shutil.which("ffmpeg") or (app.bin / f"ffmpeg{EXE}").exists():
        return
    app.avancer("Ajout de FFmpeg", max(app.progression, 85))
    code, _ = pip_installer(app, ["imageio-ffmpeg"], True)
    if not code:
        _, sortie = app.commande(app.python, "-c",
                                 "import imageio_ffmpeg as i; print('FF:' + i.get_ffmpeg_exe())", tolerer=True)
        chemin = re.search(r"^FF:(.+)$", sortie, re.M)
        if chemin:
            shutil.copy2(chemin[1].strip(), app.bin / f"ffmpeg{EXE}")


# --------------------------------------------------------------------------- Node


def installer_node(app: App, composant: dict) -> None:
    app.avancer("Préparation de Node.js", max(app.progression, 20))
    node, npm = outils.node()
    dossier = app.projet / composant["dossier"]
    app.avancer("Installation des dépendances", max(app.progression, 30))
    gestionnaire = composant["gestionnaire"]
    if gestionnaire == "npm":
        code, sortie = app.commande(node, npm, "install", "--include=dev", dossier=dossier, tolerer=True)
        if code:
            code, sortie = app.commande(node, npm, "install", "--include=dev", "--legacy-peer-deps",
                                        dossier=dossier, tolerer=True)
    else:
        paquet = gestionnaire if "@" in gestionnaire else {"pnpm": "pnpm@10", "yarn": "yarn@1"}[gestionnaire]
        if re.match(r"yarn@[2-9]", paquet):  # Yarn moderne n'est pas distribué sous le nom « yarn »
            paquet = "@yarnpkg/cli-dist" + paquet[4:]
        code, sortie = app.commande(node, npm, "exec", "--yes", f"--package={paquet}", "--",
                                    gestionnaire.split("@")[0], "install", dossier=dossier, tolerer=True)
        if code:
            code, sortie = app.commande(node, npm, "install", "--include=dev", "--legacy-peer-deps",
                                        dossier=dossier, tolerer=True)
    if code:
        raise ErreurJuice(expliquer(sortie) or "Les dépendances JavaScript n'ont pas pu être installées.")
    remplir_base(app, composant)
    if composant.get("compiler"):
        app.avancer("Compilation du projet", max(app.progression, 80))
        app.commande(node, npm, "run", "build", dossier=dossier, tolerer=True)


# --------------------------------------------------------------------------- base de données


def preparer_base(app: App) -> services.Lot | None:
    """Démarre la base de données que le projet attend, avant tout ce qui pourrait s'en servir."""
    if not services.voulus(app.infos):
        return None
    app.avancer("Préparation de la base de données", 8)
    lot = services.prendre(app)
    try:
        services.accorder_env(app)
        base = lot.postgres
        if base and app.infos["base"]["vecteurs"]:
            try:
                bases.ajouter_vector(base.majeure)
            except ErreurJuice as erreur:
                app.noter(str(erreur))
        if base:
            bases.executer_sql(app, base, app.noter)
    except BaseException:
        services.rendre(lot)
        raise
    return lot


def remplir_base(app: App, composant: dict) -> None:
    """Crée les tables avec les commandes du projet."""
    if not app.infos.get("base"):
        return
    commandes = bases.migrations(app, composant)
    if commandes:
        app.avancer("Création des tables de la base de données", max(app.progression, 78))
    for dossier, commande in commandes:
        app.commande(*commande, dossier=dossier, tolerer=True, variables={"CI": "1"})


# --------------------------------------------------------------------------- réglages automatiques


def preparer_env(app: App) -> None:
    """Remplit tout seul les réglages attendus par le projet, pour n'avoir rien à demander."""
    auto = app.infos.setdefault("auto", {})
    for champ in app.infos["env"]:
        if champ["interne"]:
            auto.setdefault(champ["cle"], secrets.token_hex(32))
        elif champ["defaut"]:
            auto.setdefault(champ["cle"], champ["defaut"])
    modele = app.infos.get("env_modele")
    if not modele:
        return
    cible = (app.projet / modele).with_name(".env")
    if not cible.exists():
        lignes = []
        for ligne in lire_texte(app.projet / modele).splitlines():
            cle = re.sub(r"^\s*export\s+", "", ligne).split("=")[0].strip()
            interne = any(c["cle"] == cle and c["interne"] for c in app.infos["env"])
            lignes.append(f"{cle}={auto[cle]}" if interne else ligne)
        cible.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def installer_ia(app: App) -> None:
    if ia.installee():
        return
    app.avancer("Installation d'une IA gratuite sur ton PC (2,7 Go, une seule fois)", 5)

    def progres(part: float) -> None:
        if app.annulee:
            raise Annulee
        app.progression = 5 + 83 * part

    try:
        ia.installer(progres)
    except ErreurJuice as erreur:
        # L'app s'installe quand même : elle peut servir à autre chose, ou avec une clé.
        app.noter(str(erreur))
        app.infos["avertissements"].append(f"Non installé : l'IA locale. {erreur}")


# --------------------------------------------------------------------------- interface


def sonder(app: App) -> None:
    """Demande au projet installé quelles options il accepte, pour créer son formulaire."""
    a_sonder = [e for e in app.infos["entrees"] if e.get("sonde")]
    for rang, entree in enumerate(a_sonder):
        if entree not in app.infos["entrees"]:
            continue  # une pièce de la page déjà trouvée
        app.avancer("Création de l'interface", 89 + 9 * rang / len(a_sonder))
        sonde = entree["sonde"]
        dossier = app.projet / app.infos["composants"][entree["composant"]]["dossier"]
        env = app.variables()
        env["PYTHONPATH"] = os.pathsep.join([str(GREFFON), str(dossier)])
        resultat = app.dossier / "sonde.json"
        resultat.unlink(missing_ok=True)
        if sonde["mode"] == "aide":
            commande = [str(outils.node()[0]) if m == "{node}" else m.replace("{projet}", str(app.projet))
                        for m in entree["commande"]] + ["--help"]
        else:
            commande = [str(app.python), str(SONDE), str(resultat), sonde["mode"], sonde["cible"]]
        sortie = app.dossier / "sonde.txt"
        with open(sortie, "wb") as f:
            processus = outils.demarrer(commande, cwd=dossier, env=env, stdin=subprocess.DEVNULL,
                                        stdout=f, stderr=subprocess.STDOUT)
            app.processus = processus
            try:
                # Importer PyTorch et compagnie peut prendre du temps la première fois.
                processus.wait(timeout=120)
            except subprocess.TimeoutExpired:
                pass
            outils.tuer(processus)
            app.processus = None
        texte = lire_texte(sortie)
        sortie.unlink(missing_ok=True)
        if resultat.exists():
            entree["formulaire"] = formulaire(json.loads(resultat.read_text(encoding="utf-8")))
            resultat.unlink()
            app.noter(f"Interface de {entree['titre']} : options lues dans le programme")
        elif sonde["mode"] == "aide" and re.search(r"usage|options", texte, re.I):
            entree["formulaire"] = champs_depuis_aide(texte)
        else:
            app.noter(f"Interface de {entree['titre']} : options lues dans le code\n{texte[-1500:]}")
        if entree is app.infos["entrees"][0]:
            ajouter_page_web(app)
    page = lecture.page_github(app.projet)
    for entree in app.infos["entrees"]:
        lecture.adapter(entree, page, app.projet / app.infos["composants"][entree["composant"]]["dossier"])


def ajouter_page_web(app: App) -> None:
    """Un outil en ligne de commande qui sait ouvrir sa propre page (« --web ») : c'est elle qu'on montre d'abord."""
    entrees = app.infos["entrees"]
    entree = entrees[0] if entrees else {}
    formulaire_ = entree.get("formulaire") or {}
    if entree.get("genre") != "formulaire" or formulaire_.get("sous_requis") or any(c["requis"] for c in formulaire_.get("champs", [])):
        return
    for champ in formulaire_.get("champs", []):
        if (re.fullmatch(r"(?:start|launch|run)?[-_]?(?:web|gui|browser)[-_]?(?:ui|gui|app|server|interface)?|ui|serve", champ["cle"], re.I) and champ["drapeau"]
                and re.search(r"\bweb[ -]?(?:ui|gui|interface|app|server|page)|\bin (?:the|a|your) browser", champ.get("aide") or "", re.I)
                and champ["genre"] in ("bascule", "entier")):
            page = dict(id=entree["id"] + "-web", titre="Interface web", genre="web", cadre="Web", score=entree.get("score", 0) + 1,
                        composant=entree["composant"], formulaire=None,
                        commande=[*entree["commande"], champ["drapeau"], *(["{port}"] if champ["genre"] == "entier" else [])])
            # Ses autres pages sont des pièces de celle-ci.
            app.infos["entrees"] = [page, *(e for e in entrees if e["genre"] != "web" or e["composant"] != entree["composant"])]
            return


def regler_selon_le_pc(app: App) -> None:
    """Choisit d'avance ce qui peut marcher ici : sans carte NVIDIA, « device » passe sur le processeur ; et sans
    leur module CUDA à compiler, les textures 3D téléchargeraient des dizaines de Go pour finir en erreur."""
    nvidia = bool(shutil.which("nvidia-smi"))
    a_compiler = any("CUDAExtension" in lire_texte(f) for f in app.projet.glob("*/**/setup.py"))

    def prevenir(note: str) -> None:
        if note not in app.infos["avertissements"]:
            app.infos["avertissements"].append(note)

    for entree in app.infos["entrees"]:
        choisis, champs = {}, (entree.get("formulaire") or {}).get("champs", [])
        if (entree.get("formulaire") or {}).get("sous_requis") or entree["genre"] != "formulaire" and any(c["requis"] for c in champs):
            continue  # l'app posera d'abord ses questions
        for champ in champs:
            cle = champ["cle"].replace("-", "_").lower()
            if cle == "device" and str(champ["defaut"]).startswith("cuda") and not nvidia:
                choisis[champ["cle"]] = "cpu"
                prevenir("Pas de carte graphique NVIDIA trouvée : tout se fera sur le processeur. C'est beaucoup plus lent, parfois des heures pour un seul résultat.")
            elif a_compiler and champ["genre"] == "bascule" and re.fullmatch(r"(disable|no|skip)_(tex|texture|textures|texgen)", cle):
                choisis[champ["cle"]] = True
                prevenir("Les textures sont désactivées : elles demandent un module à compiler. Les formes 3D marchent sans.")
        if choisis:
            valeurs = app.infos["valeurs"].setdefault(entree["id"], {})
            valeurs["champs"] = {**choisis, **valeurs.get("champs", {})}


def code_cache(projet: Path) -> str:
    """Fichier Python dont le vrai code est encodé puis exécuté, pour que personne ne puisse le lire. Sinon ""."""
    for fichier in sorted(projet.rglob("*.py"))[:3000]:
        code = lire_texte(fichier)
        if (re.search(r"\bexec\s*\(", code) and re.search(r"b64decode|b85decode|a85decode|b32decode|marshal|fromhex|zlib|lzma", code)
                and re.search(r"""exec\s*\([^\n]{0,200}["'][^"'\s]{400}|=\s*b?["'][A-Za-z0-9+/=\\]{2000}""", code)):
            return fichier.relative_to(projet).as_posix()
    return ""


def installer(app: App) -> None:
    """Installe (ou réinstalle) une app déjà décompressée et analysée."""
    app.annulee = False
    app.infos.update(etat="installation", erreur="")
    app.enregistrer()
    debut = time.time()
    serveurs = None
    try:
        if cache := code_cache(app.projet):
            raise ErreurJuice(
                f"Je n'installe pas ce projet : son auteur a caché ce que fait le fichier « {cache} ». Impossible de savoir "
                "s'il est honnête, et c'est une ruse courante des virus. Choisis plutôt un autre projet.")
        manquants = lecture.serveurs_exiges(app.projet)
        if manquants != app.infos.get("manque", ""):  # on prévient une fois ; « Réessayer » passe outre
            app.infos["manque"] = manquants
        else:
            manquants = ""
        if manquants:
            raise ErreurJuice(
                f"Ce projet a besoin de {manquants} : à installer et à régler à part, Juice Maker ne le fait pas. Sans ça, il ne "
                "démarrera sûrement pas. Je me suis arrêté avant de télécharger le reste. « Réessayer » l'installe quand même.")
        if app.infos.get("depot") and not app.infos.get("epingle"):
            app.avancer("Lecture de la page GitHub", 6)
            description, date = lecture.fiche_github(app.infos["depot"])
            app.infos["description"] = description or app.infos["description"]
            app.infos["date"] = app.infos.get("date") or date
        if app.infos.get("depot") and not app.infos.get("sur_mesure") and (app.infos.get("langage") or app.infos.get("de_bureau") or not app.infos["entrees"]):
            app.avancer("Recherche d'une version prête sur GitHub", 20)
            trouve = version_prete.recuperer(app.infos["depot"], app.projet, decompresser, app.noter, app.infos.get("version", ""), app.infos.get("programme", ""), bool(app.infos.get("de_bureau")))
            if trouve:
                app.infos.update(composants=[trouve[0]], entrees=trouve[1])
        composants = app.infos["composants"]
        if not composants:
            langage = app.infos.get("langage")
            raise ErreurJuice(
                f"Ce projet est écrit en {langage} et doit être compilé, et son auteur "
                "ne propose pas de version prête pour ton ordinateur." if langage else
                "Je n'ai trouvé aucun programme à lancer dans ce zip. C'est peut-être une bibliothèque "
                "ou une simple collection de fichiers.")
        app.infos["avertissements"] = [
            a for a in app.infos["avertissements"] if not a.startswith("Non installé")]
        preparer_env(app)  # la compilation et la création des tables lisent aussi ces réglages
        serveurs = preparer_base(app)
        for composant in composants:
            if composant["type"] == "python":
                installer_python(app, composant)
                if outils.WINDOWS and milvus.fichier_local(app.projet):
                    # Les projets d'avant 2026 demandent un Milvus Lite sans version Windows, ou n'en demandent pas sous Windows.
                    pip_installer(app, [f"milvus-lite>={milvus.VERSION}"], True)
                remplir_base(app, composant)
            elif composant["type"] == "node":
                installer_node(app, composant)
        if app.utilise_ia:
            installer_ia(app)
        sonder(app)
        regler_selon_le_pc(app)
        for entree in app.infos["entrees"]:
            for etape in entree.get("preparation", []):
                app.commande(*[a.replace("{python}", str(app.python)) for a in etape], tolerer=True,
                             dossier=app.projet / composants[entree["composant"]]["dossier"])
        app.infos.update(etat="prete", emplacement=str(app.dossier))
        app.progression, app.etape = 100, "Prête"
        app.noter(f"Terminé en {time.time() - debut:.0f} s")
    except Annulee:
        return
    except ErreurJuice as erreur:
        app.infos.update(etat="echec", erreur=str(erreur))
        app.noter(f"ÉCHEC : {erreur}")
    except Exception as erreur:  # noqa: BLE001 - l'utilisateur doit toujours voir une réponse
        app.infos.update(etat="echec", erreur=f"Erreur inattendue : {erreur}")
        app.noter(f"ÉCHEC : {erreur!r}")
    finally:
        services.rendre(serveurs)
    app.enregistrer()


def date_du_zip(archive: Path) -> str:
    """GitHub donne à tous les fichiers du zip la date de la dernière modification du projet."""
    with zipfile.ZipFile(archive) as z:
        annee, mois, jour = max(i.date_time for i in z.infolist())[:3]
    return f"{annee}-{mois:02}-{jour:02}" if annee > 2008 else ""


def chercher_cle(infos: dict, projet: Path, page: str) -> None:
    """Le projet exige-t-il un compte et une clé ? Si oui, on le dit, et on retient quoi chercher à la place."""
    compte = infos["compte"] = lecture.compte_exige(page, lecture.paquets_declares(projet))
    infos["gratuit"] = lecture.equivalent_gratuit(f"{infos['nom']} {infos['description']} {page[:3000]}") if compte else ""
    if compte:
        note = f"D'après sa page GitHub, ce projet a besoin d'un compte et d'une clé personnelle ({compte}). Sans eux, il ne marchera pas."
        if note not in infos["avertissements"]:
            infos["avertissements"].append(note)


def decrire(projet: Path, nom: str, depot: str) -> dict:
    analyse = analyser(projet, nom)
    page = lecture.page_github(projet)
    analyse.update(base=bases.besoin(projet), milvus=milvus.besoin(projet), lecture=lecture.etapes_installation(page, projet, analyse["nom"]),
                   apercu=lecture.apercu(page, projet), intro=re.sub(r"<[^>]+>|\]\([^)]*\)|[#*`!\[]", " ", page)[:2500], depot=depot or lecture.depot(page, analyse["nom"]))
    chercher_cle(analyse, projet, page)
    return analyse


def relire(app: App) -> None:
    """« Réessayer » : relit le projet, car une version plus récente de Juice Maker le comprend peut-être mieux."""
    infos = app.infos
    if infos.get("integree") or infos.get("epingle") or any(c["type"] not in ("python", "node") for c in infos["composants"]):
        return
    nouvelle = decrire(app.projet, infos["nom"], infos.get("depot", ""))
    infos.update({k: v for k, v in nouvelle.items() if k not in ("nom", "description", "depot")})


INTEGREES = {  # apps fournies avec Juice Maker : dossier -> (nom, description)
    "whereme": ("WhereMe", "Retrouve ce qui est public sur toi : les comptes ouverts à ton pseudo et les sites qui ont repris ta photo."),
}


def installer_fichiers_integres(nom: str, projet: Path) -> bool:
    """Met à jour les fichiers d'une app fournie. Renvoie True si ses dépendances ont changé."""
    source = Path(__file__).with_name("integrees") / nom
    avant = lire_texte(projet / "requirements.txt") if projet.exists() else None
    projet.mkdir(parents=True, exist_ok=True)
    fichiers = [f for f in source.iterdir() if f.is_file()]
    for fichier in [*fichiers, Path(__file__).with_name("web") / "polices/bricolage.woff2"]:
        shutil.copyfile(fichier, projet / fichier.name)
    return avant != lire_texte(projet / "requirements.txt")


def creer_integree(nom: str) -> App:
    dossier = APPS / nom
    installer_fichiers_integres(nom, dossier / "projet")
    titre, description = INTEGREES[nom]
    analyse = decrire(dossier / "projet", titre, "")
    analyse["entrees"] = [dict(e, genre="web", titre=titre, formulaire=None) for e in analyse["entrees"][:1]]
    app = App(dossier, dict(analyse, nom=titre, description=description, depot="", avertissements=[], integree=True, date="", etat="installation",
                            erreur="", reglages={}, valeurs={}, couleur=0, creee=time.time()))
    app.enregistrer()
    return app


def importer(archive: Path, nom_fichier: str, couleurs_prises=(), depot: str = "") -> App:
    """Crée une app à partir d'un zip. L'installation elle-même se fait ensuite avec installer()."""
    nom = re.sub(r"(\s*\(\d+\))?\.zip$", "", Path(nom_fichier).name, flags=re.I)
    dossier = APPS / identifiant(re.sub(r"-(main|master)$", "", nom))
    projet = dossier / "projet"
    projet.mkdir(parents=True)
    try:
        racine = decompresser(archive, projet)
        analyse = decrire(projet, nom if depot or len(racine) < 3 else racine, depot)
    except BaseException:
        outils.supprimer_dossier(dossier)
        raise
    # La couleur la moins utilisée, pour que les cubes voisins se distinguent.
    couleur = min(range(NOMBRE_COULEURS), key=lambda c: (list(couleurs_prises).count(c), c))
    app = App(dossier, dict(analyse, date=date_du_zip(archive), etat="installation", erreur="", reglages={}, valeurs={},
                            couleur=couleur, creee=time.time()))
    app.enregistrer()
    return app


def installer_paquet(app: App, module: str) -> bool:
    """Réparation : ajoute la dépendance qui manquait au lancement."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", module):
        return False
    racine = module.split(".")[0]
    return pip_installer(app, ["--torch-backend", "auto", PAQUETS.get(racine, racine)], True)[0] == 0
