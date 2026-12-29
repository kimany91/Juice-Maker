"""Lance les projets, suit leur sortie, détecte leur page web et les fichiers qu'ils produisent."""

from __future__ import annotations

import codecs
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import bases, lecture, milvus, outils, services
from .analyse import lire_texte
from .formulaires import arguments
from .interface import completer_sorties
from .ia_locale import ia
from .installation import GREFFON, App
from .outils import EXE, ErreurJuice

ANSI = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[()][A-Z0-9])")
URL_LOCALE = re.compile(
    r"(?:(https?)://|(?<![\w.:/@-]))(localhost|\d{1,3}(?:\.\d{1,3}){3}|\[::1?\]|" + re.escape(socket.gethostname()) + r"(?:\.local)?)"
    r"(?::(\d{2,5})(?!\d))?(/[^\s\"'<>)\]]*)?", re.I)


def pages_annoncees(texte: str) -> list[str]:
    """Adresses de ce PC écrites par un programme, sur « localhost » ou sur l'adresse du réseau (192.168…)."""
    pages = []
    for m in URL_LOCALE.finditer(texte):
        protocole, hote, port, chemin = m[1], m[2].lower(), m[3], (m[4] or "/").rstrip(".,;")
        if not port and not protocole:
            continue
        port = port or ("443" if protocole.lower() == "https" else "80")
        hotes = [hote] if hote in ("localhost", "[::1]") else ["127.0.0.1"]
        if hote[0].isdigit() and not hote.startswith(("127.", "0.")):
            if not outils.adresse_du_pc(hote):
                continue  # une box, une imprimante… pas ce programme
            hotes.append(hote)  # il n'écoute peut-être que sur le réseau
        pages += [f"{(protocole or 'http').lower()}://{h}:{port}{chemin or '/'}" for h in hotes]
    return list(dict.fromkeys(pages))


LIGNES_MAX = 4000
IGNORES = {".git", "node_modules", "__pycache__", "site-packages", ".venv", "venv", ".next", ".ipynb_checkpoints"}


def photographier(racine: Path) -> dict[str, tuple[int, int]]:
    """Date et taille de chaque fichier, pour repérer ensuite ce qui a été créé."""
    vus: dict[str, tuple[int, int]] = {}
    for dossier, sous, fichiers in os.walk(racine):
        sous[:] = [d for d in sous if d not in IGNORES and not d.endswith(".egg-info")]
        for nom in fichiers:
            if nom.endswith((".pyc", ".log")) or nom.startswith(".juice-"):
                continue
            chemin = os.path.join(dossier, nom)
            try:
                s = os.stat(chemin)
            except OSError:
                continue
            vus[chemin] = (s.st_mtime_ns, s.st_size)
        if len(vus) > 30_000:
            break
    return vus


# Panne reconnue dans la sortie -> (explication, réparation possible)
PANNES = [
    (r"Could not find any ADB device", "Je ne vois pas de téléphone. Branche-le en USB, puis active « Débogage USB » dans ses « Options pour les développeurs » "
     "(elles apparaissent après 7 appuis sur « Numéro de build », dans « À propos du téléphone »).", "relancer"),
    (r"Device is unauthorized|device unauthorized", "Ton téléphone attend ton accord : déverrouille-le et accepte le débogage USB.", "relancer"),
    (r"name 'BaseApplication' is not defined|No module named '(?:fcntl|pwd|grp|resource|termios|pty)'",
     "Ce projet est fait pour Linux : il utilise une fonction qui n'existe pas dans Windows. Le réinstaller n'y changera rien.", "remplacer"),
    (r'(?i)(?:relation|table) ["`]([\w.]+)["`] does not exist', "La base de données est là, mais il manque la table « {0} ». Le projet la crée peut-être avec une commande à part, "
     "décrite dans son mode d'emploi.", ""),
    (r"(?i)(?:psycopg|pymysql|mysql|pymongo|milvus|sqlalchemy|asyncpg)[\s\S]{0,1500}(?:connection refused|10061|could not connect|fail(?:ed)? connecting)",
     "Ce projet cherche une base de données qui n'est pas installée sur ce PC. Juice Maker ne sait pas la fournir.", "remplacer"),
    (r"429 (?:Client Error: )?Too Many Requests", "Le site des modèles refuse pour l'instant : trop de demandes. Attends quelques minutes, puis relance l'app.", ""),
    (r"Error\(s\) in loading state_dict",
     "Une dépendance n'a pas la version que ce projet attend. Clique sur « Réinstaller » ; si ça continue, le projet est incompatible.", "reinstaller"),
    (r"ModuleNotFoundError: No module named '([^']+)'", "Il manque une dépendance que le projet n'avait pas déclarée : {0}.", "paquet"),
    (r"Cannot find module '([^'./\\][^']*)'", "Il manque le module JavaScript {0}. Réinstalle l'app.", "reinstaller"),
    (r"CUDA out of memory|OutOfMemoryError", "La carte graphique n'a pas assez de mémoire. Essaie avec une taille ou une qualité plus petite.", ""),
    (r"Torch not compiled with CUDA|No CUDA GPUs|CUDA is not available|Found no NVIDIA driver", "Ce projet demande une carte graphique NVIDIA. Cherche une option « device » et mets-la sur « cpu », ce sera plus lent.", ""),
    (r"(?:Address already in use|EADDRINUSE|10048|Cannot find empty port)", "Le port réseau de l'app est déjà pris par un autre programme. Ferme-le et relance.", ""),
    (r"(?i)(?:invalid|missing|incorrect|no|provide|set)[^\n]{0,40}(?:api[_ -]?key|\b(?:access |auth |hf_)?token\b)|api_key client option must be set|401 Unauthorized|UnauthorizedError|authentication token is not valid", "Ce projet passe par un service en ligne qui exige un compte personnel. Juice Maker ne peut pas s'y connecter à ta place.", ""),
    (r"(?i)ffprobe[^\n]*(?:not found|introuvable|WinError 2)|No such file or directory: 'ffprobe'", "Ce projet a besoin de ffprobe, qui n'est pas installé sur cet ordinateur.", ""),
    (r"No such file or directory: '([^']+)'|FileNotFoundError: ([^\n]+)", "Un fichier est introuvable : {0}. Le projet attend peut-être un fichier à télécharger à part (voir le mode d'emploi).", ""),
    (r"KeyError: '([A-Z][A-Z0-9_]{3,})'", "Ce projet attend un réglage que lui seul connaît : {0}. Son mode d'emploi explique à quoi il sert.", ""),
    (r"No space left on device|WinError 112", "Il n'y a plus assez de place sur le disque.", ""),
    (r"EOFError|EOF when reading a line", "Le programme attendait une réponse au clavier.", ""),
    (r"cannot import name '([^']+)' from|AttributeError: [^\n]*has no attribute",
     "Une dépendance n'a pas la version que ce projet attend. Clique sur « Réinstaller » ; si ça continue, le projet est incompatible.", "reinstaller"),
    (r"error: (the following arguments are required: [^\n]+)", "Il manque des informations : {0}.", ""),
]


# Ce que dit Python quand une page web n'a pas la forme attendue, et de quoi reconnaître un programme qui en lit.
PAGE_INATTENDUE = re.compile(
    r"^(?:IndexError: |KeyError: |StopIteration|(?:[\w.]+\.)?JSONDecodeError: |(?:Attribute|Type)Error: .*NoneType)", re.M)
LIT_LE_WEB = re.compile(
    r"^\s*(?:from|import)\s+(?:[\w., ]*,\s*)?(?:requests|bs4|httpx|aiohttp|cloudscraper|curl_cffi|mechanize|urllib\.request|selenium)\b", re.M)
SITE = re.compile(r"https?://(?:www\.|m\.)?((?:[a-z0-9-]+\.)+[a-z]{2,})")
PAS_LE_SITE = re.compile(r"(?:^|\.)(?:github\.com|githubusercontent\.com|python\.org|pypi\.org|w3\.org|google\.com)$")


def site_change(fin: str, projet: Path, date: str = "") -> str:
    """Explication si l'erreur vient d'un site web qui n'a plus la forme que le programme attend, sinon ""."""
    pile = fin.rpartition("Traceback (most recent call last)")[2]
    erreur = PAGE_INATTENDUE.search(pile)
    if not erreur or re.match(r"KeyError: '[A-Z][A-Z0-9_]{3,}'", pile[erreur.start():]):
        return ""
    for chemin in reversed(re.findall(r'^\s*File "([^"]+)", line \d+', pile, re.M)):
        fichier = Path(chemin)
        if projet not in fichier.parents:
            continue
        code = lire_texte(fichier)
        sites = [s for s in SITE.findall(code) if not PAS_LE_SITE.search(s)]
        if sites and LIT_LE_WEB.search(code):
            depuis = f" (projet de {date[:4]})" if date[:4].isdigit() else ""
            return (f"Ce programme lit les pages de {max(sites, key=sites.count)} et n'y trouve pas ce qu'il cherche. "
                    "Vérifie d'abord ce que tu as tapé. Si c'est juste, le site a sans doute changé depuis que le programme "
                    f"a été écrit{depuis} : le réinstaller n'y fera rien, il en faut un plus récent.")
    return ""


class Execution:
    """Un lancement d'une entrée d'une app."""

    serveurs: services.Lot | None = None

    def __init__(self, app: App, entree: dict, valeurs: dict, adresse_ia: str = ""):
        self.app, self.entree = app, entree
        self.lignes: list[str] = [""]
        self.retirees = 0  # lignes déjà oubliées pour limiter la mémoire
        self.etat = "demarrage"
        self.url = ""
        self.integrable = True
        self.code: int | None = None
        self.panne: dict | None = None
        self.fichiers: list[dict] = []
        self.debut = time.time()
        self.fin: float | None = None
        self.arret_demande = False
        self._verrou = threading.Lock()
        self._retour_chariot = False
        self._candidats: list[str] = []
        self._guet = False

        composant = app.infos["composants"][entree["composant"]]
        self.dossier = (app.projet / composant["dossier"]).resolve()
        if entree["genre"] == "bureau" and composant["type"] == "executable":
            # Comme un double-clic : certains logiciels cherchent leurs fichiers à côté d'eux.
            self.dossier = Path(entree["commande"][0].replace("{projet}", str(app.projet))).resolve().parent
        habituel = entree.get("port")
        # On garde le port habituel du projet s'il est libre : certains le supposent en dur.
        libre = habituel and not outils.port_ouvert(habituel)
        self.port = habituel if libre else outils.port_libre()
        self.serveurs = services.prendre(app)
        try:
            self._demarrer(app, entree, valeurs, composant, adresse_ia)
        except BaseException:
            services.rendre(self.serveurs)
            raise

    def _demarrer(self, app: App, entree: dict, valeurs: dict, composant: dict, adresse_ia: str) -> None:
        postgres = self.serveurs and self.serveurs.postgres
        self._ajouts = postgres.ajouts if postgres else 0
        if self.serveurs:
            services.accorder_env(app)
        env = app.variables()
        env["PYTHONPATH"] = os.pathsep.join(
            str(p) for p in (GREFFON, self.dossier, self.dossier / "src") if p.is_dir())
        if composant["type"] == "executable" and entree["genre"] == "bureau":  # FreeCAD et d'autres ont leur propre Python, à ne pas dérégler
            for cle in ("PYTHONPATH", "PYTHONUTF8", "PYTHONIOENCODING"):
                env.pop(cle, None)
            if any(self.dossier.glob("Qt[56]Core.dll")) and not (self.dossier / "platforms").exists():
                # FreeCAD range les pièces de Qt ailleurs et ne les retrouve pas toujours.
                if qt := next(self.dossier.parent.glob("lib/qt*/plugins/platforms"), None) or next(self.dossier.glob("**/plugins/platforms"), None):
                    env["QT_PLUGIN_PATH"] = str(qt.parent)
        if entree["genre"] != "bureau":
            env["JUICE_PAGE"] = "1"  # greffon : une page ouverte par le programme arrive ici, pas dans le navigateur
        if entree["genre"] == "web":
            env.update(PORT=str(self.port), GRADIO_SERVER_PORT=str(self.port), HOST="127.0.0.1")
            if composant["type"] == "python":
                # Remplace l'ouverture du navigateur : la page s'affiche dans Juice Maker.
                env["BROWSER"] = f'"{app.python.as_posix()}" -c pass %s'
            else:
                env["BROWSER"] = "none"
        if adresse_ia:
            env.update(ia.variables(adresse_ia))
            for champ in app.infos["env"]:  # DEEPSEEK_API_KEY, OPENROUTER_API_KEY… : même traitement
                if champ["cle"].endswith("API_KEY") and not env.get(champ["cle"]):
                    env[champ["cle"]] = "juice-maker"
        # Les fichiers créés sans dossier précis vont là où le programme démarre, puis dans la galerie.
        self._valeurs = completer_sorties(entree.get("formulaire") or {}, valeurs, self.dossier)
        commande = self._commande(entree, valeurs)
        self.avant = None
        if entree["genre"] in ("formulaire", "console"):
            self.avant = photographier(self.dossier)
            self.avant.update({str(c): (s.st_mtime_ns, s.st_size) for c, s in self._fichiers_saisis()})
        visible = [Path(commande[0]).name, *commande[1:]]
        self._ecrire("$ " + " ".join(f'"{c}"' if " " in c else c for c in visible) + "\n")
        try:
            self.processus = outils.demarrer(
                commande, cwd=self.dossier, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT)
        except OSError as erreur:
            raise ErreurJuice(f"Le programme n'a pas pu démarrer : {erreur}") from erreur
        threading.Thread(target=self._lire, daemon=True).start()
        if entree["genre"] == "web":
            threading.Thread(target=self._attendre_page, daemon=True).start()
        elif entree["genre"] == "bureau":
            self.etat = "pret"

    def _commande(self, entree: dict, valeurs: dict) -> list[str]:
        app = self.app
        node = npm = ""
        if any(c["type"] == "node" for c in app.infos["composants"]):
            node, npm = map(str, outils.node())
        remplacements = {
            "{python}": str(app.python), "{bin}": str(app.bin), "{exe}": EXE, "{port}": str(self.port),
            "{node}": node, "{npm}": npm, "{projet}": str(app.projet),
        }
        commande = []
        for morceau in entree["commande"]:
            if morceau == "{juice}":
                commande += outils.commande_interne()
                continue
            for cle, valeur in remplacements.items():
                morceau = morceau.replace(cle, valeur)
            commande.append(morceau)
        try:
            commande += arguments(entree.get("formulaire") or {}, self._valeurs)
        except ValueError as erreur:
            raise ErreurJuice(str(erreur)) from erreur
        if entree["genre"] == "web" and entree["commande"][0] == "{juice}":
            commande.append(str(self.dossier))
        return commande

    # ---------------------------------------------------------------- sortie

    def _ecrire(self, texte: str) -> None:
        texte = ANSI.sub("", texte)
        with self._verrou:
            for morceau in re.split(r"(\r\n|\n|\r)", texte):
                if morceau in ("\n", "\r\n"):
                    self.lignes.append("")
                    self._retour_chariot = False
                elif morceau == "\r":
                    self._retour_chariot = True  # barre de progression : la suite remplace la ligne
                elif morceau:
                    if self._retour_chariot:
                        self.lignes[-1] = ""
                        self._retour_chariot = False
                    self.lignes[-1] += morceau
            surplus = len(self.lignes) - LIGNES_MAX
            if surplus > 500:
                del self.lignes[:surplus]
                self.retirees += surplus

    def _lire(self) -> None:
        decodeur = codecs.getincrementaldecoder("utf-8")("replace")
        reste = ""
        while True:
            bloc = self.processus.stdout.read1(65536)
            if not bloc:
                break
            texte = decodeur.decode(bloc)
            self._ecrire(texte)
            if self.entree["genre"] != "bureau" and not self.url:
                reste = (reste + ANSI.sub("", texte))[-2000:]
                # Le dernier mot peut être coupé en deux (« :80 » puis « 80 ») : on attend la suite.
                for url in pages_annoncees(re.sub(r"\S+\Z", "", reste)):
                    if url not in self._candidats:
                        self._candidats.append(url)
                if self._candidats and self.entree["genre"] != "web" and not self._guet:
                    self._guet = True
                    threading.Thread(target=self._attendre_page, daemon=True).start()
        self.code = self.processus.wait()
        self.fin = time.time()
        # L'état change en dernier : dès qu'il est lu, l'explication et les fichiers doivent être là.
        try:
            if self.code and not self.arret_demande:
                self.panne = self._diagnostiquer()
            if self.avant is not None:
                self.fichiers = self._nouveaux_fichiers()
        finally:
            self.url = ""
            self.etat = "arrete" if self.arret_demande else "erreur" if self.code else "termine"
            services.rendre(self.serveurs)

    def _diagnostiquer(self) -> dict | None:
        fin = "\n".join(self.lignes[-120:])
        if self.serveurs and (postgres := self.serveurs.postgres):
            postgres.completer()
            if postgres.ajouts > self._ajouts:
                return dict(message="Il manquait un nom dans la base de données. Je viens de l'ajouter : relance l'app.", reparation="relancer", detail="")
        if message := site_change(fin, self.app.projet, self.app.infos.get("date", "")):
            return dict(message=message, reparation="remplacer", detail="")
        serveurs = lecture.serveurs_exiges(self.app.projet)
        for motif, message, reparation in PANNES:
            trouve = re.search(motif, fin)
            if trouve and not (serveurs and reparation in ("", "remplacer")):
                detail = next((g for g in trouve.groups() if g), "") if trouve.groups() else ""
                return dict(message=message.format(detail), reparation=reparation, detail=detail)
        if not self.app.infos.get("base") and re.search(r"(?i)postgres|psycopg|asyncpg|5432|prisma", fin) and bases.besoin(self.app.projet):
            return dict(message="Ce projet range ses données dans PostgreSQL. Juice Maker sait maintenant le fournir : réinstalle l'app.", reparation="reinstaller", detail="")
        if not self.app.infos.get("milvus") and re.search(r"(?i)milvus|19530", fin) and milvus.besoin(self.app.projet):
            return dict(message="Ce projet range ses données dans Milvus. Juice Maker sait maintenant le fournir : réinstalle l'app.", reparation="reinstaller", detail="")
        if serveurs:
            return dict(message=f"Ce projet a besoin de {serveurs} : à installer et à régler à part, Juice Maker ne le fait pas. "
                                "Le relancer n'y changera rien.", reparation="remplacer", detail="")
        return None

    # ---------------------------------------------------------------- page web

    def _attendre_page(self) -> None:
        web = self.entree["genre"] == "web"
        depart = [f"http://127.0.0.1:{self.port}/" + self.entree.get("page", "")] if web else []
        debut = prochain = time.time()
        prochain += 4
        while self.processus.poll() is None and not self.arret_demande and not self.url:
            trouves = []
            if web and time.time() > prochain:
                # Rien d'annoncé : on regarde quels ports ce programme a ouverts.
                prochain = time.time() + (2 if time.time() - debut < 60 else 6)
                trouves = [f"http://{a}/" for a in outils.pages_ouvertes(self.processus.pid)]
            for url in [*self._candidats, *depart, *trouves]:
                statut, entetes = self._essayer(url)
                if statut is None:
                    continue
                html = statut == 200 and "html" in (entetes.get("Content-Type") or "").lower()
                if (not web or url in trouves) and not html:
                    continue  # un service interne, pas une page faite pour toi
                if statut in (404, 405) and url.count("/") == 3:
                    # Une API sans page d'accueil : sa documentation interactive sert d'interface.
                    autre, entetes_doc = self._essayer(url + "docs")
                    if autre == 200:
                        url, entetes = url + "docs", entetes_doc
                cadre = (entetes.get("X-Frame-Options") or "").upper()
                politique = entetes.get("Content-Security-Policy") or ""
                self.integrable = (cadre not in ("DENY", "SAMEORIGIN") and "frame-ancestors" not in politique
                                   and not url.startswith("https:"))  # certificat maison : refusé dans un cadre
                self.url, self.etat = url, "pret"
                return
            time.sleep(0.4)

    @staticmethod
    def _essayer(url: str):
        local = ssl.create_default_context()
        local.check_hostname, local.verify_mode = False, ssl.CERT_NONE  # seulement des adresses de ce PC
        ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=local))
        try:
            with ouvreur.open(urllib.request.Request(url, headers={"Accept": "text/html"}), timeout=5) as r:
                return r.status, r.headers
        except urllib.error.HTTPError as erreur:
            return erreur.code, erreur.headers
        except (OSError, ValueError):
            return None, {}
        except Exception:  # noqa: BLE001 - réponse non HTTP : ce n'est pas la page
            return None, {}

    # ---------------------------------------------------------------- fichiers produits

    def _fichiers_saisis(self):
        """Fichiers désignés dans le formulaire : une sortie peut être ailleurs sur le disque."""
        def textes(valeurs: dict):
            yield from (v for v in (valeurs.get("champs") or {}).values() if isinstance(v, str))
            if valeurs.get("sous_valeurs"):
                yield from textes(valeurs["sous_valeurs"])

        for texte in textes(self._valeurs):
            if not texte or "\n" in texte or len(texte) > 400:
                continue
            chemin = self.dossier / texte
            try:
                candidats = [chemin] if chemin.is_file() else list(chemin.iterdir())[:500] if chemin.is_dir() else []
                yield from [(c, c.stat()) for c in candidats if c.is_file()]
            except (OSError, ValueError):
                continue

    def _nouveaux_fichiers(self) -> list[dict]:
        apres = photographier(self.dossier)
        apres.update({str(c): (s.st_mtime_ns, s.st_size) for c, s in self._fichiers_saisis()})
        nouveaux = {c for c, etat in apres.items() if self.avant.get(c) != etat}
        resultat = []
        for chemin in sorted(nouveaux, key=lambda c: -os.path.getmtime(c) if os.path.exists(c) else 0)[:200]:
            if not os.path.exists(chemin):
                continue
            try:
                nom = Path(chemin).relative_to(self.dossier).as_posix()
            except ValueError:
                nom = Path(chemin).name
            resultat.append(dict(nom=nom, chemin=chemin, taille=os.path.getsize(chemin)))
        return resultat

    # ---------------------------------------------------------------- pilotage

    def envoyer(self, texte: str) -> None:
        if self.processus.poll() is None:
            self._ecrire(texte + "\n")
            try:
                self.processus.stdin.write((texte + "\n").encode())
                self.processus.stdin.flush()
            except OSError:
                pass

    def arreter(self) -> None:
        if self.processus.poll() is None:
            self.arret_demande = True
        outils.tuer(self.processus)

    @property
    def en_cours(self) -> bool:
        return self.etat in ("demarrage", "pret")

    def resume(self, depuis: int = 0) -> dict:
        with self._verrou:
            debut = max(depuis, self.retirees)
            lignes = self.lignes[debut - self.retirees:]
            total = self.retirees + len(self.lignes)
        return dict(
            etat=self.etat, url=self.url, integrable=self.integrable, code=self.code, panne=self.panne,
            depuis=debut, lignes=lignes, total=total, fichiers=self.fichiers,
            duree=round((self.fin or time.time()) - self.debut, 1))


def servir_dossier(port: int, dossier: str) -> None:
    """Petit serveur pour les projets qui ne sont que des pages HTML."""
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    class Silencieux(SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    Silencieux.extensions_map = {**Silencieux.extensions_map, ".js": "text/javascript",
                                 ".mjs": "text/javascript", ".wasm": "application/wasm"}
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    ThreadingHTTPServer(("127.0.0.1", port), partial(Silencieux, directory=dossier)).serve_forever()
