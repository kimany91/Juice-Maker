"""Projets à compiler (Rust, Go, C++…) et logiciels de bureau : on récupère la version déjà prête publiée par l'auteur
dans les « Releases » de sa page GitHub, plutôt que d'installer un compilateur."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

from . import outils
from .outils import WINDOWS, ErreurJuice

DOSSIER = "version-prete"


# 7-Zip ouvre les setups des auteurs : on en sort le programme sans rien installer dans Windows.
SEPT_ZIP = "https://github.com/ip7z/7zip/releases/download/25.01/"
SEPT_ZIP_FICHIERS = {
    "7zr.exe": "27cbe3d5804ad09e90bbcaa916da0d5c3b0be9462d0e0fb6cb54be5ed9030875",
    "7z2501-x64.exe": "78afa2a1c773caf3cf7edf62f857d2a8a5da55fb0fff5da416074c0d28b2b55f",
}


# D3DX, que Windows ne fournit plus et que d'anciens logiciels et jeux réclament. Publié par Microsoft.
DIRECTX = ("https://www.nuget.org/api/v2/package/Microsoft.DXSDK.D3DX/9.29.952.8", "ead0906ae8a26c18a7525da7490127a2110f7c58f18293738283e30e97c6ea4b")


def completer_directx(dossier: Path, noter) -> None:
    """Pose à côté du programme les fichiers D3DX qu'il demande et que ce PC n'a pas."""
    systeme = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    demandes = set()
    for f in [*dossier.glob("*.exe"), *dossier.glob("*.dll")]:
        demandes |= {m.decode().lower() for m in re.findall(rb"(?i)d3dx(?:9|10|11)_43\.dll|d3dcompiler_43\.dll", f.read_bytes())}
    if any("d3dx" in d for d in demandes):
        demandes.add("d3dcompiler_43.dll")
    manquants = {d for d in demandes if not (dossier / d).exists() and not (systeme / d).exists()}
    if not manquants:
        return
    noter("Ajout de DirectX : " + ", ".join(sorted(manquants)))
    contenu = outils.telecharger(DIRECTX[0])
    outils.verifier_empreinte(contenu, DIRECTX[1], "DirectX")
    with zipfile.ZipFile(io.BytesIO(contenu)) as z:
        for nom in z.namelist():
            if nom.startswith("build/native/release/bin/x64/") and nom.rsplit("/", 1)[1].lower() in manquants:
                (dossier / nom.rsplit("/", 1)[1]).write_bytes(z.read(nom))


def choisir(fichiers: list[dict], systeme: str, arch: str) -> list[dict]:
    """Les fichiers de la release qui conviennent à cet ordinateur, le meilleur d'abord."""
    motifs = {"windows": r"windows|win64|win32|win[-_.]|[-_.]win|msvc|portable|\.exe$|\.msi$", "linux": r"linux", "darwin": r"darwin|macos|osx|apple"}
    notes = []
    if systeme == "windows" and not any(re.search(motifs[systeme], f["name"].lower()) for f in fichiers):
        motifs = dict(windows="")  # aucun fichier ne dit son système : on ira voir s'il contient un .exe
    for f in fichiers:
        nom = f["name"].lower()
        if not re.search(r"\.(zip|exe|7z|msi)$" if systeme == "windows" else r"\.(zip|tar\.gz|tgz)$", nom):
            continue
        if systeme == "windows" and re.search(r"linux|darwin|macos|osx|apple", nom):
            continue
        if not re.search(motifs[systeme], nom):
            continue
        if re.search(r"symbols|debug|\bpdb|source|sha\d|\.sig|android|freebsd", nom):
            continue
        est_arm = bool(re.search(r"arm|aarch64", nom))
        est_32 = bool(re.search(r"i[36]86|x86(?!_64)|win32|32[-_]?bit|ia32", nom))
        if est_arm != (arch == "arm64") and (est_arm or re.search(r"x64|x86_64|amd64", nom)):
            continue
        a_ouvrir = nom.endswith(".msi") or bool(re.search(r"setup|install", nom))
        if a_ouvrir and systeme != "windows":
            continue
        note = 10 * bool(re.search(r"x64|x86_64|amd64|win64|arm64|aarch64", nom)) - 15 * est_32
        note += 4 * nom.endswith(".zip") + 2 * ("msvc" in nom) + 2 * ("portable" in nom) - 3 * ("cuda" in nom) + 3 * ("nsis" in nom) - 12 * a_ouvrir - 8 * bool(re.search(r"cli[-_.\d]", nom))
        notes.append((note, -len(nom), f))
    return [f for *_, f in sorted(notes, key=lambda n: n[:2], reverse=True)]


_verrou = threading.Lock()


def sept_zip() -> Path:
    with _verrou:  # deux installations à la fois
        return _sept_zip()


def _sept_zip() -> Path:
    dossier = outils.OUTILS / "7zip"
    if not (dossier / "7z.exe").exists():
        dossier.mkdir(parents=True, exist_ok=True)
        for nom, empreinte in SEPT_ZIP_FICHIERS.items():
            contenu = outils.telecharger(SEPT_ZIP + nom)
            outils.verifier_empreinte(contenu, empreinte, nom)
            (dossier / nom).write_bytes(contenu)
        _executer([dossier / "7zr.exe", "x", "-y", f"-o{dossier}", dossier / "7z2501-x64.exe"])
    return dossier / "7z.exe"


def _executer(commande: list | str) -> None:
    resultat = subprocess.run(commande if isinstance(commande, str) else [str(c) for c in commande], capture_output=True, stdin=subprocess.DEVNULL,
                              creationflags=outils.SANS_CONSOLE, timeout=600)
    if resultat.returncode:
        raise ErreurJuice(f"Impossible d'ouvrir {Path(re.findall(r'"([^"]+)"', commande)[0] if isinstance(commande, str) else str(commande[-1])).name}.")


def ouvrir_setup(setup: Path, cible: Path, outil: Path) -> None:
    """Sort le programme d'un setup NSIS (Electron, Tauri…), sans l'installer."""
    _executer([outil, "x", "-y", f"-o{cible}", setup])
    morceaux = cible / "$PLUGINSDIR"
    paquet = next((f for n in ("app-64.7z", "app-32.7z") if (f := morceaux / n).is_file()), None)
    if paquet:
        _executer([outil, "x", "-y", f"-o{cible}", paquet])
    for f in list(cible.iterdir()):
        if f.name.startswith("$") and f.is_dir():
            outils.supprimer_dossier(f)


def deballer(fichier: Path, cible: Path, decompresser) -> None:
    nom = fichier.name.lower()
    if nom.endswith(".zip"):
        decompresser(fichier, cible)
    elif nom.endswith(".7z"):
        _executer([sept_zip(), "x", "-y", f"-o{cible}", fichier])
    elif nom.endswith(".msi"):
        # msiexec veut les guillemets après le signe égal ; autrement il affiche son aide et attend.
        _executer(f'msiexec /a "{fichier}" /qn TARGETDIR="{cible}"')
        for f in cible.glob("*.msi"):
            f.unlink()
    elif nom.endswith(".exe"):
        contenu = fichier.read_bytes()
        if b"NullsoftInst" in contenu:
            ouvrir_setup(fichier, cible, sept_zip())
        elif b"Inno Setup" in contenu or re.search(r"setup|install", nom):
            raise ErreurJuice(f"{fichier.name} est un setup que je ne sais pas ouvrir.")
        else:
            shutil.copy(fichier, cible / fichier.name)
    else:
        shutil.unpack_archive(fichier, cible, filter="data")


def fenetre_graphique(executable: Path) -> bool:
    """Lit dans l'en-tête du .exe s'il ouvre une fenêtre ou s'il attend un terminal."""
    try:
        with open(executable, "rb") as f:
            f.seek(0x3C)
            entete = struct.unpack("<I", f.read(4))[0]
            f.seek(entete + 24 + 68)
            return struct.unpack("<H", f.read(2))[0] == 2
    except (OSError, struct.error):
        return False


def derniere_version(depot: str, directe: str = "") -> dict:
    if directe:  # l'auteur publie ailleurs que sur GitHub (Visual Studio Code)
        v = json.loads(outils.telecharger(directe.format(arch=outils._architecture())))
        return dict(assets=[dict(name=v["url"].rsplit("/", 1)[1], browser_download_url=v["url"], digest="sha256:" + v["sha256hash"])])
    try:
        return json.loads(outils.telecharger(f"https://api.github.com/repos/{depot}/releases/latest"))
    except ErreurJuice:  # l'auteur n'a que des versions d'essai
        toutes = json.loads(outils.telecharger(f"https://api.github.com/repos/{depot}/releases?per_page=5"))
        if not toutes:
            raise
        return toutes[0]


def recuperer(depot: str, projet: Path, decompresser, noter=lambda ligne: None, directe: str = "", programme: str = "", de_bureau: bool = False) -> tuple[dict, list[dict]] | None:
    """Télécharge la version prête et renvoie (composant, entrées), ou None s'il n'y en a pas."""
    systeme = "windows" if WINDOWS else "darwin" if sys.platform == "darwin" else "linux"
    try:
        version = derniere_version(depot, directe)
    except (ErreurJuice, ValueError, KeyError) as erreur:
        noter(f"Pas de version prête : {erreur}")
        return None
    for fichier in choisir(version.get("assets") or [], systeme, outils._architecture())[:3]:
        noter(f"Version prête : {fichier['name']}")
        archive = projet.parent / re.sub(r"[^\w.-]", "_", fichier["name"])
        cible = projet / DOSSIER
        outils.supprimer_dossier(cible)
        cible.mkdir()
        try:
            outils.telecharger_fichier(fichier["browser_download_url"], archive)
            empreinte = str(fichier.get("digest") or "")
            if empreinte.startswith("sha256:"):
                with open(archive, "rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != empreinte[7:]:
                        raise ErreurJuice(f"{fichier['name']} est abîmé.")
            deballer(archive, cible, decompresser)
        except (ErreurJuice, OSError, subprocess.SubprocessError, shutil.ReadError) as erreur:
            noter(str(erreur))
            continue
        finally:
            archive.unlink(missing_ok=True)
        if trouve := entrees(projet, depot.split("/")[1], programme, de_bureau):
            if WINDOWS and trouve[1][0]["genre"] == "bureau" and outils._architecture() == "x64":
                completer_directx((projet / trouve[1][0]["id"]).parent, noter)
            return trouve
    outils.supprimer_dossier(projet / DOSSIER)
    return None


def entrees(projet: Path, nom: str, programme: str = "", de_bureau: bool = False) -> tuple[dict, list[dict]] | None:
    trouves = []
    for f in (projet / DOSSIER).rglob("*"):
        profondeur = len(f.relative_to(projet).parts)
        executable = f.suffix.lower() == ".exe" if WINDOWS else (
            f.is_file() and not f.suffix and f.stat().st_mode & 0o111 and f.read_bytes()[:4] == b"\x7fELF")
        if executable and profondeur <= 4 and "resources" not in f.parts and not re.search(r"unins|crash|redist|helper|updater|elevate|webview2setup|createdump", f.name, re.I):
            # Un logiciel à fenêtre est parfois livré avec ses outils (Jan et bun.exe) : ils passent après.
            outil = de_bureau and WINDOWS and not programme and not fenetre_graphique(f)
            trouves.append((outil, f.stem.lower() != nom.lower(), profondeur, -f.stat().st_size, f))
    resultat = []
    for rang, (*_, f) in enumerate(sorted(trouves)[:4]):
        relatif = f.relative_to(projet).as_posix()
        entree = dict(id=relatif, titre=f.stem, score=60 - rang, composant=0, commande=["{projet}/" + relatif])
        if WINDOWS and (fenetre_graphique(f) or f.stem.lower() == programme):  # scrcpy ouvre une fenêtre sans l'annoncer
            entree.update(genre="bureau", cadre="Programme")
        else:
            entree.update(genre="formulaire", cadre="Programme", sonde=dict(mode="aide"),
                          formulaire=dict(champs=[], sous=[], sous_requis=False))
        resultat.append(entree)
    return (dict(type="executable", dossier="."), resultat) if resultat else None
