"""PostgreSQL fourni par Juice Maker, pour les projets qui rangent leurs données dedans.

Le moteur est téléchargé une seule fois. Chaque app a ses propres données, dans apps/<id>/base : elles
partent avec elle. Le serveur tourne pendant que l'app tourne, et n'écoute que cet ordinateur.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import unquote

from . import outils
from .analyse import lire_texte
from .outils import EXE, OUTILS, WINDOWS, ErreurJuice

# Les fichiers officiels de PostgreSQL, repris sur npm par le projet embedded-postgres. L'extension « vector »
# n'existe pour Windows qu'avec la version 16 : les projets qui la demandent ont celle-là, les autres la 18.
VERSIONS = {
    18: ("18.7.0-beta.19", {
        "windows-x64": "kDpdkqevQukNc6SLj4X0C97RaDFz2OM5JhxDiDXoAv5R9+AdYZjdNED56aZPuE0z46cCTchna++RBnQph5i7gQ==",
        "linux-x64": "AtioykrKVZ5N+LNJWnxt1GW3p7yol7/s5nfcvnIpYR6jlCk+c3hHyHgc2c4tK5yeXC/+0uS1Wt53giu22C2yOA=="}),
    16: ("16.16.0-beta.19", {
        "windows-x64": "gZaGX69jDQLBTVfw0NjgmsJvMVSkdaS24z/jXRgfpQX4oiQ2KGIGsxEpAleCGGYC7ZxWEZcAo7yGHhE0IXGQhg==",
        "linux-x64": "99xFwRl+/dokUUBDjUC42CKUrWU+o9iJlbk4U7/S0RJ3fN3I2g3Dmcj1SBgKllrgvFXPRboqMB+SsApm6/W9EQ=="}),
}
VECTOR_WINDOWS = ("https://conda.anaconda.org/conda-forge/win-64/pgvector-0.8.6-h2466b09_0.conda",
                  "5730998991a2b7349c4253ed7881f339bd43d005949b655edc616cca8caf21dd")
_verrou, _verrou_moteur = threading.RLock(), threading.RLock()
_ouvertes: dict[Path, "Base"] = {}


# --------------------------------------------------------------------------- le moteur


def moteur(majeure: int = 18) -> Path:
    """Le dossier de PostgreSQL (bin, lib, share), téléchargé au premier besoin."""
    version, empreintes = VERSIONS[majeure]
    dossier = OUTILS / f"postgres-{version}"
    with _verrou_moteur:
        if dossier.exists():
            return dossier
        systeme = "windows-x64" if WINDOWS else f"{'darwin' if sys.platform == 'darwin' else 'linux'}-{outils._architecture()}"
        contenu = outils.telecharger(f"https://registry.npmjs.org/@embedded-postgres/{systeme}/-/{systeme}-{version}.tgz")
        attendue = empreintes.get(systeme)
        if not attendue:
            fiche = json.loads(outils.telecharger(f"https://registry.npmjs.org/@embedded-postgres/{systeme}/{version}"))
            attendue = fiche["dist"]["integrity"].removeprefix("sha512-")
        if base64.b64encode(hashlib.sha512(contenu).digest()).decode() != attendue:
            raise ErreurJuice("Le fichier de PostgreSQL téléchargé est abîmé. Réessaie.")
        provisoire = OUTILS / "postgres-provisoire"
        outils.supprimer_dossier(provisoire)
        provisoire.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(contenu)) as archive:
            utiles = [m for m in archive.getmembers() if m.name.startswith("package/native/") and "/include/" not in m.name
                      and not re.search(r"\.a$|/bin/wx[^/]*$", m.name)]
            archive.extractall(outils.chemin_long(provisoire), members=utiles, filter="data")
        natif = provisoire / "package/native"
        liens = natif / "pg-symlinks.json"
        if liens.exists() and not WINDOWS:
            for lien in json.loads(liens.read_text("utf-8")):
                source, cible = (natif / lien[c].removeprefix("native/") for c in ("source", "target"))
                if natif.resolve() in cible.resolve().parents and source.exists() and not cible.exists():
                    cible.symlink_to(source.name if source.parent == cible.parent else source)
        if WINDOWS and not (outils.dll_systeme() / "msvcp140.dll").exists():  # PC neuf
            _depuis_pypi("msvc-runtime", r"win_amd64\.whl$", lambda nom: natif / "bin" / Path(nom).name if nom.endswith(".dll") else None)
        natif.rename(dossier)
        outils.supprimer_dossier(provisoire)
        return dossier


def ajouter_vector(majeure: int) -> None:
    """L'extension « vector », absente du moteur, que demandent les projets d'IA."""
    racine = moteur(majeure)
    with _verrou_moteur:
        partage = next(racine.glob("share/**/extension/plpgsql.control")).parent
        if (partage / "vector.control").exists():
            return
        modules = next(p for p in racine.glob("lib/**/*") if p.stem == "pgcrypto").parent

        def ranger(nom: str) -> Path | None:
            fichier = Path(nom).name
            if re.fullmatch(r"vector\.(dll|so|dylib)", fichier):
                return modules / fichier
            return partage / fichier if re.fullmatch(r"vector(--[\w.-]+)?\.(sql|control)", fichier) else None

        if WINDOWS:
            if majeure != 16:
                raise ErreurJuice("L'extension vector n'existe pas pour cette version de PostgreSQL.")
            contenu = outils.telecharger(VECTOR_WINDOWS[0])
            outils.verifier_empreinte(contenu, VECTOR_WINDOWS[1], "pgvector")
            with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
                serre = archive.read(next(n for n in archive.namelist() if n.startswith("pkg-")))
            with tarfile.open(fileobj=io.BytesIO(_desserrer(serre, racine / "bin/libzstd.dll"))) as archive:
                fichiers = {m.name: archive.extractfile(m).read() for m in archive.getmembers() if m.isfile() and ranger(m.name)}
            for nom in sorted(fichiers, key=lambda n: n.endswith(".control")):
                ranger(nom).write_bytes(fichiers[nom])
            return
        arm = outils._architecture() == "arm64"
        motif = f"macosx.*{'arm64' if arm else 'x86_64'}" if sys.platform == "darwin" else f"manylinux.*{'aarch64' if arm else 'x86_64'}"
        dossier = {16: "/pginstall/", 18: "/pginstall18/"}[majeure]
        _depuis_pypi("pixeltable-pgserver", rf"cp313-cp313-{motif}\.whl$", lambda n: ranger(n) if dossier in n else None, "0.7.2")


def _desserrer(contenu: bytes, bibliotheque: Path) -> bytes:
    """Décompresse du Zstandard avec la DLL livrée dans PostgreSQL : Python ne sait le faire que depuis la 3.14."""
    import ctypes

    zstd = ctypes.CDLL(str(bibliotheque))
    zstd.ZSTD_decompress.restype = ctypes.c_size_t
    zstd.ZSTD_decompress.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    zstd.ZSTD_isError.argtypes = [ctypes.c_size_t]
    place = ctypes.create_string_buffer(20_000_000)
    taille = zstd.ZSTD_decompress(place, len(place), contenu, len(contenu))
    if zstd.ZSTD_isError(taille):
        raise ErreurJuice("L'extension vector téléchargée est abîmée. Réessaie.")
    return place.raw[:taille]


def _depuis_pypi(paquet: str, motif: str, ranger, version: str = "") -> None:
    """Sort quelques fichiers d'un paquet Python, sans l'installer. ranger(nom) -> où le mettre, ou None."""
    fiche = json.loads(outils.telecharger(f"https://pypi.org/pypi/{paquet}/{version + '/' if version else ''}json"))
    fichier = next((f for f in fiche["urls"] if re.search(motif, f["filename"])), None)
    if not fichier:
        raise ErreurJuice(f"{paquet} n'existe pas pour cet ordinateur.")
    contenu = outils.telecharger(fichier["url"])
    outils.verifier_empreinte(contenu, fichier["digests"]["sha256"], fichier["filename"])
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        # Le fichier .control en dernier : c'est lui qui dit que tout est là.
        for nom in sorted(archive.namelist(), key=lambda n: n.endswith(".control")):
            if cible := ranger(nom):
                cible.write_bytes(archive.read(nom))


# --------------------------------------------------------------------------- parler au serveur


def requete(port: int, sql: str, base: str = "postgres", role: str = "postgres") -> list[tuple]:
    """Envoie du SQL et renvoie les lignes obtenues. Le moteur est livré sans psql : on parle son langage."""
    with socket.create_connection(("127.0.0.1", port), timeout=120) as prise, prise.makefile("rb") as flux:
        reglages = "\0".join(["user", role, "database", base, "client_encoding", "UTF8", "", ""]).encode()
        prise.sendall(struct.pack("!II", len(reglages) + 8, 196608) + reglages)
        envoyee, erreur, lignes = False, "", []
        while True:
            entete = flux.read(5)
            if len(entete) < 5:
                raise ErreurJuice(erreur or "La base de données a coupé la communication.")
            genre, corps = entete[:1], flux.read(struct.unpack("!I", entete[1:])[0] - 4)
            if genre == b"E":
                champs = {c[:1]: c[1:].decode("utf-8", "replace") for c in corps.split(b"\0") if c}
                erreur = erreur or champs.get(b"M", "erreur")
            elif genre == b"D":
                ligne, place = [], 2
                for _ in range(struct.unpack("!H", corps[:2])[0]):
                    taille = struct.unpack("!i", corps[place:place + 4])[0]
                    place += 4
                    ligne.append(None if taille < 0 else corps[place:place + taille].decode("utf-8", "replace"))
                    place += max(taille, 0)
                lignes.append(tuple(ligne))
            elif genre == b"G":  # « COPY … FROM stdin » : les données ne suivent pas
                prise.sendall(b"f" + struct.pack("!I", 5) + b"\0")
            elif genre == b"Z":
                if envoyee:
                    if erreur:
                        raise ErreurJuice(erreur)
                    return lignes
                texte = sql.encode() + b"\0"
                prise.sendall(b"Q" + struct.pack("!I", len(texte) + 4) + texte)
                envoyee = True


def _nom(texte: str) -> str:
    return '"' + texte.replace('"', '""').replace("\0", "") + '"'


class Base:
    """Les données d'une app, et le serveur qui les sert."""

    def __init__(self, dossier: Path):
        self.dossier, self.donnees, self.journal = dossier, dossier / "base", dossier / "base.log"
        self.port = self.utilisateurs = 0
        self.ajouts = 0  # rôles et bases créés parce que le projet les a réclamés
        self._lu = 0
        self.majeure = 18

    def _pg(self, programme: str, *arguments: str) -> tuple[int, str]:
        # Une sortie dans un fichier : par un tuyau, on attendrait la fin du serveur lui-même.
        sortie = self.dossier / "base-outil.log"
        env = outils.env_de_base()
        env["LC_MESSAGES"] = "C"
        racine = moteur(self.majeure)
        if not WINDOWS:
            env["LD_LIBRARY_PATH"] = str(racine / "lib")
        with open(sortie, "wb") as f:
            processus = outils.demarrer([str(racine / "bin" / f"{programme}{EXE}"), *arguments], cwd=self.dossier, env=env,
                                        stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
            try:
                code = processus.wait(timeout=180)
            except subprocess.TimeoutExpired:
                outils.tuer(processus)
                code = 1
        return code, lire_texte(sortie)

    def choisir_moteur(self, vecteurs: bool) -> None:
        existante = lire_texte(self.donnees / "PG_VERSION").strip()  # des données ne changent pas de version
        self.majeure = int(existante) if existante in ("16", "18") else 16 if vecteurs else 18
        moteur(self.majeure)

    def demarrer(self, port_voulu: int) -> None:
        """port_voulu : celui que le projet a écrit en dur, ou 0."""
        if self.port and outils.port_ouvert(self.port):
            return
        if not (self.donnees / "PG_VERSION").exists():
            outils.supprimer_dossier(self.donnees)
            code, sortie = self._pg("initdb", "-D", str(self.donnees), "-U", "postgres", "-A", "trust", "-E", "SQL_ASCII", "--locale=C",
                                    "--no-instructions")
            if code:
                outils.supprimer_dossier(self.donnees)
                raise ErreurJuice(f"La base de données n'a pas pu être créée. {_derniere(sortie)}")
            with open(self.donnees / "postgresql.conf", "a", encoding="utf-8") as f:
                f.write("\ninclude 'juice.conf'\n")
        else:
            self._pg("pg_ctl", "stop", "-D", str(self.donnees), "-m", "fast", "-w")  # resté ouvert après un arrêt brutal
        ancien = re.search(r"port = (\d+)", lire_texte(self.donnees / "juice.conf"))
        preferes = [p for p in (port_voulu, int(ancien[1]) if ancien else 0) if p and not outils.port_ouvert(p)]
        for port in [*preferes, outils.port_libre(), outils.port_libre()]:
            (self.donnees / "juice.conf").write_text(
                f"port = {port}\nlisten_addresses = '127.0.0.1,::1'\nunix_socket_directories = ''\nlc_messages = 'C'\n"
                "logging_collector = off\nlog_destination = 'stderr'\n", encoding="utf-8")
            self.journal.write_bytes(b"")
            self._lu = 0
            code, sortie = self._pg("pg_ctl", "start", "-D", str(self.donnees), "-l", str(self.journal), "-w", "-t", "120")
            if not code:
                self.port = port
                self._passer_en_utf8()
                return
        raise ErreurJuice(f"La base de données n'a pas pu démarrer. {_derniere(lire_texte(self.journal) or sortie)}")

    def _passer_en_utf8(self) -> None:
        """Créées directement en UTF-8, les bases échouent si le chemin contient un accent (C:\\Users\\Éloïse) :
        on part donc sans encodage, puis on refait les modèles dont toutes les autres sont copiées."""
        langue = "builtin BUILTIN_LOCALE 'C.UTF-8'" if self.majeure >= 17 else "icu ICU_LOCALE 'und'"
        for nom, depuis in (("template1", "postgres"), ("postgres", "template1")):
            if requete(self.port, f"SELECT 1 FROM pg_database WHERE datname = '{nom}' AND pg_encoding_to_char(encoding) = 'UTF8'", depuis):
                continue
            modele = "true" if nom == "template1" else "false"
            requete(self.port, f"UPDATE pg_database SET datistemplate = false WHERE datname = '{nom}'", depuis)
            requete(self.port, f"DROP DATABASE IF EXISTS {nom}", depuis)
            requete(self.port, f"CREATE DATABASE {nom} TEMPLATE template0 ENCODING 'UTF8' LOCALE_PROVIDER {langue} LOCALE 'C' IS_TEMPLATE {modele}", depuis)

    def arreter(self) -> None:
        if self.port:
            self.port = 0
            self._pg("pg_ctl", "stop", "-D", str(self.donnees), "-m", "fast", "-w", "-t", "30")

    def creer(self, role: str, base: str) -> bool:
        """Crée le rôle et la base s'ils manquent. Le mot de passe n'est jamais vérifié : seul ce PC peut entrer."""
        neuf = False
        if role and (role,) not in requete(self.port, "SELECT rolname FROM pg_roles"):
            requete(self.port, f"CREATE ROLE {_nom(role)} LOGIN SUPERUSER")
            neuf = True
        if base and (base,) not in requete(self.port, "SELECT datname FROM pg_database"):
            requete(self.port, f"CREATE DATABASE {_nom(base)}" + (f" OWNER {_nom(role)}" if role else ""))
            neuf = True
        return neuf

    def surveiller(self) -> None:
        """Le projet réclame un nom que son code ne laissait pas deviner ? On le crée aussitôt."""
        while self.port:
            self.completer()
            time.sleep(1)

    def completer(self) -> None:
        with _verrou:
            try:
                with open(self.journal, "rb") as f:
                    f.seek(self._lu)
                    nouveau = f.read()
            except OSError:
                return
            nouveau = nouveau[:nouveau.rfind(b"\n") + 1]
            self._lu += len(nouveau)
            for genre, nom in set(re.findall(r'FATAL: +(role|database) "([^"\n]{1,63})" does not exist', nouveau.decode("utf-8", "replace"))):
                try:
                    self.ajouts += self.creer(nom, "") if genre == "role" else self.creer("", nom)
                except (OSError, ErreurJuice):
                    pass


def _derniere(texte: str) -> str:
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    return next((l for l in reversed(lignes) if re.search(r"error|fatal|could not", l, re.I)), lignes[-1] if lignes else "")[:300]


def prendre(app) -> Base | None:
    """Démarre la base de l'app si le projet en veut une. À rendre avec rendre()."""
    besoin = app.infos.get("base")
    if not besoin:
        return None
    base = _ouvertes.setdefault(app.dossier, Base(app.dossier))
    if not base.port:
        base.choisir_moteur(besoin["vecteurs"])  # hors du verrou : le téléchargement ne doit bloquer personne d'autre
    with _verrou:
        _ouvertes[app.dossier] = base
        base.demarrer(besoin["port"])
        for role, nom in besoin["bases"]:
            base.creer(role, nom)
        base.utilisateurs += 1
        if base.utilisateurs == 1:
            threading.Thread(target=base.surveiller, daemon=True).start()
        return base


def rendre(base: Base | None) -> None:
    if base:
        with _verrou:
            base.utilisateurs -= 1
            if base.utilisateurs <= 0:
                base.utilisateurs = 0
                base.arreter()


def fermer(dossier: Path | None = None) -> None:
    """Arrête la base d'une app, ou toutes."""
    with _verrou:
        for cle in [c for c in _ouvertes if dossier in (None, c)]:
            _ouvertes.pop(cle).arreter()


def accorder_env(app) -> None:
    """Écrit les mêmes réglages dans le fichier .env du projet : certains le préfèrent à ce qu'on leur donne."""
    if not app.infos.get("env_modele"):
        return
    chemin, donnees = (app.projet / app.infos["env_modele"]).with_name(".env"), variables(app)
    if chemin.exists() and donnees:
        avant = lire_texte(chemin)
        apres = re.sub(r"(?m)^(\s*(?:export\s+)?(\w+)\s*=).*$", lambda m: m[1] + donnees[m[2]] if m[2] in donnees else m[0], avant)
        if apres != avant:
            chemin.write_text(apres, encoding="utf-8")


def variables(app) -> dict[str, str]:
    """Ce qu'il faut dire au projet pour qu'il trouve sa base."""
    base = _ouvertes.get(app.dossier)
    if not base or not base.port:
        return {}
    return {cle: valeur.replace("{port}", str(base.port)) for cle, valeur in app.infos["base"]["variables"].items()}


# --------------------------------------------------------------------------- ce que veut le projet

PILOTE = re.compile(r"psycopg|asyncpg|pg8000|aiopg|\"(?:pg|postgres|pg-promise)\"\s*:")
AUTRES = re.compile(r"REDIS|MONGO|MYSQL|MARIA|MILVUS|CHROMA|QDRANT|NEO4J|CLICKHOUSE|ELASTIC|TEST|SQLITE|MSSQL|ORACLE")
PIECE = re.compile(r"(?:\w+_)?(?:POSTGRES|POSTGRESQL|PG|DB|DATABASE|PSQL|SQL)_{0,2}"
                   r"(HOST|HOSTNAME|SERVER|PORT|USER|USERNAME|PASSWORD|PASS|PWD|DB|NAME|DATABASE|DBNAME)")
ADRESSE = re.compile(r"(?:\w+_)?(?:DATABASE|POSTGRES|POSTGRESQL|PG|DB|SQLALCHEMY|DIRECT)\w*?_?(?:URL|URI|DSN|CONNECTION_STRING|NON_POOLING)")
URL = re.compile(r"\b(postgres(?:ql)?(?:\+\w+)?)://(?:([^\s:@/\"'`]*)(?::([^\s@\"'`]*))?@)?([^\s/\"'`:?@]*)(?::([^\s/\"'`?]+))?(?:/([^\s\"'`?#]*))?(\?[^\s\"'`#]*)?")
SIMPLE = re.compile(r"[A-Za-z_][\w-]{0,62}")
IGNORES = {"node_modules", ".git", "tests", "test", "__tests__", "docs", "examples", "dist", "build", ".github", "e2e"}


def _developper(texte: str, connus: dict[str, str]) -> str:
    """Remplace ${NOM}, ${NOM:-défaut} et $NOM."""
    def valeur(m):
        return connus.get(m[1] or m[4]) or (m[3] if m[2] and "-" in m[2] else "") or ""
    for _ in range(3):
        texte = re.sub(r"\$\{(\w+)(?:(:?[-?+=])([^{}]*))?\}|\$(\w+)", valeur, texte)
    return re.sub(r"\$\{\w+\}|\$\w+", "", texte)  # une valeur qui se cite elle-même


def _affectations(texte: str) -> dict[str, str]:
    """Les lignes « NOM=valeur » d'un .env, ou « NOM: valeur » d'un fichier Docker."""
    trouvees = {}
    for m in re.finditer(r"(?m)^[ \t]*(?:-[ \t]+)?[\"']?(?:export[ \t]+)?([A-Za-z_]\w*)[\"']?[ \t]*(?:=|:[ \t])[ \t]*(.*?)[ \t]*$", texte):
        trouvees.setdefault(m[1], re.sub(r"\s+#.*$", "", m[2]).strip().strip("\"'"))
    return trouvees


def besoin(projet: Path) -> dict | None:
    """La base PostgreSQL attendue : port, rôles et bases à créer, réglages à fournir. None si le projet s'en passe."""
    fichiers = [f for f in sorted(projet.rglob("*"), key=lambda f: (len(f.parts), str(f))) if f.is_file()
                and not IGNORES & {p.lower() for p in f.relative_to(projet).parts[:-1]}]
    paquets = "\n".join(lire_texte(f, 300_000) for f in fichiers if re.fullmatch(r"requirements.*\.txt|pyproject\.toml|package\.json|Pipfile|setup\.py", f.name))
    paquets = re.sub(r"(?m)^\s*#.*$", "", paquets)
    prisma = [f for f in fichiers if f.suffix == ".prisma" and re.search(r"provider\s*=\s*\"postgres(?:ql)?\"", lire_texte(f))]
    if not (PILOTE.search(paquets) or prisma):
        return None
    docker = "\n".join(lire_texte(f) for f in fichiers if re.fullmatch(r"(docker-)?compose.*\.ya?ml", f.name))
    modeles = [f for f in fichiers if f.name.startswith((".env", "env.")) or re.fullmatch(r"\w*\.env(\.\w+)?", f.name)]
    modele = _affectations("\n".join(re.sub(r"(?m)^\s*#.*$", "", lire_texte(f)) for f in modeles))
    connus = {**_affectations(docker), **{k: v for k, v in modele.items() if v}}
    connus = {k: _developper(v, connus) for k, v in connus.items()}
    sources = {f: lire_texte(f, 200_000) for f in [f for f in fichiers if f.suffix in (".py", ".js", ".ts", ".mjs", ".cjs", ".tsx", ".toml", ".ini", ".json", ".prisma",
                                                                                      ".yaml", ".yml", ".cfg") and "lock" not in f.name][:1500]}
    code = "\n".join(t for f, t in sources.items() if "compose" not in f.name)
    code = re.sub(r"(?m)^\s*(?:#|//).*$", "", code)

    dans_modele = [v for k, v in modele.items() if ADRESSE.fullmatch(k.upper()) and not AUTRES.search(k.upper())]
    if any(re.match(r"file:|sqlite", v) for v in dans_modele):
        return None
    clair = any(v.startswith("postgres") for v in dans_modele) or bool(prisma)
    if not clair:
        if re.search(r"(?<![.\w])\w*sqlite", "\n".join([code, *modele, *modele.values()]), re.I):  # il sait aussi se débrouiller sans serveur
            return None
        attendu = re.search(r"\b(?:connect|create_pool|create_engine|create_async_engine|ConnectionPool|Pool|Client|ENGINE)\b", code) and PILOTE.search(paquets) or re.search(r"(?m)^\s*image:\s*[\"']?\S*(?:postgres|pgvector)", docker) or URL.search(code) or any(
            (PIECE.fullmatch(k.upper()) or ADRESSE.fullmatch(k.upper())) and not AUTRES.search(k.upper()) for k in [*modele, *re.findall(r"\b[A-Z][A-Z0-9_]{3,}\b", code)])
        if not attendu:
            return None

    # Les noms : ceux de Docker d'abord, sinon ceux des adresses écrites dans le projet.
    propre = lambda texte, sinon: texte if texte and SIMPLE.fullmatch(texte) else sinon
    adresses = [m for texte in (*[_developper(v, connus) for v in connus.values()], code) for m in URL.finditer(texte)]
    exemples = [(propre(unquote(m[2] or ""), ""), propre(m[6], "")) for m in adresses]
    def piece(genre, sinon):
        return next((v for k, v in connus.items() if (p := PIECE.fullmatch(k.upper())) and p[1] in genre and not AUTRES.search(k.upper()) and SIMPLE.fullmatch(v)), sinon)
    role = propre(connus.get("POSTGRES_USER"), "") or piece(("USER", "USERNAME"), "") or next((r for r, _ in exemples if r), "postgres")
    nom = propre(connus.get("POSTGRES_DB"), "") or piece(("DB", "NAME", "DATABASE", "DBNAME"), "") or next((b for _, b in exemples if b), "app")
    passe = connus.get("POSTGRES_PASSWORD") or piece(("PASSWORD", "PASS", "PWD"), "postgres")
    if not re.fullmatch(r"[\w.-]+", passe):
        passe = "postgres"
    bases = [(role, nom)]
    for m in adresses:
        if re.fullmatch(r"localhost|127\.0\.0\.1|\[::1\]|", m[4] or ""):  # écrite en dur, elle doit marcher telle quelle
            bases.append((propre(unquote(m[2] or ""), role), propre(m[6], nom)))
    for appel in re.findall(r"(?:connect|create_pool|Pool|Client|DATABASES)\b[^;]{0,40}?[({=]([^;]{0,600})", code):
        champ = lambda noms: (re.search(rf"[\"']?\b(?:{noms})[\"']?\s*[=:]\s*[\"']([\w-]+)[\"']", appel) or ["", ""])[1]
        if (d := champ("dbname|database|NAME")) or champ("user|USER"):
            bases.append((propre(champ("user|USER"), role), propre(d, nom)))

    schema = "postgresql"
    if re.search(r"sqlalchemy|sqlmodel", paquets, re.I) and not re.search(r"psycopg2", paquets):
        schema += "+psycopg" if re.search(r"psycopg\b", paquets) else "+asyncpg" if "asyncpg" in paquets else ""
    schema = next((m[1] for m in adresses), schema)

    reglages = dict(PGHOST="127.0.0.1", PGPORT="{port}", PGUSER=role, PGPASSWORD=passe, PGDATABASE=nom)
    cites = set(re.findall(r"\b[A-Z][A-Z0-9_]{3,}\b", code)) | set(connus) | {"DATABASE_URL"}
    cites |= {c.upper() for c in re.findall(r"(?m)^\s+([a-z]\w*)\s*:\s*(?:str|int|SecretStr|PostgresDsn|Optional)\b", code)}  # réglages Pydantic
    for cle in sorted(cites):
        haut, valeur = cle.upper(), _developper(connus.get(cle, ""), connus)
        if AUTRES.search(haut):
            continue
        if p := PIECE.fullmatch(haut):
            genre = p[1]
            if genre in ("HOST", "HOSTNAME", "SERVER"):
                reglages[cle] = "127.0.0.1"
            elif genre == "PORT":
                reglages[cle] = "{port}"
            elif genre in ("USER", "USERNAME"):
                reglages[cle] = propre(valeur, role)
            elif genre in ("PASSWORD", "PASS", "PWD"):
                reglages[cle] = valeur or passe
            else:
                reglages[cle] = propre(valeur, nom)
                bases.append((role, reglages[cle]))
        elif ADRESSE.fullmatch(haut) and (cle in connus or not re.search(r"REPLICA|READ", haut)):
            m = URL.match(valeur)
            if valeur and not m:
                continue  # autre chose : l'adresse d'un site…
            qui, ou = (propre(unquote(m[2] or ""), role), propre(m[6], nom)) if m else (role, nom)
            if "SHADOW" in haut:
                ou += "_shadow"
            mot = m[3] if m and m[3] and re.fullmatch(r"[\w.%-]+", m[3]) else passe
            options = "&".join(o for o in (m[7] or "").lstrip("?").split("&") if o and not re.match(r"(sslmode|ssl|channel_binding|host)=", o)) if m else ""
            reglages[cle] = f"{m[1] if m else schema}://{qui}:{mot}@127.0.0.1:{{port}}/{ou}" + (f"?{options}" if options else "")
            bases.append((qui, ou))
    # Un port écrit en dur doit être respecté. Sinon on en prend un autre, pour laisser celui-là à qui en a besoin.
    en_dur = [int(m[5]) for m in URL.finditer(code) if (m[5] or "").isdigit() and re.fullmatch(r"localhost|127\.0\.0\.1", m[4] or "")]
    en_dur += [5432] if re.search(r"\b5432\b", code) else []
    sql = "\n".join(lire_texte(f, 100_000) for f in [f for f in fichiers if f.suffix == ".sql"][:200])
    return dict(port=next((p for p in en_dur if 1024 < p < 65536), 0), bases=[list(b) for b in dict.fromkeys(bases)][:20], variables=reglages,
                vecteurs=bool(re.search(r"pgvector|EXTENSION[^;\n]*\bvector\b|\"vector\"", code + docker + paquets + sql)))


# --------------------------------------------------------------------------- remplir la base


def scripts_sql(projet: Path) -> list[Path]:
    """Les fichiers SQL qui créent les tables : ceux que Docker aurait exécutés, sinon schema.sql ou init.sql."""
    trouves = []
    for docker in [*projet.glob("*compose*.y*ml"), *projet.glob("*/*compose*.y*ml")]:
        for source in re.findall(r"(?m)^\s*-\s*[\"']?(\.{1,2}/[^:\s]+):/docker-entrypoint-initdb\.d", lire_texte(docker)):
            chemin = (docker.parent / source).resolve()
            if chemin.is_relative_to(projet.resolve()):
                trouves += sorted(chemin.glob("*.sql")) if chemin.is_dir() else [chemin] if chemin.suffix == ".sql" and chemin.is_file() else []
    if not trouves:
        for motif in ("*.sql", "*/*.sql", "*/*/*.sql"):
            for f in sorted(projet.glob(motif)):
                texte = lire_texte(f, 2_000_000)
                if (re.fullmatch(r"(?:\d+[_-])?(schema|init|setup|create[_-]?tables?|database|tables|init[_-]?db)\.sql", f.name, re.I) and "node_modules" not in f.parts
                        and re.search(r"CREATE TABLE", texte, re.I) and not re.search(r"AUTO_?INCREMENT|ENGINE\s*=|`", texte, re.I)):
                    trouves.append(f)
            if trouves:
                return trouves[:1]
    return trouves


def executer_sql(app, base: Base, noter) -> None:
    """Une seule fois par base : la deuxième, les tables existent déjà."""
    temoin = base.donnees / "juice-sql"
    if temoin.exists():
        return
    role, nom = app.infos["base"]["bases"][0]
    reussi = True
    for fichier in scripts_sql(app.projet):
        texte = lire_texte(fichier, 20_000_000)
        cree = re.search(r"(?im)^\s*CREATE DATABASE\s+\"?([\w-]+)", texte)
        ou = cree[1] if cree and re.search(r"(?m)^\s*\\c(?:onnect)?\s", texte) else nom
        texte = re.sub(r"(?im)^\s*(?:CREATE|DROP) DATABASE[^;]*;|^\s*\\.*$", "", texte)
        try:
            base.creer(role, ou)
            requete(base.port, texte, ou, role)
            noter(f"Tables créées avec {fichier.name}")
        except (OSError, ErreurJuice) as erreur:
            noter(f"{fichier.name} : {erreur}")
            reussi = False
    if reussi:
        temoin.write_text("", encoding="utf-8")


def migrations(app, composant: dict) -> list[tuple[Path, list[str]]]:
    """Les commandes du projet qui créent ses tables : (dossier, commande)."""
    commandes = []
    dossier = app.projet / composant["dossier"]
    if composant["type"] == "python":
        python = str(app.python)
        alembic = next((f.parent for m in ("alembic.ini", "*/alembic.ini", "*/*/alembic.ini") for f in sorted(dossier.glob(m)) if f.parent.name != "migrations"), None)
        if alembic:
            commandes.append((alembic, [python, "-m", "alembic", "upgrade", "head"]))
        elif (dossier / "migrations/alembic.ini").exists():
            commandes.append((dossier, [python, "-m", "flask", "db", "upgrade"]))
    elif composant["type"] == "node":
        npm = [str(c) for c in outils.node()]
        try:
            paquet = json.loads(lire_texte(dossier / "package.json"))
        except ValueError:
            return commandes
        scripts = paquet.get("scripts") or {}
        schema = next((f for m in ("prisma/schema.prisma", "prisma/schema/*.prisma", "schema.prisma", "prisma/*.prisma") for f in sorted(dossier.glob(m))), None)
        if schema:
            prisma = [*npm, "exec", "--no", "--", "prisma"]
            commandes.append((dossier, [*prisma, "generate"]))
            pretes = any((d / "migrations").is_dir() for d in (schema.parent, schema.parent.parent))
            commandes.append((dossier, [*prisma, *(("migrate", "deploy") if pretes else ("db", "push"))]))
            return commandes
        script = next((s for s in ("db:migrate", "db:deploy", "migrate:deploy", "db:push", "migrate", "migration:run", "db:setup", "db:init")
                       if s in scripts and not re.search(r"docker|migrate dev", scripts[s])), "")
        if script:
            commandes.append((dossier, [*npm, "run", script]))
        elif any(dossier.glob("drizzle.config.*")):
            commandes.append((dossier, [*npm, "exec", "--no", "--", "drizzle-kit", "push"]))
    return commandes
