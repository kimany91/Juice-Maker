"""Projets à compiler (Rust, Go, C++…) : on récupère la version déjà prête publiée par l'auteur
dans les « Releases » de sa page GitHub, plutôt que d'installer un compilateur."""

from __future__ import annotations

import json
import re
import shutil
import struct
import sys
from pathlib import Path

from . import outils
from .outils import WINDOWS, ErreurJuice

DOSSIER = "version-prete"


def choisir(fichiers: list[dict], systeme: str, arch: str) -> dict | None:
    """Le fichier de la release qui convient le mieux à cet ordinateur."""
    motifs = {"windows": r"windows|win64|win32|win[-_.]|[-_.]win|msvc|\.exe$", "linux": r"linux", "darwin": r"darwin|macos|osx|apple"}
    notes = []
    for f in fichiers:
        nom = f["name"].lower()
        if not re.search(r"\.(zip|exe)$" if systeme == "windows" else r"\.(zip|tar\.gz|tgz)$", nom):
            continue
        if systeme == "windows" and re.search(r"linux|darwin|macos|osx|apple", nom):
            continue
        if not re.search(motifs[systeme], nom):
            continue
        if re.search(r"setup|install|symbols|debug|\bpdb|source|sha\d|\.sig|android|freebsd", nom):
            continue
        est_arm = bool(re.search(r"arm|aarch64", nom))
        est_32 = bool(re.search(r"i[36]86|x86(?!_64)|win32|32[-_]?bit|ia32", nom))
        if est_arm != (arch == "arm64") and (est_arm or re.search(r"x64|x86_64|amd64", nom)):
            continue
        note = 10 * bool(re.search(r"x64|x86_64|amd64|win64|arm64|aarch64", nom)) - 15 * est_32
        note += 4 * nom.endswith(".zip") + 2 * ("msvc" in nom) + 2 * ("portable" in nom) - 3 * ("cuda" in nom)
        notes.append((note, -len(nom), f))
    return max(notes, key=lambda n: n[:2])[2] if notes else None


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


def recuperer(depot: str, projet: Path, decompresser) -> tuple[dict, list[dict]] | None:
    """Télécharge la version prête et renvoie (composant, entrées), ou None s'il n'y en a pas."""
    systeme = "windows" if WINDOWS else "darwin" if sys.platform == "darwin" else "linux"
    try:
        version = json.loads(outils.telecharger(f"https://api.github.com/repos/{depot}/releases/latest"))
    except (ErreurJuice, ValueError):
        return None
    fichier = choisir(version.get("assets") or [], systeme, outils._architecture())
    if not fichier:
        return None
    contenu = outils.telecharger(fichier["browser_download_url"])
    empreinte = str(fichier.get("digest") or "")
    if empreinte.startswith("sha256:"):
        outils.verifier_empreinte(contenu, empreinte[7:], fichier["name"])
    cible = projet / DOSSIER
    outils.supprimer_dossier(cible)
    cible.mkdir()
    if fichier["name"].lower().endswith(".exe"):
        (cible / fichier["name"]).write_bytes(contenu)
    else:
        archive = projet.parent / ("telechargement" + "".join(Path(fichier["name"]).suffixes[-2:]))
        archive.write_bytes(contenu)
        try:
            if archive.name.endswith(".zip"):
                decompresser(archive, cible)
            else:
                shutil.unpack_archive(archive, cible, filter="data")
        finally:
            archive.unlink()
    return entrees(projet, depot.split("/")[1])


def entrees(projet: Path, nom: str) -> tuple[dict, list[dict]] | None:
    trouves = []
    for f in (projet / DOSSIER).rglob("*"):
        profondeur = len(f.relative_to(projet).parts)
        executable = f.suffix.lower() == ".exe" if WINDOWS else (
            f.is_file() and not f.suffix and f.stat().st_mode & 0o111 and f.read_bytes()[:4] == b"\x7fELF")
        if executable and profondeur <= 4 and not re.search(r"unins|crash|redist|helper|updater", f.name, re.I):
            trouves.append((f.stem.lower() != nom.lower(), profondeur, -f.stat().st_size, f))
    resultat = []
    for rang, (*_, f) in enumerate(sorted(trouves)[:4]):
        relatif = f.relative_to(projet).as_posix()
        entree = dict(id=relatif, titre=f.stem, score=60 - rang, composant=0, commande=["{projet}/" + relatif])
        if WINDOWS and fenetre_graphique(f):
            entree.update(genre="bureau", cadre="Programme")
        else:
            entree.update(genre="formulaire", cadre="Programme", sonde=dict(mode="aide"),
                          formulaire=dict(champs=[], sous=[], sous_requis=False))
        resultat.append(entree)
    return (dict(type="executable", dossier="."), resultat) if resultat else None
