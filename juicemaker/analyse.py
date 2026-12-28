"""Lit un projet (sans l'exécuter) et en déduit comment l'installer et le lancer.

Le résultat est un simple dictionnaire :
    composants   ce qu'il faut installer : [{type: python|node|statique, dossier, ...}]
    entrees      les façons de lancer le projet, la meilleure en premier. Le « genre » décide
                 de l'interface : web (page intégrée), formulaire (options d'un script),
                 bureau (fenêtre native), console (terminal).
    env          les réglages attendus (.env.example, clés d'API lues par le code)
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import warnings
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

from .formulaires import champs_depuis_code

# Modules fournis par un autre logiciel (Blender, Maya…) : ces scripts sont des extensions, pas des programmes.
LOGICIELS_HOTES = {"bpy", "bmesh", "bgl", "mathutils", "maya", "pymel", "hou", "unreal", "c4d", "nuke", "pcbnew", "gimpfu"}
DOSSIERS_IGNORES = {
    ".git", ".github", ".vscode", ".idea", "node_modules", "__pycache__", "venv", ".venv", "env",
    "site-packages", "dist", "build", ".next", ".tox", ".mypy_cache", ".pytest_cache", "vendor",
}
DOSSIERS_SECONDAIRES = {
    "test", "tests", "testing", "doc", "docs", "example", "examples", "exemples", "benchmark",
    "benchmarks", "notebooks", "scripts", "tools", "utils", "ci", "samples", "tutorials", "assets",
    "devel", "devscripts", "bundle", "docker", "packaging", "extensions", "plugins", "templates",
}
DOSSIERS_DE_TEST = {"test", "tests", "testing", "doc", "docs", "benchmark", "benchmarks", "ci"}

# Bibliothèques d'interface : import -> (genre, nom affiché)
CADRES = {
    "streamlit": ("web", "Streamlit"), "chainlit": ("web", "Chainlit"),
    "gradio": ("web", "Gradio"), "nicegui": ("web", "NiceGUI"), "dash": ("web", "Dash"),
    "panel": ("web", "Panel"), "reflex": ("web", "Reflex"), "fasthtml": ("web", "FastHTML"),
    "django": ("web", "Django"), "fastapi": ("web", "FastAPI"), "flask": ("web", "Flask"),
    "quart": ("web", "Quart"), "sanic": ("web", "Sanic"), "bottle": ("web", "Bottle"),
    "aiohttp.web": ("web", "aiohttp"), "tornado": ("web", "Tornado"), "eel": ("web", "Eel"),
    "customtkinter": ("bureau", "CustomTkinter"), "tkinter": ("bureau", "Tkinter"),
    "PyQt6": ("bureau", "Qt"), "PyQt5": ("bureau", "Qt"), "PySide6": ("bureau", "Qt"),
    "PySide2": ("bureau", "Qt"), "wx": ("bureau", "wxPython"), "kivy": ("bureau", "Kivy"),
    "pygame": ("bureau", "Pygame"), "arcade": ("bureau", "Arcade"), "flet": ("bureau", "Flet"),
    "dearpygui": ("bureau", "Dear PyGui"), "webview": ("bureau", "pywebview"),
    "turtle": ("bureau", "Turtle"), "pyglet": ("bureau", "Pyglet"), "ursina": ("bureau", "Ursina"),
    "PySimpleGUI": ("bureau", "PySimpleGUI"),
}
PORTS_HABITUELS = {
    "Streamlit": 8501, "Gradio": 7860, "NiceGUI": 8080, "Dash": 8050, "FastAPI": 8000,
    "Flask": 5000, "Quart": 5000, "Sanic": 8000, "Bottle": 8080, "aiohttp": 8080, "Eel": 8000,
    "Tornado": 8888, "FastHTML": 5001, "Panel": 5006,
}
BIBLIOTHEQUES_CLI = ("argparse", "optparse", "click", "typer", "fire", "tyro", "docopt", "absl")

# Nom d'import -> nom du paquet à installer, quand ils diffèrent.
PAQUETS = {
    "cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "skimage": "scikit-image",
    "yaml": "pyyaml", "bs4": "beautifulsoup4", "dotenv": "python-dotenv", "Crypto": "pycryptodome",
    "serial": "pyserial", "usb": "pyusb", "wx": "wxpython", "docx": "python-docx",
    "pptx": "python-pptx", "fitz": "pymupdf", "dateutil": "python-dateutil", "jwt": "pyjwt",
    "telegram": "python-telegram-bot", "discord": "discord.py", "OpenSSL": "pyopenssl",
    "magic": "python-magic", "webview": "pywebview", "win32api": "pywin32", "win32con": "pywin32",
    "win32gui": "pywin32", "win32com": "pywin32", "pythoncom": "pywin32", "gi": "pygobject",
    "ffmpeg": "ffmpeg-python", "speech_recognition": "SpeechRecognition", "git": "gitpython",
    "googleapiclient": "google-api-python-client", "attr": "attrs", "slugify": "python-slugify",
    "jose": "python-jose", "multipart": "python-multipart", "pkg_resources": "setuptools",
    "fasthtml": "python-fasthtml", "whisper": "openai-whisper", "faiss": "faiss-cpu",
    "Levenshtein": "levenshtein", "zmq": "pyzmq", "MySQLdb": "mysqlclient", "nacl": "pynacl",
    "psycopg2": "psycopg2-binary", "ruamel": "ruamel.yaml", "tensorboardX": "tensorboardx",
    "socks": "pysocks", "vlc": "python-vlc", "rembg": "rembg[cpu]", "duckduckgo_search":
    "duckduckgo-search", "pyaudio": "pyaudio", "OpenGL": "pyopengl", "Xlib": "python-xlib",
    "flask_cors": "flask-cors", "flask_sqlalchemy": "flask-sqlalchemy", "pytesseract": "pytesseract",
    "moviepy": "moviepy", "dearpygui": "dearpygui", "markdown": "markdown", "tyro": "tyro",
}

NOMS_PRINCIPAUX = {
    "webui": 42, "app_gradio": 42, "gradio_app": 42, "streamlit_app": 42, "gradio_demo": 38,
    "app": 36, "main": 35, "gui": 36, "ui": 30, "interface": 30, "launch": 46, "run": 28,
    "__main__": 26, "server": 25, "start": 25, "demo": 25, "web": 25, "cli": 24, "index": 20,
    "inference": 22, "infer": 22, "generate": 22, "predict": 20, "game": 25, "bot": 22, "train": 2, "install": -60, "setup": -60,
    "installer": -60, "update": -40, "build": -40, "release": -40,
}

LANGAGES_COMPILES = {
    "Cargo.toml": "Rust", "go.mod": "Go", "pom.xml": "Java", "build.gradle": "Java",
    "build.gradle.kts": "Kotlin", "CMakeLists.txt": "C/C++", "*.sln": "C#", "*.csproj": "C#",
    "pubspec.yaml": "Flutter", "composer.json": "PHP", "Gemfile": "Ruby",
}


# --------------------------------------------------------------------------- lecture


def lire_texte(chemin: Path, limite: int = 2_000_000) -> str:
    """Lit un texte quel que soit son encodage (UTF-8, UTF-16 de PowerShell, latin-1)."""
    try:
        if chemin.stat().st_size > limite:
            return ""
        brut = chemin.read_bytes()
    except OSError:
        return ""
    if brut[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return brut.decode("utf-16", errors="replace")
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        return brut.decode("latin-1")


def lire_toml(chemin: Path) -> dict:
    if tomllib is None or not chemin.exists():
        return {}
    try:
        return tomllib.loads(lire_texte(chemin))
    except tomllib.TOMLDecodeError:
        return {}


def lister(racine: Path, limite: int = 20_000) -> list[Path]:
    """Tous les fichiers utiles, chemins relatifs, du moins profond au plus profond."""
    trouves: list[Path] = []
    for dossier, sous, fichiers in os.walk(racine):
        sous[:] = sorted(d for d in sous if d not in DOSSIERS_IGNORES)
        relatif = Path(dossier).relative_to(racine)
        trouves.extend(relatif / f for f in sorted(fichiers))
        if len(trouves) > limite:
            break
    return sorted(trouves, key=lambda p: len(p.parts))


# --------------------------------------------------------------------------- code Python


class Module:
    """Ce qu'on retient d'un fichier Python."""

    def __init__(self, chemin: Path, code: str):
        self.chemin = chemin
        self.code = code
        self.imports: set[str] = set()  # imports obligatoires (nom complet)
        self.imports_optionnels: set[str] = set()  # sous un try/except ou dans une fonction
        self.garde_main = False
        self.instructions = False  # fait quelque chose dès qu'on l'exécute
        self.appels: set[str] = set()
        self.applications: dict[str, str] = {}  # variable -> Flask / FastAPI / ...
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.arbre = ast.parse(code)
        self._visiter(self.arbre, optionnel=False, niveau_module=True)

    def _visiter(self, noeud: ast.AST, optionnel: bool, niveau_module: bool) -> None:
        for enfant in ast.iter_child_nodes(noeud):
            opt = optionnel
            if isinstance(enfant, (ast.Try, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                opt = True
            if isinstance(enfant, ast.If):
                test = ast.dump(enfant.test)
                if "'__name__'" in test and "__main__" in test:
                    self.garde_main = True
                elif "TYPE_CHECKING" in test or "platform" in test or "'os'" in test:
                    opt = True
            cible = self.imports_optionnels if opt else self.imports
            if isinstance(enfant, ast.Import):
                cible.update(a.name for a in enfant.names)
            elif isinstance(enfant, ast.ImportFrom):
                prefixe = "." * enfant.level + (enfant.module or "")
                cible.add(prefixe)
                cible.update(f"{prefixe}.{a.name}".replace("..", ".") if enfant.module is None
                             else f"{prefixe}.{a.name}" for a in enfant.names)
            elif isinstance(enfant, ast.Call):
                fonction = enfant.func
                if isinstance(fonction, ast.Attribute):
                    self.appels.add(fonction.attr)
                    if isinstance(fonction.value, ast.Name):
                        self.appels.add(f"{fonction.value.id}.{fonction.attr}")
                elif isinstance(fonction, ast.Name):
                    self.appels.add(fonction.id)
            elif isinstance(enfant, ast.Assign) and isinstance(enfant.value, ast.Call):
                appele = enfant.value.func
                nom = appele.attr if isinstance(appele, ast.Attribute) else getattr(appele, "id", "")
                if nom in ("Flask", "FastAPI", "Quart", "Sanic", "create_app", "make_app"):
                    for cible_affectee in enfant.targets:
                        if isinstance(cible_affectee, ast.Name):
                            self.applications[cible_affectee.id] = nom
            if niveau_module and isinstance(enfant, (ast.Expr, ast.For, ast.While, ast.With)):
                if not (isinstance(enfant, ast.Expr) and isinstance(enfant.value, ast.Constant)):
                    self.instructions = True
            self._visiter(enfant, opt, False)


class CodePython:
    """Tous les modules d'un projet et leurs dépendances mutuelles."""

    def __init__(self, racine: Path, fichiers: list[Path]):
        self.racine = racine
        self.modules: dict[Path, Module] = {}
        for chemin in [f for f in fichiers if f.suffix == ".py" or self._sans_extension(f)][:1500]:
            code = lire_texte(racine / chemin, 1_000_000)
            try:
                self.modules[chemin] = Module(chemin, code)
            except (SyntaxError, ValueError, RecursionError):
                continue
        self.noms_locaux = {p.parts[0] if len(p.parts) > 1 else p.stem for p in self.modules}
        self.noms_locaux |= {p.stem for p in self.modules} | {
            partie for p in self.modules for partie in p.parts[:-1]
        }

    def _sans_extension(self, chemin: Path) -> bool:
        """Un outil comme « googler » : pas de .py, mais une première ligne #!…python."""
        if chemin.suffix or len(chemin.parts) > 2 or chemin.name.startswith("."):
            return False
        try:
            with open(self.racine / chemin, "rb") as f:
                return bool(re.match(rb"#!.*python", f.readline(200)))
        except OSError:
            return False

    def resoudre(self, depuis: Path, nom: str) -> Path | None:
        """Fichier local correspondant à un import, s'il existe."""
        if nom.startswith("."):
            niveau = len(nom) - len(nom.lstrip("."))
            base = depuis.parent
            for _ in range(niveau - 1):
                base = base.parent
            bases, nom = [base], nom.lstrip(".")
        else:
            bases = [depuis.parent, Path("."), Path("src")]
        parties = [p for p in nom.split(".") if p]
        if not parties:
            return None
        for base in bases:
            for candidat in (base.joinpath(*parties).with_suffix(".py"),
                             base.joinpath(*parties, "__init__.py")):
                if candidat in self.modules and candidat != depuis:
                    return candidat
        return None

    def fermeture(self, depart: Path) -> set[Path]:
        """Le fichier et tous les modules locaux qu'il importe, directement ou non."""
        vus, pile = {depart}, [depart]
        while pile:
            courant = pile.pop()
            module = self.modules[courant]
            for nom in module.imports | module.imports_optionnels:
                cible = self.resoudre(courant, nom)
                if cible and cible not in vus:
                    vus.add(cible)
                    pile.append(cible)
        return vus

    def importes_par_d_autres(self) -> set[Path]:
        resultat = set()
        for chemin, module in self.modules.items():
            for nom in module.imports | module.imports_optionnels:
                cible = self.resoudre(chemin, nom)
                if cible:
                    resultat.add(cible)
        return resultat

    def paquets_externes(self, chemins) -> list[str]:
        """Noms d'import extérieurs au projet et à la bibliothèque standard."""
        noms = {
            n.split(".")[0]
            for c in chemins for n in self.modules[c].imports if not n.startswith(".")
        }
        return sorted(
            n for n in noms
            if n and n not in sys.stdlib_module_names and n not in self.noms_locaux and n not in LOGICIELS_HOTES
        )


def _cadre(modules: list[Module]) -> tuple[str, str] | None:
    """La bibliothèque d'interface utilisée, d'après une liste de modules."""
    for nom, resultat in CADRES.items():
        for module in modules:
            for importe in module.imports | module.imports_optionnels:
                if importe == nom or importe.startswith(nom + "."):
                    return resultat
    return None


# --------------------------------------------------------------------------- README, .env, icône


def trouver_readme(racine: Path) -> Path | None:
    candidats = [p for p in racine.iterdir() if p.is_file() and p.name.lower().startswith("readme")]
    ordre = {"readme.md": 0, "readme.fr.md": -1, "readme.rst": 2, "readme.txt": 3}
    return min(candidats, key=lambda p: (ordre.get(p.name.lower(), 5), p.name), default=None)


def description_du_readme(texte: str) -> str:
    texte = re.sub(r"<!--.*?-->|```.*?```", "", texte, flags=re.S)
    for bloc in re.split(r"\n\s*\n", texte):
        bloc = bloc.strip()
        if not bloc or re.match(r"(#|[-*=_]{3,}|[-*+|>]\s?|\d+\.)", bloc):
            continue
        bloc = re.sub(r"^.*\n[-=]{3,}\s*$", "", bloc, flags=re.M)  # titres soulignés
        bloc = re.sub(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])", "", bloc)
        lien = r"\[+([^\[\]]*)\]+(\([^)]*\)|\[[^\]]*\])"
        hors_liens = re.sub(r"<a\b.*?</a>|<[^>]+>|https?://\S+|\W", "", re.sub(lien, "", bloc), flags=re.S)
        if len(hors_liens) < 25:
            continue  # barre de badges ou de liens
        bloc = re.sub(lien, r"\1", bloc)
        bloc = re.sub(r"<[^>]+>|[*`]|\s+", lambda m: " " if m[0].isspace() else "", bloc).strip()
        if len(bloc) >= 25 and bloc.count(" ") >= 3 and not bloc.endswith("==="):
            return bloc if len(bloc) <= 180 else bloc[:177].rsplit(" ", 1)[0] + "…"
    return ""


def commandes_du_readme(texte: str) -> list[str]:
    """Fichiers et modules que le README dit de lancer, dans l'ordre."""
    motif = (r"(?:\bpython(?:3(?:\.\d+)?)?|\bpy|\buv run|streamlit run|chainlit run|gradio)"
             r"(?:\.exe)?\s+(-m\s+)?([\w./\\-]+)")
    resultat = []
    for m in re.finditer(motif, texte):
        cible = m[2].replace("\\", "/").removeprefix("./")
        if m[1]:
            cible = "-m " + cible
        elif not cible.endswith(".py"):
            continue
        if cible not in resultat:
            resultat.append(cible)
    return resultat


SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)", re.I)


# Secrets propres au projet : n'importe quelle valeur aléatoire convient, on la crée nous-mêmes.
SECRET_INTERNE = re.compile(r"SECRET_KEY|JWT|SESSION|COOKIE|ENCRYPT|SALT|CSRF|AUTH_SECRET|APP_KEY|APP_SECRET", re.I)
SECRET_EXTERNE = re.compile(r"CLIENT|API|AWS|STRIPE|GOOGLE|GITHUB|DISCORD|SLACK|TWITTER|ACCESS|WEBHOOK|S3|URL", re.I)


def reglages_env(racine: Path, fichiers: list[Path], python: CodePython | None) -> tuple[list[dict], str]:
    """(réglages attendus, chemin du modèle .env.example ou chaîne vide)"""
    champs: dict[str, dict] = {}
    modele = next(
        (f for f in fichiers if len(f.parts) <= 2 and "docker" not in f.parts and re.fullmatch(
            r"\.?env[._-](example|sample|template|dist|exemple)|\.env\.local\.example"
            r"|(example|sample)\.env", f.name, re.I)), None)
    dossier = ""
    if modele:
        dossier = modele.parent.as_posix()
        aide = []
        for ligne in lire_texte(racine / modele).splitlines():
            ligne = ligne.strip()
            m = re.match(r"(#\s*)?(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", ligne)
            if m and not m[1]:
                valeur = re.sub(r"\s+#.*$", "", m[3]).strip().strip("\"'")
                exemple = bool(re.search(r"your|xxx|<|\.\.\.|changeme|change_me|sk-|_here", valeur, re.I))
                champs[m[2]] = dict(
                    cle=m[2], aide=" ".join(aide), defaut="" if exemple else valeur,
                    exemple=valeur if exemple else "", secret=bool(SECRET.search(m[2])))
                aide = []
            elif ligne.startswith("#") and not m:
                aide.append(ligne.lstrip("# "))
            else:
                aide = []
    if python:
        motif = (r"(?:os\.environ\.get\(|os\.getenv\(|os\.environ\[|(?<![\w.])getenv\()"
                 r"\s*[\"']([A-Z][A-Z0-9_]+)[\"']")
        for chemin, module in python.modules.items():
            if DOSSIERS_DE_TEST & set(chemin.parts):
                continue
            for cle in re.findall(motif, module.code):
                if SECRET.search(cle) and cle not in champs:
                    champs[cle] = dict(cle=cle, aide="", defaut="", exemple="", secret=True)
    for champ in champs.values():
        champ["dossier"] = dossier
        champ["interne"] = bool(SECRET_INTERNE.search(champ["cle"]) and not SECRET_EXTERNE.search(champ["cle"]))
    return list(champs.values()), modele.as_posix() if modele else ""


IA_PYTHON = {"openai", "anthropic", "langchain_openai", "langchain_anthropic", "litellm"}
IA_NODE = {"openai", "@anthropic-ai/sdk", "@langchain/openai", "@langchain/anthropic", "@ai-sdk/openai",
           "@ai-sdk/anthropic"}


def demande_ia(racine: Path, composants: list[dict], entrees: list[dict], python: CodePython | None) -> bool:
    """Le programme principal a-t-il besoin d'OpenAI ou d'Anthropic ? (un usage facultatif ne compte pas)"""
    if not entrees:
        return False
    composant = composants[entrees[0]["composant"]]
    if composant["type"] == "node":
        try:
            paquet = json.loads(lire_texte(racine / composant["dossier"] / "package.json"))
            if IA_NODE & set(paquet.get("dependencies") or {}):
                return True
        except (ValueError, AttributeError):
            pass
    autres = [e for e in entrees if e.get("fichier") and (e is entrees[0] or e["id"] == entrees[0].get("compagnon"))]
    return python is not None and any(
        IA_PYTHON & {i.split(".")[0] for i in python.modules[m].imports}
        or "llama_index.llms.openai" in python.modules[m].imports
        for e in autres for m in python.fermeture(Path(e["fichier"])))


def trouver_icone(racine: Path, fichiers: list[Path]) -> str | None:
    notes = []
    for f in fichiers:
        if len(f.parts) > 5 or f.suffix.lower() not in (".png", ".svg", ".ico", ".webp", ".jpg", ".jpeg"):
            continue
        base = f.stem.lower()
        if {"samples", "examples", "tests", "test"} & set(f.parts):
            continue
        if any(m in base for m in ("badge", "banner", "screenshot", "wordmark", "text")):
            continue
        for rang, mot in enumerate(("logo", "icon", "favicon")):
            if mot in base:
                try:
                    taille = (racine / f).stat().st_size
                except OSError:
                    continue
                if 200 < taille < 2_000_000:
                    exact = 0 if base in ("logo", "icon", "favicon", "app_icon", "app-icon") else 1
                    notes.append((exact, len(f.parts), rang, f.as_posix()))
    return min(notes)[3] if notes else None


# --------------------------------------------------------------------------- dépendances Python


def version_python(dossier: Path, readme: str, pyproject: dict) -> str:
    """Choisit une version de Python : la contrainte du projet, sinon ce que dit le README."""
    preferees = ["3.11", "3.12", "3.10", "3.13", "3.9", "3.14", "3.8"]
    contrainte = str(pyproject.get("project", {}).get("requires-python", ""))
    if not contrainte:
        poetry = pyproject.get("tool", {}).get("poetry", {}).get("dependencies", {})
        contrainte = str(poetry.get("python", "")) if isinstance(poetry, dict) else ""
    if not contrainte:
        m = re.search(r"python_requires\s*=\s*[\"']?([^\"'\n]+)", lire_texte(dossier / "setup.py")
                      + "\n" + lire_texte(dossier / "setup.cfg"))
        contrainte = m[1] if m else ""

    conseil = ""
    for nom in (".python-version", "runtime.txt"):
        m = re.search(r"3\.\d+", lire_texte(dossier / nom))
        if m:
            conseil = m[0]
            break
    if not conseil:
        sources = readme
        for nom in ("environment.yml", "environment.yaml", "Dockerfile"):
            sources += "\n" + lire_texte(dossier / nom)
        m = re.search(r"python\s*(?:==?|:)\s*(3\.\d+)", sources, re.I)
        conseil = m[1] if m else ""
    if conseil in preferees and compatible(conseil, contrainte):
        return conseil
    return next((v for v in preferees if compatible(v, contrainte)), "3.11")


def compatible(version: str, contrainte: str) -> bool:
    """Évalue une contrainte du type « >=3.9,<3.13 » ou « ^3.10 » (premier choix si « || »)."""
    v = tuple(int(x) for x in version.split("."))
    for morceau in re.split(r"[,\s]+", re.sub(r"([<>=!~^]+)\s+", r"\1", contrainte.split("||")[0])):
        m = re.match(r"([<>=!~^]*)v?(\d+(?:\.\d+)*)", morceau)
        if not m:
            continue
        complete = tuple(int(x) for x in m[2].split("."))
        borne = complete[:2] if len(complete) > 1 else (complete[0], 0)
        operateur = m[1] or "=="
        if operateur in (">=", "^", "~=") and v < borne:
            return False
        if operateur == ">" and (v < borne or (v == borne and len(complete) < 3)):
            return False
        if operateur == "<" and not (v < borne or (v == borne and len(complete) > 2 and complete[2])):
            return False
        if operateur == "<=" and v > borne:
            return False
        if operateur in ("==", "~", "===") and len(complete) > 1 and v != borne:
            return False
    return True


def dependances_python(dossier: Path, pyproject: dict) -> dict:
    """D'où viennent les dépendances : fichiers requirements, projet installable, conda…"""
    fichiers = [n for n in ("requirements.txt", "requirement.txt", "requirements/base.txt",
                            "requirements/requirements.txt", "requirements/main.txt",
                            "requirements/prod.txt", "requirements/common.txt") if (dossier / n).is_file()][:1]
    if not fichiers:
        autres = sorted(p.name for p in dossier.glob("requirements*.txt")
                        if not re.search(r"dev|test|doc|lint|build", p.name, re.I))
        fichiers = autres[:1]
    projet = pyproject.get("project", {})
    poetry = pyproject.get("tool", {}).get("poetry", {})
    installable = bool((dossier / "setup.py").is_file() or projet.get("name")
                       or (poetry and poetry.get("package-mode", True)))
    paquets: list[str] = []
    if not fichiers:
        paquets = list(projet.get("dependencies", []) or [])
        for nom, spec in (poetry.get("dependencies", {}) or {}).items():
            if nom.lower() == "python":
                continue
            version = spec.get("version", "") if isinstance(spec, dict) else spec
            if isinstance(version, str) and re.match(r"[<>=!]", version):
                paquets.append(nom + version.replace(" ", ""))
            elif isinstance(version, str) and re.match(r"[\^~]\d", version):
                paquets.append(f"{nom}>={version[1:]}")
            else:
                paquets.append(nom)
        if not paquets:
            pipfile = lire_toml(dossier / "Pipfile").get("packages", {})
            paquets = [n + (s if isinstance(s, str) and s != "*" else "") for n, s in pipfile.items()]
        if not paquets:
            for nom in ("environment.yml", "environment.yaml"):
                paquets = paquets or _paquets_conda(lire_texte(dossier / nom))
    scripts = {**(projet.get("scripts") or {}), **{
        n: s for n, s in (poetry.get("scripts") or {}).items() if isinstance(s, str)}}
    return dict(fichiers=fichiers, paquets=paquets, installable=installable, scripts=scripts,
                scripts_graphiques=projet.get("gui-scripts") or {})


def _paquets_conda(texte: str) -> list[str]:
    paquets, dans_deps, dans_pip = [], False, False
    ignores = {"python", "pip", "cudatoolkit", "pytorch-cuda", "cuda", "mkl", "conda", "git", "nodejs"}
    for ligne in texte.splitlines():
        if re.match(r"dependencies\s*:", ligne):
            dans_deps = True
            continue
        if dans_deps and re.match(r"\S", ligne) and not ligne.startswith("-"):
            dans_deps = False
        m = re.match(r"(\s*)-\s*(.+?)\s*(#.*)?$", ligne)
        if not (dans_deps and m):
            continue
        valeur = m[2].strip("\"'")
        if valeur.rstrip(":") == "pip" and valeur.endswith(":"):
            dans_pip = True
        elif dans_pip:
            paquets.append(valeur)
        else:
            valeur = valeur.split("::")[-1]
            nom, version = (re.match(r"([\w.-]+)\s*[=<> ]*([\d.]*)", valeur) or [None, "", ""])[1:3]
            if nom and nom not in ignores:
                nom = {"pytorch": "torch", "opencv": "opencv-python"}.get(nom, nom)
                paquets.append(f"{nom}=={version}" if version.count(".") == 2 else nom)
    return paquets


# --------------------------------------------------------------------------- composant Python


def _analyser_python(racine: Path, fichiers: list[Path], readme: str, nom_projet: str):
    declarations = [f for f in fichiers if re.fullmatch(
        r"requirements?.*\.txt|pyproject\.toml|setup\.py|Pipfile|environment\.ya?ml", f.name)
        and not DOSSIERS_DE_TEST & set(f.parts)]
    base = Path(".")
    if declarations and len(declarations[0].parts) > 1 and len(declarations[0].parts) <= 3:
        base = declarations[0].parent
        if base.name == "requirements":
            base = base.parent
        if any(f.suffix == ".py" and len(f.parts) == 1 for f in fichiers):
            base = Path(".")
    internes = [f.relative_to(base) for f in fichiers if base == Path(".") or base in f.parents]
    dossier = racine / base
    python = CodePython(dossier, internes)
    carnets = [f for f in internes if f.suffix == ".ipynb"]
    if not python.modules and not carnets:
        return None

    pyproject = lire_toml(dossier / "pyproject.toml")
    deps = dependances_python(dossier, pyproject)
    if not deps["fichiers"] and not deps["paquets"] and base == Path(".") and declarations:
        # requirements rangé dans un sous-dossier alors que le code est à la racine
        exigences = [f for f in declarations if f.name.startswith("requirement")
                     and not (DOSSIERS_SECONDAIRES & set(f.parts))]
        exigences.sort(key=lambda f: (f.parts[0] != "requirements", len(f.parts), f.name != "requirements.txt"))
        if exigences:
            deps["fichiers"] = [exigences[0].as_posix()]
    entrees = _entrees_python(python, deps, commandes_du_readme(readme), nom_projet)
    if not entrees and carnets:
        entrees = [dict(
            id="jupyter", titre="Notebooks", genre="web", cadre="Jupyter", score=10, port=8888,
            commande=["{python}", "-m", "jupyterlab", "--no-browser", "--ServerApp.token=",
                      "--ServerApp.password=", "--ServerApp.ip=127.0.0.1", "--port={port}",
                      "--ServerApp.tornado_settings={'headers':{'Content-Security-Policy':''}}"],
        )]
        deps["paquets"] = deps["paquets"] + ["jupyterlab"]

    code_utile = [c for c in python.modules if not (DOSSIERS_DE_TEST & set(c.parts))
                  and c.name not in ("setup.py", "conftest.py")]
    principaux = [Path(e["fichier"]) for e in entrees if e.get("fichier")]
    importes_par_entrees = {m for p in principaux for m in python.fermeture(p)}
    declare = bool(deps["fichiers"] or deps["paquets"])
    composant = dict(
        type="python", dossier=base.as_posix(), python=version_python(dossier, readme, pyproject),
        # Sans liste de dépendances, on la déduit des imports ; sinon on ne vérifie que les
        # fichiers réellement lancés (le reste est souvent facultatif).
        imports=python.paquets_externes(importes_par_entrees if declare else code_utile),
        ffmpeg=bool(re.search(r"\bffmpeg\b", readme, re.I)) or any(
            {"pydub", "whisper", "ffmpeg", "yt_dlp", "faster_whisper"}
            & {i.split(".")[0] for i in python.modules[c].imports | python.modules[c].imports_optionnels}
            for c in code_utile),
        **{k: deps[k] for k in ("fichiers", "paquets", "installable")},
    )
    return composant, entrees, python


def _entrees_python(python: CodePython, deps: dict, readme: list[str], nom_projet: str) -> list[dict]:
    entrees: list[dict] = []
    importes = python.importes_par_d_autres()
    couverts: set[Path] = set()

    if Path("manage.py") in python.modules:
        entrees.append(dict(
            id="manage.py", titre="Site", genre="web", cadre="Django", score=120, port=8000,
            fichier="manage.py", preparation=[["{python}", "manage.py", "migrate", "--noinput"]],
            commande=["{python}", "manage.py", "runserver", "--noreload", "127.0.0.1:{port}"]))
        couverts.add(Path("manage.py"))

    for graphique, scripts in ((False, deps["scripts"]), (True, deps["scripts_graphiques"])):
        for nom, cible in list(scripts.items())[:6]:
            module = cible.split(":")[0].strip()
            fichier = python.resoudre(Path("_"), module)
            genre, cadre = ("bureau" if graphique else "formulaire"), "Commande"
            if fichier:
                couverts.add(fichier)
                paquet_main = fichier.parent / "__main__.py"
                couverts.add(paquet_main)
                direct = _cadre([python.modules[fichier]])
                if direct and not graphique:
                    genre, cadre = direct
            entree = dict(
                id=f"cmd-{nom}", titre=nom, genre=genre, cadre=cadre, score=70 - 3 * len(entrees),
                commande=["{bin}/" + nom + "{exe}"], sonde=dict(mode="fonction", cible=cible))
            if nom.lower().replace("-", "_") == nom_projet.lower().replace("-", "_"):
                entree["score"] += 15
            if fichier:
                entree["fichier"] = fichier.as_posix()
                entree["formulaire"] = champs_depuis_code(python.modules[fichier].arbre)
            entrees.append(entree)

    for chemin, module in python.modules.items():
        dossiers = set(chemin.parts[:-1])
        if (chemin in couverts or DOSSIERS_DE_TEST & dossiers
                or chemin.name in ("setup.py", "conftest.py", "__init__.py", "manage.py")
                or chemin.name.startswith("test_") or chemin.stem.endswith("_test")):
            continue
        if LOGICIELS_HOTES & {i.split(".")[0] for i in module.imports}:
            continue
        direct = _cadre([module])
        app_web = module.applications
        if not (module.garde_main or module.instructions or app_web):
            continue
        if not module.garde_main and chemin in importes and not (app_web and direct):
            continue
        tous = [python.modules[m] for m in python.fermeture(chemin)]
        cadre = direct or _cadre(tous)
        appels = set().union(*(m.appels for m in tous))
        entree = dict(id=chemin.as_posix(), titre=chemin.name, fichier=chemin.as_posix())
        cible = chemin.as_posix()
        script = ["{python}", cible]
        sonde = dict(mode="script", cible=cible)
        if chemin.name == "__main__.py" and len(chemin.parts) > 1:
            parties = chemin.parent.parts
            parties = parties[1:] if parties[0] == "src" and len(parties) > 1 else parties
            script = ["{python}", "-m", ".".join(parties)]
            sonde = dict(mode="module", cible=".".join(parties))
            entree["titre"] = parties[-1]

        note = NOMS_PRINCIPAUX.get(chemin.stem.lower(), 0)
        if re.match(r"(install|setup|update|upgrade|uninstall)[_-]", chemin.stem.lower()):
            note = -60
        if chemin.stem.lower().replace("-", "_") == nom_projet.lower().replace("-", "_"):
            note += 32
        noms_readme = {cible, chemin.name, "-m " + ".".join(chemin.with_suffix("").parts),
                       "-m " + ".".join(chemin.parent.parts)}
        for rang, commande in enumerate(readme):
            if commande in noms_readme:
                note += max(10, 36 - 7 * rang)
                break
        note += 15 if module.garde_main else 0
        note += 10 if len(chemin.parts) == 1 else 0
        note -= 12 * (len(chemin.parts) - 1)
        note -= 20 if DOSSIERS_SECONDAIRES & dossiers else 0
        note -= 15 if chemin in importes else 0

        cli = next((b for b in BIBLIOTHEQUES_CLI for i in module.imports | module.imports_optionnels
                    if i.split(".")[0] == b), None)
        formulaire = champs_depuis_code(module.arbre)
        # Les options sont parfois définies dans un module voisin : la sonde ira les y chercher.
        cli_voisin = cli or any(
            {"parse_args", "parse_known_args"} & m.appels
            or {i.split(".")[0] for i in m.imports} & {"click", "typer", "fire"} for m in tous)
        if cadre:
            genre, nom_cadre = cadre
            entree.update(genre=genre, cadre=nom_cadre, commande=script,
                          port=PORTS_HABITUELS.get(nom_cadre))
            note += 32 if genre == "web" else 22
            demarre = {"run", "launch", "serve", "start", "run_app", "mainloop", "exec", "exec_",
                       "listen", "start_server"} & appels
            if nom_cadre == "Streamlit":
                if not direct or (chemin.parent.name == "pages"):
                    continue
                entree["commande"] = [
                    "{python}", "-m", "streamlit", "run", cible, "--server.headless=true",
                    "--server.port={port}", "--server.address=127.0.0.1",
                    "--browser.gatherUsageStats=false"]
            elif nom_cadre == "Chainlit":
                entree["commande"] = ["{python}", "-m", "chainlit", "run", cible, "--headless",
                                      "--port", "{port}"]
            elif nom_cadre == "FastAPI" and "uvicorn.run" not in appels:
                if not app_web:
                    continue
                variable = next((v for v, n in app_web.items() if n == "FastAPI"), next(iter(app_web)))
                module_uvicorn = ".".join(chemin.with_suffix("").parts)
                entree["commande"] = ["{python}", "-m", "uvicorn", f"{module_uvicorn}:{variable}",
                                      "--port", "{port}"]
                entree["paquets"] = ["uvicorn[standard]"]
                sonde = None
            elif nom_cadre in ("Flask", "Quart") and not demarre:
                if not app_web:
                    continue
                entree["commande"] = ["{python}", "-m", nom_cadre.lower(), "--app", cible.removesuffix(".py"), "run",
                                      "--port", "{port}"]
                sonde = None
            elif nom_cadre == "Panel" and not demarre:
                entree["commande"] = ["{python}", "-m", "panel", "serve", cible, "--port", "{port}"]
            if cli_voisin and sonde and entree["commande"] == script:
                entree.update(sonde=sonde, formulaire=formulaire)
        elif cli_voisin:
            entree.update(genre="formulaire", cadre="Script", commande=script, sonde=sonde,
                          formulaire=formulaire)
            note += 12
        else:
            entree.update(genre="console", cadre="Script", commande=script)
            if "sys.argv" in module.code:
                entree["arguments"] = True
        entree["score"] = note
        entrees.append(entree)

    entrees.sort(key=lambda e: -e["score"])
    if entrees:
        meilleur = entrees[0]["score"]
        entrees = [e for e in entrees if e["score"] > (20 if meilleur >= 50 else 0)][:8]
    return entrees


# --------------------------------------------------------------------------- composants Node


CADRES_NODE = {
    "next": ("Next.js", 3000), "nuxt": ("Nuxt", 3000), "vite": ("Vite", 5173),
    "react-scripts": ("React", 3000), "@angular/cli": ("Angular", 4200), "astro": ("Astro", 4321),
    "gatsby": ("Gatsby", 8000), "@vue/cli-service": ("Vue", 8080), "parcel": ("Parcel", 1234),
    "@nestjs/core": ("NestJS", 3000), "express": ("Express", 3000), "fastify": ("Fastify", 3000),
    "koa": ("Koa", 3000), "hono": ("Hono", 3000), "webpack-dev-server": ("Webpack", 8080),
    "http-server": ("Node.js", 8080), "live-server": ("Node.js", 8080), "serve": ("Node.js", 3000),
}


def _analyser_node(racine: Path, manifeste: Path) -> tuple[dict, list[dict]] | None:
    dossier = manifeste.parent
    try:
        paquet = json.loads(lire_texte(racine / manifeste))
    except ValueError:
        return None
    if not isinstance(paquet, dict):
        return None
    scripts = {k: v for k, v in (paquet.get("scripts") or {}).items() if isinstance(v, str)}
    deps = {**(paquet.get("dependencies") or {}), **(paquet.get("devDependencies") or {})}
    prefixe = "" if dossier == Path(".") else dossier.as_posix() + "/"
    entrees = []

    def genre_du_script(contenu: str) -> tuple[str, str, int | None]:
        if "electron" in deps or "tauri" in contenu:
            return "bureau", "Electron", None
        for nom, (affiche, port) in CADRES_NODE.items():
            if nom in deps or re.search(rf"\b{re.escape(nom)}\b", contenu):
                return "web", affiche, port
        principal = re.search(r"([\w./-]+\.(?:js|mjs|cjs|ts))", contenu)
        code = lire_texte(racine / dossier / principal[1]) if principal else ""
        if re.search(r"createServer|\.listen\(", code):
            return "web", "Node.js", 3000
        return "console", "Node.js", None

    # « start » attend parfois un site déjà compilé : dans ce cas « dev » marche tout de suite.
    depart = scripts.get("start", "")
    a_compiler = re.search(r"next start|nuxt start|nuxt preview|vite preview|\bserve\b|dist/|build/|\.output", depart)
    ordre = ["dev", "start"] if (a_compiler or not depart) else ["start", "dev"]
    ordre += ["develop", "serve", "preview"]
    choisi = next((s for s in ordre if s in scripts), None)
    if choisi:
        genre, cadre, port = genre_du_script(scripts[choisi])
        entrees.append(dict(
            id=f"{prefixe}npm-{choisi}", titre=paquet.get("name") or choisi, genre=genre, cadre=cadre,
            port=port, commande=["{node}", "{npm}", "run", choisi], score=60 + 22 * (genre == "web")))
    binaires = paquet.get("bin") or {}
    if isinstance(binaires, str):
        binaires = {str(paquet.get("name", "cli")).split("/")[-1]: binaires}
    for nom, cible in list(binaires.items())[:4]:
        entrees.append(dict(
            id=f"{prefixe}bin-{nom}", titre=nom, genre="formulaire", cadre="Commande", score=55,
            commande=["{node}", str(cible)], sonde=dict(mode="aide")))
    principal = paquet.get("main")
    if not entrees and isinstance(principal, str) and (racine / dossier / principal).is_file():
        genre, cadre, port = genre_du_script(f"node {principal}")
        if genre != "console" or not paquet.get("exports"):
            entrees.append(dict(id=f"{prefixe}main", titre=principal, genre=genre, cadre=cadre,
                                port=port, commande=["{node}", principal], score=40))
    if not entrees:
        return None
    gestionnaire = "npm"
    for verrou, nom in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn")):
        if (racine / dossier / verrou).is_file():
            gestionnaire = nom
    precise = re.match(r"(pnpm|yarn)@(\d[\w.-]*)", str(paquet.get("packageManager", "")))
    if precise:
        gestionnaire = f"{precise[1]}@{precise[2]}"
    return dict(
        type="node", dossier=dossier.as_posix(), gestionnaire=gestionnaire,
        compiler="build" in scripts and any(e["id"].split("/")[-1].startswith("bin-") for e in entrees),
    ), entrees


# --------------------------------------------------------------------------- point d'entrée


def description_officielle(racine: Path) -> str:
    """La phrase de présentation écrite par l'auteur dans pyproject.toml ou package.json."""
    pyproject = lire_toml(racine / "pyproject.toml")
    texte = (pyproject.get("project", {}).get("description")
             or pyproject.get("tool", {}).get("poetry", {}).get("description"))
    if not texte:
        try:
            texte = json.loads(lire_texte(racine / "package.json") or "{}").get("description")
        except (ValueError, AttributeError):
            texte = ""
    return texte if isinstance(texte, str) and 15 <= len(texte) <= 200 else ""


def analyser(racine: Path, nom_archive: str = "") -> dict:
    fichiers = lister(racine)
    readme_chemin = trouver_readme(racine)
    readme = lire_texte(readme_chemin) if readme_chemin else ""
    nom = re.sub(r"-(main|master|develop|dev|HEAD|v?\d+(\.\d+)*|[0-9a-f]{40})$", "", nom_archive or racine.name) or "Projet"

    composants: list[dict] = []
    entrees: list[dict] = []
    python = None

    def ajouter(composant: dict, nouvelles: list[dict]) -> None:
        for entree in nouvelles:
            entree["composant"] = len(composants)
        composants.append(composant)
        entrees.extend(nouvelles)

    resultat = _analyser_python(racine, fichiers, readme, nom)
    if resultat:
        composant, nouvelles, python = resultat
        if nouvelles:
            ajouter(composant, nouvelles)

    manifestes = [f for f in fichiers if f.name == "package.json" and len(f.parts) <= 3
                  and not (DOSSIERS_SECONDAIRES & set(f.parts))]
    trouves = 0
    for manifeste in manifestes:
        if trouves and (manifestes[0].parts == ("package.json",) or trouves >= 2):
            break
        analyse = _analyser_node(racine, manifeste)
        if analyse and entrees and not any(
                e["genre"] == "web" or e["id"].split("/")[-1].startswith("bin-") for e in analyse[1]):
            continue  # simple outillage à côté du vrai programme
        if analyse:
            ajouter(*analyse)
            trouves += 1

    if not entrees:
        pages = [f for f in fichiers if f.name.lower() in ("index.html", "index.htm") and len(f.parts) <= 3
                 and not DOSSIERS_SECONDAIRES & set(f.parts)]
        if not pages:
            html = [f for f in fichiers if f.suffix.lower() == ".html" and len(f.parts) == 1]
            pages = html[:1]
        if not pages and (racine / "dist/index.html").is_file():
            pages = [Path("dist/index.html")]
        if pages:
            page = pages[0]
            ajouter(dict(type="statique", dossier=page.parent.as_posix()), [dict(
                id="site", titre="Page", genre="web", cadre="Page web", score=50,
                page="" if page.name.lower() == "index.html" else page.name,
                commande=["{juice}", "--servir", "{port}"])])
        else:
            executables = [f for f in fichiers if f.suffix.lower() == ".exe" and len(f.parts) <= 2
                           and not re.search(r"unins|setup|crash|redist", f.name, re.I)]
            if executables and os.name == "nt":
                ajouter(dict(type="executable", dossier="."), [dict(
                    id=e.as_posix(), titre=e.name, genre="bureau", cadre="Programme", score=50 - i,
                    commande=["{projet}/" + e.as_posix()]) for i, e in enumerate(executables[:4])])

    entrees.sort(key=lambda e: -e["score"])
    # Projet « backend + frontend » : ouvrir le site démarre aussi le serveur dont il dépend.
    sites = [e for e in entrees if e["genre"] == "web"]
    dossiers = {composants[e["composant"]]["dossier"] for e in sites}
    if len(dossiers) > 1:
        devant = next((e for e in sites if re.search(
            r"front|client|web|ui", composants[e["composant"]]["dossier"], re.I)), None)
        derriere = next((e for e in sites if devant and e["composant"] != devant["composant"]), None)
        if devant and derriere:
            devant["compagnon"] = derriere["id"]
            entrees.remove(devant)
            entrees.insert(0, devant)

    avertissements = []
    if (racine / ".gitmodules").is_file():
        avertissements.append(
            "Ce projet utilise des sous-projets que GitHub ne met pas dans le zip. "
            "Certaines fonctions peuvent manquer.")
    langage = ""
    programmes = [c for c in composants if c["type"] in ("statique", "node")]
    if not entrees or (not programmes and entrees[0]["score"] < 40):
        for motif, nom_langage in LANGAGES_COMPILES.items():
            if any(len(f.parts) <= 2 and f.match(motif) for f in fichiers):
                langage = nom_langage
                break
    if langage:  # les quelques scripts trouvés ne sont que de l'outillage
        composants, entrees = [], []

    # Logiciel de bureau (Electron, Tauri) : la version publiée par l'auteur vaut mieux que le code source.
    de_bureau = any(e.get("cadre") == "Electron" for e in entrees) or any("src-tauri" in f.parts[:3] for f in fichiers)

    env, env_modele = reglages_env(racine, fichiers, python)
    return dict(
        nom=joli_nom(nom), description=description_officielle(racine) or description_du_readme(readme), langage=langage, de_bureau=de_bureau,
        readme=readme_chemin.name if readme_chemin else None, icone=trouver_icone(racine, fichiers),
        composants=composants, entrees=entrees, env=env, env_modele=env_modele,
        ia=demande_ia(racine, composants, entrees, python),
        avertissements=avertissements,
    )


def joli_nom(nom: str) -> str:
    if len(nom) <= 8 and re.search(r"-\w{1,3}$", nom):  # « yt-dlp », « so-vits » : un sigle, pas une phrase
        return nom
    mots = re.split(r"[-_\s]+", nom.strip())
    return " ".join(m if any(c.isupper() for c in m) else m[:1].upper() + m[1:] for m in mots if m)
