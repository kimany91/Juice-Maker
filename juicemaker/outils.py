"""Dossiers de Juice Maker, outils portables (uv, Node) et gestion des processus.

Tout ce que Juice Maker télécharge vit dans un seul dossier (%LOCALAPPDATA%\\JuiceMaker une fois
installé, la racine du dépôt en développement) :
    data/outils   uv, Python et Node portables
    data/cache    caches de téléchargement (partagés entre les apps)
    apps/<id>     un projet : son code, son environnement, ses modèles
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import platform
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import urllib.request
import zipfile
from pathlib import Path

WINDOWS = os.name == "nt"
INSTALLE = bool(getattr(sys, "frozen", False))  # version empaquetée par PyInstaller
EMBARQUE = Path(getattr(sys, "_MEIPASS", "")) / "embarque" if INSTALLE else None  # voir installeur/preparer.py


def _racine() -> Path:
    if os.environ.get("JUICE_RACINE"):
        return Path(os.environ["JUICE_RACINE"]).resolve()
    if INSTALLE and WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "JuiceMaker"
    if INSTALLE:
        return Path.home() / ".juicemaker"
    return Path(__file__).resolve().parent.parent


RACINE = _racine()
DONNEES = RACINE / "data"
OUTILS = DONNEES / "outils"
CACHE = DONNEES / "cache"
APPS = RACINE / "apps"

EXE = ".exe" if WINDOWS else ""
VERSION_UV = "0.14.0"
SANS_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_verrou_outils, _verrou_python = threading.Lock(), threading.Lock()


class ErreurJuice(Exception):
    """Erreur dont le message est destiné à être montré tel quel à l'utilisateur."""


def preparer_dossiers() -> None:
    for dossier in (OUTILS, CACHE, APPS):
        dossier.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- téléchargements


def telecharger(url: str) -> bytes:
    requete = urllib.request.Request(url, headers={"User-Agent": "juice-maker"})
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            return reponse.read()
    except OSError as erreur:
        raise ErreurJuice(
            f"Téléchargement impossible ({url}). Vérifie ta connexion internet. Détail : {erreur}"
        ) from erreur


def telecharger_fichier(url: str, cible: Path, continuer=lambda: True, maximum: int = 12 << 30) -> None:
    """Télécharge un gros fichier directement sur le disque."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    partiel = cible.with_name(cible.name + ".partiel")
    requete = urllib.request.Request(url, headers={"User-Agent": "juice-maker"})
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse, open(partiel, "wb") as f:
            taille = int(reponse.headers.get("Content-Length") or 0)
            if taille > min(maximum, shutil.disk_usage(cible.parent).free - 500_000_000):
                raise ErreurJuice(f"{cible.name} est trop gros pour la place disponible.")
            while bloc := reponse.read(1 << 20):
                if not continuer():
                    raise ErreurJuice("Téléchargement annulé.")
                f.write(bloc)
        os.replace(partiel, cible)
    except OSError as erreur:
        raise ErreurJuice(f"Téléchargement impossible : {cible.name} ({erreur})") from erreur
    finally:
        partiel.unlink(missing_ok=True)


def verifier_empreinte(contenu: bytes, attendue: str, nom: str) -> None:
    if hashlib.sha256(contenu).hexdigest() != attendue.strip().lower():
        raise ErreurJuice(f"Le fichier {nom} téléchargé est abîmé. Réessaie.")


def _architecture() -> str:
    machine = platform.machine().lower()
    return "arm64" if machine in ("arm64", "aarch64") else "x64"


def uv() -> str:
    """Chemin de uv, l'outil qui gère Python et les dépendances. Livré avec l'app, ou téléchargé.

    Jamais celui déjà présent sur l'ordinateur : trop ancien, il refuse nos options.
    """
    if EMBARQUE and (EMBARQUE / f"uv{EXE}").exists():
        return str(EMBARQUE / f"uv{EXE}")
    with _verrou_outils:
        local = OUTILS / f"uv{EXE}"
        if local.exists():
            return str(local)
        arch = "aarch64" if _architecture() == "arm64" else "x86_64"
        if WINDOWS:
            nom = f"uv-{arch}-pc-windows-msvc.zip"
        elif sys.platform == "darwin":
            nom = f"uv-{arch}-apple-darwin.tar.gz"
        else:
            nom = f"uv-{arch}-unknown-linux-gnu.tar.gz"
        base = f"https://github.com/astral-sh/uv/releases/download/{VERSION_UV}/"
        contenu = telecharger(base + nom)
        verifier_empreinte(contenu, telecharger(base + nom + ".sha256").decode().split()[0], nom)
        OUTILS.mkdir(parents=True, exist_ok=True)
        if WINDOWS:
            with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
                binaire = archive.read(next(n for n in archive.namelist() if n.endswith("uv.exe")))
        else:
            with tarfile.open(fileobj=io.BytesIO(contenu)) as archive:
                membre = next(m for m in archive.getmembers() if m.name.endswith("/uv"))
                binaire = archive.extractfile(membre).read()
        local.write_bytes(binaire)
        local.chmod(0o755)
        return str(local)


def creer_env_python(dossier: Path, version: str, executer) -> None:
    """Crée un environnement Python isolé, et s'assure qu'il démarre. executer(*commande, tolerer=…) lance une commande.

    « uv venv » passe par un lien de dossier (cpython-3.11-…) que Windows refuse parfois de suivre
    (erreur 448, RedirectionGuard). On vise donc le vrai dossier (cpython-3.11.9-…), sans ce lien.
    Un antivirus ou Windows peut aussi bloquer un des programmes : on essaie alors d'autres façons de faire.
    """
    def par_venv(python: Path) -> None:
        executer(python, "-m", "venv", "--without-pip", dossier, tolerer=True)

    def par_uv(python: Path) -> None:  # son lanceur est un autre programme que celui de Python
        executer(uv(), "venv", "--no-config", "--no-project", "--python", python, dossier, tolerer=True)

    def par_copie(python: Path) -> None:  # sans lanceur du tout : le vrai Python, à côté de ses DLL
        par_venv(python)
        (dossier / "Scripts").mkdir(parents=True, exist_ok=True)
        for fichier in [*python.parent.glob("python*.exe"), *python.parent.glob("*.dll")]:
            shutil.copy2(fichier, dossier / "Scripts")
        (dossier / "pyvenv.cfg").write_text(f"home = {python.parent}\ninclude-system-site-packages = false\nversion = {version}\n", encoding="utf-8")

    env = dossier / ("Scripts/python.exe" if WINDOWS else "bin/python")
    pannes: list[str] = []
    for source, facons in ((python_uv, (par_venv, par_uv, par_copie)), (python_officiel, (par_venv, par_copie))):
        if source is python_officiel and not WINDOWS:
            break
        try:
            python = source(version, executer)
        except (ErreurJuice, OSError) as erreur:
            pannes.append(str(erreur))
            continue
        for facon in facons if WINDOWS else facons[:2]:
            supprimer_dossier(dossier)
            try:
                facon(python)
            except OSError as erreur:
                pannes.append(str(erreur))
                continue
            if not (panne := panne_python(env)):
                return
            pannes.append(panne)
    raise ErreurJuice(f"Python {version} n'arrive pas à démarrer sur ce PC, malgré plusieurs essais. " + (pannes[0] if pannes else ""))


def panne_python(python: Path) -> str:
    """Pourquoi ce Python ne démarre pas, ou "" s'il marche. On demande à uv : c'est lui qui s'en sert ensuite."""
    if not python.exists():
        return f"Le fichier {python.name} a disparu, peut-être retiré par l'antivirus."
    try:
        essai = subprocess.run([uv(), "pip", "list", "--no-config", "--no-cache", "--python", str(python)], env=env_de_base(), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=SANS_CONSOLE, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as erreur:
        return str(erreur)
    if not essai.returncode:
        return ""
    lignes = [l.strip() for l in essai.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
    return " ".join(lignes[1:] or lignes)[:500] or f"code {essai.returncode}"


def python_uv(version: str, executer) -> Path:
    """Le Python portable que uv télécharge."""
    def installe() -> Path | None:
        trouves = [d / ("python.exe" if WINDOWS else "bin/python3") for d in (OUTILS / "python").glob(f"cpython-{version}.*")]
        trouves = [p for p in trouves if p.exists()]
        return max(trouves, key=lambda p: int(re.search(r"cpython-\d+\.\d+\.(\d+)", str(p))[1]), default=None)

    with _verrou_python:
        python = installe()
        abime = bool(python and panne_python(python))
        if not python or abime:
            # Peut finir en erreur parce que le lien est refusé, alors que Python est bien là.
            options = ["--no-registry"] if WINDOWS else []
            executer(uv(), "python", "install", "--no-bin", "--no-config", *(["--reinstall"] if abime else []), *options, version, tolerer=True)
            python = installe()
        if not python:
            executer(uv(), "python", "install", "--no-bin", "--no-config", version, tolerer=False)
            raise ErreurJuice(f"Python {version} n'a pas pu être installé.")
        return python


def python_officiel(version: str, executer) -> Path:
    """Le Python de python.org, signé par ses auteurs : Windows le laisse passer quand il bloque les programmes inconnus."""
    with _verrou_python:
        dossier = OUTILS / f"python-officiel-{version}"
        python = dossier / "tools/python.exe"
        if python.exists():
            return python
        base = "https://api.nuget.org/v3-flatcontainer/python"
        versions = json.loads(telecharger(f"{base}/index.json"))["versions"]
        corrections = [int(v.split(".")[2]) for v in versions if re.fullmatch(re.escape(version) + r"\.\d+", v)]
        if not corrections:
            raise ErreurJuice(f"Python {version} n'existe pas chez python.org.")
        exacte = f"{version}.{max(corrections)}"
        contenu = telecharger(f"{base}/{exacte}/python.{exacte}.nupkg")
        fiche = json.loads(_lisible(telecharger(f"https://api.nuget.org/v3/registration5-gz-semver2/python/{exacte}.json")))
        fiche = json.loads(_lisible(telecharger(fiche["catalogEntry"])))
        if base64.b64encode(hashlib.new(fiche["packageHashAlgorithm"], contenu).digest()).decode() != fiche["packageHash"]:
            raise ErreurJuice(f"Le fichier de Python {exacte} téléchargé est abîmé. Réessaie.")
        provisoire = OUTILS / "python-provisoire"
        supprimer_dossier(provisoire)
        with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
            archive.extractall(chemin_long(provisoire), [n for n in archive.namelist() if n.startswith("tools/")])
        supprimer_dossier(dossier)
        provisoire.rename(dossier)
        return python


def _lisible(contenu: bytes) -> bytes:
    return gzip.decompress(contenu) if contenu[:2] == b"\x1f\x8b" else contenu


def node() -> tuple[Path, Path]:
    """(node, npm-cli.js) d'un Node portable. Téléchargé à la première app JavaScript."""
    with _verrou_outils:
        dossier = OUTILS / "node"
        if WINDOWS:
            binaire, npm = dossier / "node.exe", dossier / "node_modules/npm/bin/npm-cli.js"
        else:
            binaire, npm = dossier / "bin/node", dossier / "lib/node_modules/npm/bin/npm-cli.js"
        if binaire.exists() and npm.exists():
            return binaire, npm

        versions = json.loads(telecharger("https://nodejs.org/dist/index.json"))
        version = next(v["version"] for v in versions if v.get("lts"))
        systeme = {"nt": "win"}.get(os.name) or ("darwin" if sys.platform == "darwin" else "linux")
        racine = f"node-{version}-{systeme}-{_architecture()}"
        nom = racine + (".zip" if WINDOWS else ".tar.gz")
        base = f"https://nodejs.org/dist/{version}/"
        empreintes = telecharger(base + "SHASUMS256.txt").decode()
        attendue = next(l.split()[0] for l in empreintes.splitlines() if l.endswith("  " + nom))
        contenu = telecharger(base + nom)
        verifier_empreinte(contenu, attendue, nom)

        provisoire = OUTILS / "node-provisoire"
        supprimer_dossier(provisoire)
        provisoire.mkdir(parents=True)
        if WINDOWS:
            with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
                archive.extractall(chemin_long(provisoire))
        else:
            with tarfile.open(fileobj=io.BytesIO(contenu)) as archive:
                archive.extractall(provisoire, filter="data")
        supprimer_dossier(dossier)
        (provisoire / racine).rename(dossier)
        supprimer_dossier(provisoire)
        return binaire, npm


# --------------------------------------------------------------------------- fichiers


def chemin_long(chemin: Path) -> str:
    """Contourne la limite de 260 caractères des chemins Windows."""
    if WINDOWS:
        absolu = str(Path(chemin).resolve())
        return absolu if absolu.startswith("\\\\") else "\\\\?\\" + absolu
    return str(chemin)


def supprimer_dossier(dossier: Path) -> None:
    def forcer(fonction, chemin, _info):
        # Sous Windows, les fichiers en lecture seule (.git…) refusent d'être supprimés.
        try:
            os.chmod(chemin, stat.S_IWRITE)
            fonction(chemin)
        except OSError:
            pass

    if dossier.exists():
        shutil.rmtree(chemin_long(dossier), onerror=forcer)


def ecrire_json(chemin: Path, donnees) -> None:
    """Écriture atomique : une coupure ne laisse jamais un fichier à moitié écrit."""
    provisoire = chemin.with_suffix(".tmp")
    provisoire.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(provisoire, chemin)


def ouvrir_dossier(dossier: Path) -> None:
    if WINDOWS:
        os.startfile(dossier)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(dossier)])


# --------------------------------------------------------------------------- processus


def port_libre() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def port_ouvert(port: int) -> bool:
    with socket.socket() as prise:
        prise.settimeout(0.3)
        return prise.connect_ex(("127.0.0.1", port)) == 0


def adresse_du_pc(ip: str) -> bool:
    """Cette adresse du réseau est-elle celle de ce PC (et pas d'une box ou d'un autre appareil) ?"""
    try:
        with socket.socket() as prise:
            prise.bind((ip, 0))
        return True
    except OSError:
        return False


def _descendants(pid: int) -> set[int]:
    """Le programme et tous ceux qu'il a lancés."""
    parents: dict[int, int] = {}
    if WINDOWS:
        import ctypes
        from ctypes import wintypes

        class Fiche(ctypes.Structure):
            _fields_ = [("taille", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                        ("tas", ctypes.c_size_t), ("module", wintypes.DWORD), ("fils", wintypes.DWORD),
                        ("parent", wintypes.DWORD), ("priorite", wintypes.LONG), ("options", wintypes.DWORD),
                        ("exe", ctypes.c_wchar * 260)]
        noyau = ctypes.WinDLL("kernel32")
        noyau.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        for fonction in (noyau.Process32FirstW, noyau.Process32NextW):
            fonction.argtypes = [wintypes.HANDLE, ctypes.POINTER(Fiche)]
        noyau.CloseHandle.argtypes = [wintypes.HANDLE]
        photo, fiche = noyau.CreateToolhelp32Snapshot(2, 0), Fiche()
        fiche.taille = ctypes.sizeof(Fiche)
        suite = noyau.Process32FirstW(photo, ctypes.byref(fiche))
        while suite:
            parents[fiche.pid] = fiche.parent
            suite = noyau.Process32NextW(photo, ctypes.byref(fiche))
        noyau.CloseHandle(photo)
    else:
        for stat in Path("/proc").glob("[0-9]*/stat"):
            try:
                parents[int(stat.parent.name)] = int(stat.read_text().rpartition(")")[2].split()[1])
            except (OSError, ValueError, IndexError):
                continue
    famille, avant = {pid}, 0
    while len(famille) != avant:
        avant = len(famille)
        famille |= {fils for fils, parent in parents.items() if parent in famille}
    return famille


def pages_ouvertes(pid: int) -> list[str]:
    """« adresse:port » où ce programme attend des visiteurs."""
    try:
        famille, trouves = _descendants(pid), set()
        if WINDOWS:
            sortie = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace",
                                    stdin=subprocess.DEVNULL, creationflags=SANS_CONSOLE, timeout=15).stdout
            for ligne in sortie.splitlines():
                mots = ligne.split()
                # L'état (« LISTENING ») change avec la langue de Windows ; l'adresse d'en face vaut toujours 0.0.0.0:0.
                if len(mots) >= 4 and mots[0] == "TCP" and mots[2] == "0.0.0.0:0" and mots[-1].isdigit() and int(mots[-1]) in famille:
                    trouves.add(mots[1])
        else:
            prises = set()
            for numero in famille:
                for lien in Path(f"/proc/{numero}/fd").glob("*"):
                    try:
                        prises.add(os.readlink(lien))
                    except OSError:
                        continue
            for ligne in Path("/proc/net/tcp").read_text().splitlines()[1:]:
                mots = ligne.split()
                if mots[3] == "0A" and f"socket:[{mots[9]}]" in prises:
                    ip, port = mots[1].split(":")
                    trouves.add(f"{socket.inet_ntoa(bytes.fromhex(ip)[::-1])}:{int(port, 16)}")
        return sorted({t.replace("0.0.0.0:", "127.0.0.1:") for t in trouves}, key=lambda t: int(t.rpartition(":")[2]))
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def commande_interne(*arguments: str) -> list[str]:
    """Commande qui relance Juice Maker pour une tâche annexe (voir principal.py)."""
    base = [sys.executable] if INSTALLE else [
        sys.executable, str(Path(__file__).resolve().parent.parent / "juice.py")]
    return [*base, *arguments]


def liberer_environnement() -> None:
    """Empêche les programmes lancés de charger les DLL embarquées dans Juice Maker."""
    if INSTALLE and WINDOWS:
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(None)  # type: ignore[attr-defined]


def env_de_base() -> dict[str, str]:
    env = dict(os.environ)
    for cle in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "CONDA_PREFIX", "UV_PYTHON", "PORT"):
        env.pop(cle, None)
    if INSTALLE:
        # Les réglages personnels de uv et pip (miroir, mode hors ligne…) casseraient les installations.
        for cle in [c for c in env if c.upper().startswith(("UV_", "PIP_"))]:
            env.pop(cle)
        embarque = str(getattr(sys, "_MEIPASS", ""))
        env["PATH"] = os.pathsep.join(
            p for p in env.get("PATH", "").split(os.pathsep) if not p.startswith(embarque))
        for cle in [c for c in env if c.startswith("_PYI") or c.startswith("PYTHONNET")]:
            env.pop(cle)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
        else:
            env.pop("LD_LIBRARY_PATH", None)
    env.update(
        PYTHONUNBUFFERED="1",
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        UV_CACHE_DIR=str(CACHE / "uv"),
        UV_PYTHON_INSTALL_DIR=str(OUTILS / "python"),
        UV_NO_PROGRESS="1",
        UV_HTTP_TIMEOUT="120",
        UV_TLS_CA_STORE="system,bundled",  # certains antivirus ajoutent leur certificat à Windows
        npm_config_cache=str(CACHE / "npm"),
        npm_config_update_notifier="false",
        npm_config_fund="false",
        npm_config_audit="false",
        NO_COLOR="1",
    )
    if WINDOWS and not env.get("NODE_OPTIONS"):
        env["NODE_USE_SYSTEM_CA"] = "1"  # même raison que UV_TLS_CA_STORE
    return env


_lot_windows = None


def _lier_a_juice_maker(processus: subprocess.Popen) -> None:
    """Windows : si Juice Maker est tué brutalement, le système arrête aussi ce qu'il a lancé."""
    global _lot_windows
    import ctypes
    from ctypes import wintypes

    noyau = ctypes.WinDLL("kernel32", use_last_error=True)
    noyau.CreateJobObjectW.restype = wintypes.HANDLE
    noyau.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    noyau.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    noyau.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    if _lot_windows is None:
        class Limites(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            _fields_ = [("temps", ctypes.c_int64 * 2), ("drapeaux", wintypes.DWORD), ("tailles", ctypes.c_size_t * 2),
                        ("actifs", wintypes.DWORD), ("affinite", ctypes.c_size_t), ("priorites", wintypes.DWORD * 2),
                        ("compteurs", ctypes.c_uint64 * 6), ("memoire", ctypes.c_size_t * 4)]

        _lot_windows = noyau.CreateJobObjectW(None, None)
        limites = Limites(drapeaux=0x2000)  # KILL_ON_JOB_CLOSE
        noyau.SetInformationJobObject(_lot_windows, 9, ctypes.byref(limites), ctypes.sizeof(limites))
    noyau.AssignProcessToJobObject(_lot_windows, int(processus._handle))  # type: ignore[attr-defined]


def demarrer(commande: list[str], **options) -> subprocess.Popen:
    """Lance un processus sans fenêtre noire, dans son propre groupe pour pouvoir tout arrêter."""
    if WINDOWS:
        options["creationflags"] = SANS_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    processus = subprocess.Popen(commande, **options)
    if WINDOWS:
        _lier_a_juice_maker(processus)
    return processus


def runtime_msvc(python: Path) -> None:
    """Fournit les DLL Microsoft Visual C++ aux PC neufs qui ne les ont pas.

    PyTorch, OpenCV, les moteurs d'IA et de traduction en dépendent. On les place à côté du Python
    portable, là où tous ses modules les trouvent.
    """
    if not WINDOWS or (dll_systeme() / "msvcp140.dll").exists():
        return
    options = dict(capture_output=True, env=env_de_base(), stdin=subprocess.DEVNULL, creationflags=SANS_CONSOLE)
    base = Path(subprocess.run([str(python), "-c", "import sys; print(sys.base_prefix)"], text=True, **options).stdout.strip())
    if (base / "msvcp140.dll").exists():
        return
    provisoire = CACHE / "msvc"
    supprimer_dossier(provisoire)
    subprocess.run([uv(), "pip", "install", "--no-config", "--python", str(python), "--target", str(provisoire),
                    "msvc-runtime"], **options)
    for dll in provisoire.rglob("*.dll"):
        if not (base / dll.name).exists():
            shutil.copy2(dll, base / dll.name)
    supprimer_dossier(provisoire)


def dll_systeme() -> Path:
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"


def tuer(processus: subprocess.Popen) -> None:
    """Arrête un processus et tous ses enfants."""
    if WINDOWS:
        if processus.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(processus.pid), "/T", "/F"],
                capture_output=True,
                creationflags=SANS_CONSOLE,
            )
    else:
        # Le groupe peut survivre à son chef : on le vise même si le parent est déjà fini.
        for signal_envoye in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(processus.pid, signal_envoye)
            except (ProcessLookupError, PermissionError):
                break
            try:
                processus.wait(timeout=3)
            except subprocess.TimeoutExpired:
                continue
    try:
        processus.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
