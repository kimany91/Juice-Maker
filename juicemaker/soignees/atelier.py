"""La base des interfaces sur mesure : une bibliothèque de vrais dossiers, une file de travaux, et la page.

Chaque grand projet a son module (outil_*.py), qui dit ce que la page propose et fait le travail avec le projet lui-même.
Lancé par Juice Maker :  python atelier.py outil_ytdlp
"""

import ctypes
import hashlib
import importlib
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

ICI = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
RACINE = Path(os.environ.get("JUICE_BIBLIOTHEQUE") or Path.home() / "Juice Maker" / "Essai").resolve()  # les fichiers de l'utilisateur
DONNEES = Path(os.environ.get("JUICE_ATELIER") or RACINE.parent / f".{RACINE.name}").resolve()  # ce qui peut s'effacer
SANS_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STATIQUES = {"/": ("page.html", "text/html; charset=utf-8"), "/atelier.css": ("atelier.css", "text/css; charset=utf-8"),
             "/atelier.js": ("atelier.js", "text/javascript; charset=utf-8"), "/bricolage.woff2": ("bricolage.woff2", "font/woff2")}
GENRES = {
    "video": {"mp4", "webm", "mkv", "mov", "m4v", "avi", "flv", "ts", "wmv", "mpg", "mpeg", "3gp"},
    "audio": {"mp3", "m4a", "opus", "ogg", "oga", "wav", "flac", "aac", "weba", "wma"},
    "image": {"jpg", "jpeg", "png", "webp", "gif", "bmp", "avif", "jfif"},
    "texte": {"txt", "md", "srt", "vtt", "csv", "json", "log"},
}
TYPES = {"mkv": "video/webm", "webm": "video/webm", "m4a": "audio/mp4", "opus": "audio/ogg", "md": "text/plain", "srt": "text/plain", "webp": "image/webp",
         "avif": "image/avif", "flac": "audio/flac", "jfif": "image/jpeg", "ts": "video/mp2t"}


class Erreur(Exception):
    """Message à montrer tel quel."""


class Annulee(Exception):
    pass


# --------------------------------------------------------------------------- bibliothèque


def genre(chemin: Path) -> str:
    extension = chemin.suffix.lower().lstrip(".")
    return next((g for g, extensions in GENRES.items() if extension in extensions), "autre")


def nom_propre(nom: str, defaut: str = "") -> str:
    """Un nom que Windows accepte, sans sortir du dossier."""
    nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(nom))
    nom = re.sub(r"\s+(\.\w{1,5})$", r"\1", " ".join(nom.split())).strip(". ")[:140].strip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", nom):
        nom = "_" + nom
    if not nom and not defaut:
        raise Erreur("Donne-lui un nom.")
    return nom or defaut


def trouver(relatif: str) -> Path:
    chemin = (RACINE / str(relatif or "").strip("/\\")).resolve()
    if chemin != RACINE and RACINE not in chemin.parents:
        raise Erreur("Ce fichier n'est pas dans la bibliothèque.")
    if not chemin.exists():
        raise Erreur("Ce fichier n'est plus là. Il a peut-être été déplacé.")
    return chemin


def relatif(chemin: Path) -> str:
    return "" if chemin == RACINE else chemin.relative_to(RACINE).as_posix()


def libre(chemin: Path) -> Path:
    """« Vacances.mp4 » existe déjà : « Vacances (2).mp4 »."""
    numero, essai = 2, chemin
    while essai.exists():
        essai = chemin.with_name(f"{chemin.stem} ({numero}){chemin.suffix}" if not chemin.is_dir() else f"{chemin.name} ({numero})")
        numero += 1
    return essai


def visibles(dossier: Path) -> list[Path]:
    try:
        return [p for p in dossier.iterdir() if not p.name.startswith((".", "~")) and p.name.lower() not in ("desktop.ini", "thumbs.db")]
    except OSError:
        return []


def accompagnants(fichier: Path) -> list[Path]:
    """Les sous-titres rangés à côté d'une vidéo : « Film.mp4 » et « Film.fr.srt »."""
    if genre(fichier) not in ("video", "audio"):
        return []
    return sorted(p for p in visibles(fichier.parent) if p.suffix.lower() in (".srt", ".vtt") and
                  (p.stem == fichier.stem or p.stem.rpartition(".")[0] == fichier.stem))


class Fiches:
    """Ce qu'on sait en plus d'un fichier (adresse d'origine, photo de départ…), qui le suit quand on le déplace."""

    def __init__(self):
        self.verrou = threading.RLock()
        self.chemin = DONNEES / "fiches.json"
        try:
            self.toutes = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.toutes = {}

    def ecrire(self, chemin: Path, **infos) -> None:
        with self.verrou:
            self.toutes[relatif(chemin)] = {**self.toutes.get(relatif(chemin), {}), **infos}
            self._enregistrer()

    def lire(self, chemin: Path) -> dict:
        return self.toutes.get(relatif(chemin), {})

    def suivre(self, avant: str, apres: str | None) -> None:
        with self.verrou:
            for cle in [c for c in self.toutes if c == avant or c.startswith(avant + "/")]:
                fiche = self.toutes.pop(cle)
                if apres is not None:
                    self.toutes[apres + cle[len(avant):]] = fiche
            self._enregistrer()

    def _enregistrer(self) -> None:
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps(self.toutes, ensure_ascii=False), encoding="utf-8")
        os.replace(provisoire, self.chemin)


def lister(dossier: Path, mot: str = "") -> dict:
    """Le contenu d'un dossier, ou tout ce qui porte ce mot plus bas."""
    mot = mot.casefold().strip()
    if mot:
        trouves = [p for p in dossier.rglob("*") if mot in p.name.casefold() and not any(x.startswith(".") for x in p.relative_to(dossier).parts)][:500]
    else:
        trouves = visibles(dossier)
    joints = {a for p in trouves if p.is_file() for a in accompagnants(p)}
    dossiers, fichiers = [], []
    for p in trouves:
        try:
            infos = p.stat()
        except OSError:
            continue
        base = dict(nom=p.name, chemin=relatif(p), date=infos.st_mtime)
        if p.is_dir():
            dedans = visibles(p)
            medias = sorted((f for f in dedans if genre(f) in ("video", "image", "audio")), key=lambda f: f.name.casefold())
            vues = medias or [f for d in dedans if d.is_dir() for f in visibles(d) if genre(f) in ("video", "image")]
            fichiers_dedans = [f for f in dedans if f not in {a for m in medias for a in accompagnants(m)}]
            dossiers.append(dict(base, nombre=len(fichiers_dedans), apercus=[dict(chemin=relatif(f), genre=genre(f), v=int(f.stat().st_mtime)) for f in vues[:4]],
                                 pistes=bool(FICHES.lire(p).get("pistes"))))
        elif p not in joints:
            fiche = FICHES.lire(p)
            fichiers.append(dict(base, genre=genre(p), taille=infos.st_size, titre=p.stem, extension=p.suffix.lstrip(".").upper(),
                                 sous_titres=[relatif(a) for a in accompagnants(p)], source=fiche.get("source", ""), auteur=fiche.get("auteur", ""),
                                 avant=bool(fiche.get("avant"))))
    fiche = FICHES.lire(dossier)
    return dict(chemin=relatif(dossier), dossiers=sorted(dossiers, key=lambda d: d["nom"].casefold()), fichiers=fichiers,
                pistes=[relatif(dossier / n) for n in fiche.get("pistes", []) if (dossier / n).exists()])


def arborescence() -> list[dict]:
    """Tous les dossiers, pour la colonne de gauche et « Ranger dans »."""
    tous = []

    def descendre(dossier: Path, niveau: int):
        for d in sorted((p for p in visibles(dossier) if p.is_dir()), key=lambda p: p.name.casefold()):
            if len(tous) < 400:
                joints = {a for f in visibles(d) for a in accompagnants(f)}
                tous.append(dict(chemin=relatif(d), nom=d.name, niveau=niveau, nombre=sum(p not in joints for p in visibles(d))))
                if niveau < 4:
                    descendre(d, niveau + 1)
    descendre(RACINE, 0)
    return tous


def dossier_voulu(nom: str) -> Path:
    """« Vacances/Été » : créé s'il manque."""
    chemin = RACINE.joinpath(*[nom_propre(m) for m in re.split(r"[/\\]", nom or "") if m.strip()])
    chemin.mkdir(parents=True, exist_ok=True)
    return chemin


def renommer(chemin: Path, nom: str) -> Path:
    if chemin == RACINE:
        raise Erreur("Ce dossier ne se renomme pas ici.")
    extension = "" if chemin.is_dir() else chemin.suffix
    nom = nom_propre(nom[:-len(extension)] if extension and nom.lower().endswith(extension.lower()) else nom)
    return _deplacer(chemin, chemin.with_name(nom + extension))


def deplacer(chemin: Path, vers: Path) -> Path:
    if not vers.is_dir():
        raise Erreur("Choisis un dossier.")
    if chemin == RACINE or vers == chemin or chemin in vers.parents:
        raise Erreur("Un dossier ne peut pas aller dans lui-même.")
    return chemin if chemin.parent == vers else _deplacer(chemin, libre(vers / chemin.name))


def _deplacer(chemin: Path, cible: Path) -> Path:
    meme = cible.exists() and cible.parent == chemin.parent and cible.name.casefold() == chemin.name.casefold()
    if str(cible) == str(chemin):  # pour Windows, « film » et « FILM » sont le même fichier
        return chemin
    if cible.exists() and not meme:
        raise Erreur(f"« {cible.name} » existe déjà ici.")
    joints = accompagnants(chemin) if chemin.is_file() else []
    try:
        chemin.rename(cible)
    except OSError as erreur:
        raise Erreur("Ce fichier est ouvert dans un autre programme. Ferme-le puis réessaie.") from erreur
    for joint in joints:
        joint.rename(libre(cible.parent / (cible.stem + joint.name[len(chemin.stem):])))
    FICHES.suivre(relatif(chemin), relatif(cible))
    return cible


def supprimer(chemin: Path) -> None:
    """À la corbeille de Windows, pour pouvoir changer d'avis."""
    if chemin == RACINE:
        raise Erreur("La bibliothèque entière ne se supprime pas ici.")
    for victime in [chemin, *(accompagnants(chemin) if chemin.is_file() else [])]:
        if WINDOWS:
            _corbeille_windows(victime)
        else:
            corbeille = DONNEES / "corbeille"
            corbeille.mkdir(exist_ok=True)
            shutil.move(victime, libre(corbeille / victime.name))
    FICHES.suivre(relatif(chemin), None)


def _corbeille_windows(chemin: Path) -> None:
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_ushort), ("annule", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p), ("titre", wintypes.LPCWSTR)]
    # Supprimer, avec retour possible, sans fenêtre de confirmation, de progression ni d'erreur.
    operation = Operation(None, 3, str(chemin) + "\0", None, 0x0040 | 0x0010 | 0x0004 | 0x0400, False, None, None)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation)) or chemin.exists():
        raise Erreur("Ce fichier est ouvert dans un autre programme. Ferme-le puis réessaie.")


# --------------------------------------------------------------------------- images, durées


_ffmpeg_en_cours = threading.Semaphore(3)


def ffmpeg(*arguments, delai: int = 60) -> subprocess.CompletedProcess:
    programme = shutil.which("ffmpeg")
    if not programme:
        raise Erreur("Il manque ffmpeg. Réinstalle l'app.")
    return subprocess.run([programme, "-hide_banner", "-nostdin", *map(str, arguments)], capture_output=True, stdin=subprocess.DEVNULL,
                          creationflags=SANS_CONSOLE, timeout=delai)


def mesurer(chemin: Path) -> dict:
    """Durée et taille d'image, gardées en mémoire : ffmpeg ne relit pas deux fois le même fichier."""
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _mesures:
        with _ffmpeg_en_cours:
            texte = ffmpeg("-i", chemin).stderr.decode("utf-8", "replace")
        duree = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", texte)
        taille = re.search(r"Video: .*?\b(\d{2,5})x(\d{2,5})\b", texte)
        _mesures[cle] = dict(duree=int(duree[1]) * 3600 + int(duree[2]) * 60 + float(duree[3]) if duree else 0,
                             largeur=int(taille[1]) if taille else 0, hauteur=int(taille[2]) if taille else 0)
    return _mesures[cle]


_mesures: dict = {}


def miniature(chemin: Path) -> Path | None:
    quoi = genre(chemin)
    if quoi not in ("video", "image", "audio"):
        return None
    if quoi == "image" and chemin.stat().st_size < 200_000:
        return chemin
    marque = hashlib.sha1(f"{chemin}|{chemin.stat().st_mtime_ns}".encode()).hexdigest()
    transparente = chemin.suffix.lower() in (".png", ".webp", ".gif")
    sortie = DONNEES / "miniatures" / (marque + (".png" if transparente else ".jpg"))
    if not sortie.exists():
        sortie.parent.mkdir(exist_ok=True)
        # Un dixième du film : souvent mieux que la toute première image, noire.
        debut = ["-ss", f"{min(mesurer(chemin)['duree'] * .1, 60):.1f}"] if quoi == "video" else []
        with _ffmpeg_en_cours:
            ffmpeg("-y", *debut, "-i", chemin, "-frames:v", "1", "-vf", "scale='min(480,iw)':-2", "-q:v", "4", sortie)
        if not sortie.exists():
            sortie.touch()  # un morceau sans pochette : inutile de rechercher à chaque fois
    return sortie if sortie.stat().st_size else None


def en_vtt(texte: str) -> str:
    texte = texte.replace("\r\n", "\n").lstrip("\ufeff")
    return texte if texte.startswith("WEBVTT") else "WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", texte)


def en_srt(phrases: list[tuple[float, float, str]]) -> str:
    def heure(s: float) -> str:
        ms = round(s * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "\n".join(f"{n}\n{heure(debut)} --> {heure(fin)}\n{texte.strip()}\n" for n, (debut, fin, texte) in enumerate(phrases, 1))


# --------------------------------------------------------------------------- travaux


class Tache:
    def __init__(self, titre: str, dossier: str, options: dict, source, miniature: str = ""):
        self.id = uuid.uuid4().hex[:12]
        self.titre, self.dossier, self.options, self.source, self.miniature = titre, dossier, options, source, miniature
        self.remettre()

    def remettre(self) -> None:
        self.etat, self.etape, self.progression, self.details, self.erreur = "attente", "En attente", None, "", ""
        self.resultats: list[str] = []
        self.annulee = False

    @property
    def temporaire(self) -> Path:
        """Là où le travail se fait : la bibliothèque ne reçoit que des fichiers terminés."""
        dossier = DONNEES / "en-cours" / self.id
        dossier.mkdir(parents=True, exist_ok=True)
        return dossier

    def dire(self, etape: str, progression: float | None = None, details: str = "") -> None:
        if self.annulee:
            raise Annulee
        self.etape, self.progression, self.details = etape, progression, details

    def ranger(self, fichier: Path, nom: str = "", dossier: Path | None = None, **fiche) -> Path:
        """Pose un fichier terminé dans la bibliothèque, avec ses sous-titres s'il en a."""
        dossier = dossier or dossier_voulu(self.dossier)
        joints = accompagnants(fichier) if fichier.is_file() else []
        extension = "" if fichier.is_dir() else fichier.suffix
        cible = libre(dossier / (nom_propre(nom or (fichier.name if fichier.is_dir() else fichier.stem), "Sans nom") + extension))
        shutil.move(fichier, cible)
        for joint in joints:
            shutil.move(joint, cible.with_name(cible.stem + joint.name[len(fichier.stem):]))
        FICHES.ecrire(cible, **fiche) if fiche else None
        self.resultats.append(relatif(cible))
        return cible

    def resume(self) -> dict:
        return dict(id=self.id, titre=self.titre, miniature=self.miniature, dossier=self.dossier, etat=self.etat, etape=self.etape,
                    progression=self.progression, details=self.details, erreur=self.erreur, resultats=self.resultats)


class File:
    """Les travaux passent dans l'ordre, quelques-uns à la fois."""

    def __init__(self, outil):
        self.outil, self.taches, self.queue, self.pret, self.preparation = outil, [], queue.Queue(), threading.Event(), ""
        threading.Thread(target=self._preparer, daemon=True).start()
        for _ in range(outil.FICHE.get("parallele", 1)):
            threading.Thread(target=self._travailler, daemon=True).start()

    def _preparer(self) -> None:
        """Les sites changent sans arrêt : yt-dlp et gallery-dl se mettent à jour d'eux-mêmes une fois par jour."""
        paquets, marque = getattr(self.outil, "A_JOUR", []), DONNEES / "a-jour"
        try:
            if paquets and (not marque.exists() or time.time() - marque.stat().st_mtime > 20 * 3600):
                self.preparation = f"Mise à jour de {self.outil.FICHE['nom']}…"
                fini = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--disable-pip-version-check", "-q", *paquets],
                                      capture_output=True, stdin=subprocess.DEVNULL, creationflags=SANS_CONSOLE, timeout=180)
                if not fini.returncode:
                    marque.write_text("ok")
        except (OSError, subprocess.SubprocessError):
            pass  # sans internet : la version installée fera l'affaire
        finally:
            self.preparation = ""
            self.pret.set()

    def ajouter(self, taches: list[Tache]) -> None:
        for tache in taches:
            self.taches.insert(0, tache)
            self.queue.put(tache)

    def trouver(self, id_: str) -> Tache:
        for tache in self.taches:
            if tache.id == id_:
                return tache
        raise Erreur("Ce travail n'est plus dans la liste.")

    def _travailler(self) -> None:
        while True:
            tache = self.queue.get()
            if tache.annulee or tache not in self.taches:
                continue
            tache.etat = "marche"
            try:
                tache.etape = self.preparation or "Préparation…"
                self.pret.wait()
                self.outil.faire(tache)
                tache.etat, tache.etape, tache.progression = "fini", "Terminé", 100
            except Annulee:
                tache.etat = "annulee"
            except Exception as erreur:  # noqa: BLE001 - un travail raté ne doit pas arrêter les suivants
                if tache.annulee:
                    tache.etat = "annulee"
                else:
                    if not isinstance(erreur, Erreur):
                        traceback.print_exc()
                    tache.etat, tache.erreur = "erreur", expliquer(self.outil, erreur)
            finally:
                shutil.rmtree(DONNEES / "en-cours" / tache.id, ignore_errors=True)
                if tache.etat != "erreur" and isinstance(tache.source, Path) and DONNEES / "deposes" in tache.source.parents:
                    shutil.rmtree(tache.source.parent, ignore_errors=True)
                if tache.etat == "annulee" and tache in self.taches:
                    self.taches.remove(tache)


def expliquer(outil, erreur: Exception) -> str:
    if isinstance(erreur, Erreur):
        return str(erreur)
    texte = re.sub(r"\x1b\[[0-9;]*m", "", str(erreur))
    for motif, message in [*getattr(outil, "ERREURS", []),
                           (r"No space left|WinError 112|os error 112", "Il n'y a plus assez de place sur le disque."),
                           (r"MemoryError|bad allocation|not enough memory|DefaultCPUAllocator", "Ton PC manque de mémoire. Ferme d'autres programmes, puis réessaie."),
                           (r"(?i)getaddrinfo|name resolution|timed out|connection (?:refused|reset|aborted)|ConnectError|Max retries|CERTIFICATE_VERIFY",
                            "La connexion a été coupée. Vérifie internet, puis réessaie.")]:
        if re.search(motif, texte):
            return message
    texte = re.sub(r"^ERROR: (\[[^\]]+\] )?|; please report.*", "", texte.strip(), flags=re.S)
    return "Ça n'a pas marché : " + (texte.splitlines() or [type(erreur).__name__])[0][:300]


# --------------------------------------------------------------------------- page


class Requete(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    outil = file = None

    def log_message(self, *_):
        pass

    def repondre(self, contenu, statut=200, type_="application/json; charset=utf-8", **entetes):
        if not isinstance(contenu, bytes):
            contenu = json.dumps(contenu, ensure_ascii=False).encode()
        self.send_response(statut)
        for cle, valeur in {"Content-Type": type_, "Content-Length": str(len(contenu)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                            "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'self'; img-src 'self' https: data: blob:; "
                            "media-src 'self' blob:; style-src 'self' 'unsafe-inline'", **{c.replace("_", "-"): v for c, v in entetes.items()}}.items():
            self.send_header(cle, valeur)
        self.end_headers()
        self.wfile.write(contenu)

    def do_GET(self):
        self.traiter(self.lire)

    def do_POST(self):
        self.traiter(self.agir)

    def traiter(self, faire):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.close_connection = True
            return self.repondre({"erreur": "Hôte refusé."}, 403)
        url = urlsplit(self.path)
        try:
            reponse = faire(unquote(url.path), dict(parse_qsl(url.query)))
            if reponse is not NotImplemented:
                self.repondre({} if reponse is None else reponse)
        except Erreur as erreur:
            self.close_connection = True
            self.repondre({"erreur": str(erreur)}, 400)
        except ConnectionError:
            self.close_connection = True
        except Exception as erreur:  # noqa: BLE001
            traceback.print_exc()
            self.close_connection = True
            self.repondre({"erreur": expliquer(self.outil, erreur)}, 500)

    def lire(self, chemin, p):
        if chemin in STATIQUES and (ICI / STATIQUES[chemin][0]).is_file():
            self.repondre((ICI / STATIQUES[chemin][0]).read_bytes(), type_=STATIQUES[chemin][1])
            return NotImplemented
        if chemin == "/api/fiche":
            return dict(self.outil.FICHE, jus=int(os.environ.get("JUICE_COULEUR", self.outil.FICHE["jus"])), racine=str(RACINE), options=self.outil.options() if hasattr(self.outil, "options") else self.outil.FICHE.get("options", []))
        if chemin == "/api/etat":
            return dict(taches=[t.resume() for t in list(self.file.taches)][:200], preparation=self.file.preparation)
        if chemin == "/api/dossier":
            dossier = trouver(p.get("chemin"))
            return dict(lister(dossier if dossier.is_dir() else dossier.parent, p.get("mot", "")), dossiers_tous=arborescence())
        if chemin == "/api/infos":
            return mesurer(trouver(p.get("chemin")))
        if chemin == "/miniature":
            image = miniature(trouver(p.get("chemin")))
            if not image:
                return self.repondre({}, 404) or NotImplemented
            return self.fichier(image, garder=True)
        if chemin == "/fichier":
            return self.fichier(trouver(p.get("chemin")))
        if chemin == "/avant":
            avant = DONNEES / "originaux" / Path(FICHES.lire(trouver(p.get("chemin"))).get("avant", "?")).name
            if not avant.is_file():
                raise Erreur("La photo de départ n'est plus là.")
            return self.fichier(avant)
        if chemin == "/sous-titres":
            self.repondre(en_vtt(trouver(p.get("chemin")).read_text(encoding="utf-8", errors="replace")).encode(), type_="text/vtt; charset=utf-8")
            return NotImplemented
        self.repondre({"erreur": "Introuvable."}, 404)
        return NotImplemented

    def fichier(self, chemin: Path, garder=False):
        """Par morceaux : indispensable pour avancer dans une vidéo."""
        extension = chemin.suffix.lower().lstrip(".")
        type_ = TYPES.get(extension) or mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"
        if not type_.startswith(("video/", "audio/", "image/")) or extension == "svg":
            type_ = "text/plain; charset=utf-8" if genre(chemin) == "texte" else "application/octet-stream"
        taille = chemin.stat().st_size
        debut, fin, statut = 0, taille - 1, 200
        plage = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if plage and taille and (plage[1] or plage[2]):
            debut = int(plage[1]) if plage[1] else max(0, taille - int(plage[2]))
            fin = min(int(plage[2]), taille - 1) if plage[1] and plage[2] else taille - 1
            statut = 206
            if debut > fin:
                self.repondre(b"", 416, Content_Range=f"bytes */{taille}")
                return NotImplemented
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(fin - debut + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
        self.send_header("Cache-Control", "max-age=86400" if garder else "no-store")
        if statut == 206:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.end_headers()
        with open(chemin, "rb") as f:
            f.seek(debut)
            reste = fin - debut + 1
            while reste > 0 and (bloc := f.read(min(1 << 18, reste))):
                self.wfile.write(bloc)
                reste -= len(bloc)
        return NotImplemented

    def agir(self, chemin, p):
        taille = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("X-Atelier") != "1":  # un autre site ne peut pas ajouter cet en-tête
            self.close_connection = True
            raise Erreur("Demande refusée.")
        if chemin == "/api/deposer":
            return self.deposer(p.get("nom", "fichier"), taille)
        if taille > 5_000_000:
            self.close_connection = True
            raise Erreur("Demande trop grosse.")
        corps = json.loads(self.rfile.read(taille) or b"{}")
        if chemin == "/api/lancer":
            source = corps.get("source")
            if self.outil.FICHE["entree"] == "fichiers":
                source = depot(source)
            taches = self.outil.preparer(source, corps.get("options") or {}, str(corps.get("dossier") or ""), corps.get("apercu") or {})
            self.file.ajouter(taches)
            return dict(nombre=len(taches))
        if chemin == "/api/apercu":
            self.file.pret.wait(60)
            return self.outil.apercu(str(corps.get("source", "")).strip())
        if chemin == "/api/essai":
            self.repondre(self.outil.essai(corps.get("options") or {}, str(corps.get("source", ""))), type_="audio/mpeg")
            return NotImplemented
        if chemin == "/api/action":
            return dict(chemin=relatif(self.outil.action(trouver(corps.get("chemin")), corps)))
        if chemin == "/api/taches":
            tache = self.file.trouver(corps.get("id", ""))
            if corps.get("geste") == "relancer":
                tache.remettre()
                self.file.queue.put(tache)
            elif tache.etat in ("attente", "marche"):
                tache.annulee = True
                if tache.etat == "attente":
                    self.file.taches.remove(tache)
            else:
                self.file.taches.remove(tache)
            return None
        if chemin == "/api/nettoyer":
            self.file.taches[:] = [t for t in self.file.taches if t.etat in ("attente", "marche")]
            return None
        if chemin == "/api/nouveau-dossier":
            dossier = trouver(corps.get("dans")) / nom_propre(corps.get("nom", ""))
            if dossier.exists():
                raise Erreur("Un dossier porte déjà ce nom.")
            dossier.mkdir()
            return dict(chemin=relatif(dossier))
        if chemin == "/api/renommer":
            return dict(chemin=relatif(renommer(trouver(corps.get("chemin")), str(corps.get("nom", "")))))
        if chemin == "/api/deplacer":
            vers = trouver(corps.get("vers"))
            return dict(chemins=[relatif(deplacer(trouver(c), vers)) for c in corps.get("chemins", [])])
        if chemin == "/api/supprimer":
            for c in corps.get("chemins", []):
                supprimer(trouver(c))
            return None
        if chemin == "/api/enregistrer-texte":
            cible = libre(trouver(corps.get("chemin")).parent / (nom_propre(corps.get("nom", ""), "Texte") + ".txt"))
            cible.write_text(str(corps.get("texte", "")), encoding="utf-8")
            return dict(chemin=relatif(cible))
        raise Erreur("Demande inconnue.")

    def deposer(self, nom, taille):
        """Reçoit un fichier glissé dans la page."""
        if taille > shutil.disk_usage(DONNEES).free - 300_000_000:
            self.close_connection = True
            raise Erreur("Il n'y a plus assez de place sur le disque.")
        cle = uuid.uuid4().hex
        dossier = DONNEES / "deposes" / cle
        dossier.mkdir(parents=True)
        propre = nom_propre(nom, "fichier")
        with open(dossier / propre, "wb") as f:
            while taille > 0 and (bloc := self.rfile.read(min(1 << 20, taille))):
                f.write(bloc)
                taille -= len(bloc)
        if taille:
            shutil.rmtree(dossier, ignore_errors=True)
            raise Erreur("L'envoi du fichier a été interrompu.")
        return dict(cle=cle, nom=propre)


def depot(cles) -> list[Path]:
    """Les fichiers déposés dans la page, à partir de leurs clés."""
    trouves = []
    for cle in cles if isinstance(cles, list) else []:
        if re.fullmatch(r"[0-9a-f]{32}", str(cle)):
            trouves += [f for f in (DONNEES / "deposes" / cle).glob("*") if f.is_file()]
    if not trouves:
        raise Erreur("Choisis d'abord un fichier.")
    return trouves


def en_taches(fichiers: list[Path], options: dict, dossier: str) -> list[Tache]:
    return [Tache(f.stem, dossier, options, f) for f in fichiers]


def sous_processus(tache: Tache, commande: list, lire) -> int:
    """Lance un programme et donne chaque ligne à « lire ». Annuler le travail arrête le programme."""
    p = subprocess.Popen([str(c) for c in commande], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=SANS_CONSOLE)

    def guetter():
        while p.poll() is None:
            if tache.annulee:
                p.kill()
            time.sleep(.3)
    threading.Thread(target=guetter, daemon=True).start()
    for ligne in p.stdout:
        lire(ligne.decode("utf-8", "replace").rstrip())
    code = p.wait()
    if tache.annulee:
        raise Annulee
    return code


RACINE.mkdir(parents=True, exist_ok=True)
DONNEES.mkdir(parents=True, exist_ok=True)
FICHES = Fiches()


class Serveur(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # la page a changé de vidéo : rien d'anormal
            traceback.print_exc()


def main() -> None:
    sys.modules["atelier"] = sys.modules["__main__"]  # les outils importent ce même module
    for reste in ("en-cours", "deposes"):  # coupures précédentes
        shutil.rmtree(DONNEES / reste, ignore_errors=True)
    Requete.outil = importlib.import_module(sys.argv[1])
    Requete.file = File(Requete.outil)
    serveur = Serveur(("127.0.0.1", int(os.environ.get("PORT", "0"))), Requete)
    print(f"{Requete.outil.FICHE['nom']} : http://127.0.0.1:{serveur.server_address[1]}/", flush=True)
    serveur.serve_forever()


if __name__ == "__main__":
    main()
