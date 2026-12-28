"""Milvus fourni par Juice Maker, pour les projets d'IA qui y cherchent « ce qui ressemble à ».

C'est Milvus Lite, la version officielle qui tient dans Python : ni Docker, ni etcd, ni MinIO. Installée une
seule fois ; chaque app a ses propres données, dans apps/<id>/milvus.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path

from . import outils
from .analyse import lire_texte
from .bases import IGNORES, affectations, developper
from .outils import OUTILS, WINDOWS, ErreurJuice

VERSION, CLIENT, PYTHON = "3.2.2", "3.0.7", "3.12"
_verrou_moteur = threading.Lock()

# S'arrête proprement dès que son entrée se ferme : à notre demande, ou si Juice Maker disparaît.
SERVEUR = """
import sys
from milvus_lite.adapter.grpc.server import start_server_in_thread
from milvus_lite.adapter.grpc.servicer import MilvusServicer as M
from pymilvus.grpc_gen import common_pb2

# Les anciens projets laissent le serveur choisir l'index, et reconnaissent une collection absente à ces mots.
index, decrire = M.CreateIndex, M.DescribeCollection
def creer_index(self, demande, contexte):
    if not any(c.key == "index_type" and c.value for c in demande.extra_params):
        demande.extra_params.add(key="index_type", value="AUTOINDEX")
    return index(self, demande, contexte)
def decrire_collection(self, demande, contexte):
    reponse = decrire(self, demande, contexte)
    if reponse.status.error_code == common_pb2.CollectionNotExists:
        reponse.status.error_code = common_pb2.UnexpectedError
        reponse.status.reason = "can't find collection: " + reponse.status.reason
    return reponse
M.CreateIndex, M.DescribeCollection = creer_index, decrire_collection

# faiss ne sait pas ouvrir un fichier dont le chemin contient un accent sous Windows : on le fait pour lui.
import faiss, numpy
vers_faiss, de_faiss = faiss.write_index, faiss.read_index
def ecrire(objet, cible, *reste):
    if not isinstance(cible, str):
        return vers_faiss(objet, cible, *reste)
    with open(cible, "wb") as f:
        f.write(faiss.serialize_index(objet, *reste).tobytes())
def lire(source, *reste):
    if not isinstance(source, str):
        return de_faiss(source, *reste)
    with open(source, "rb") as f:
        return faiss.deserialize_index(numpy.frombuffer(f.read(), dtype="uint8"), *reste)
faiss.write_index, faiss.read_index = ecrire, lire

serveur, base, port = start_server_in_thread(sys.argv[1], "127.0.0.1", int(sys.argv[2]), 32)
print("PRET", port, flush=True)
sys.stdin.read()
serveur.stop(grace=2).wait()
base.close()
"""


def moteur() -> Path:
    """Le Python qui fait tourner Milvus, installé au premier besoin."""
    dossier = OUTILS / f"milvus-{VERSION}"
    python = dossier / ("Scripts/python.exe" if WINDOWS else "bin/python")
    with _verrou_moteur:
        if (dossier / "pret").exists():
            return python
        outils.supprimer_dossier(dossier)

        def executer(*commande, tolerer: bool = False) -> None:
            fini = subprocess.run([str(c) for c in commande], env=outils.env_de_base(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, creationflags=outils.SANS_CONSOLE)
            if fini.returncode and not tolerer:
                lignes = fini.stdout.decode("utf-8", "replace").strip().splitlines()
                raise ErreurJuice(f"Milvus n'a pas pu être installé. {lignes[-1] if lignes else ''}"[:300])
        outils.creer_env_python(dossier, PYTHON, executer)
        executer(outils.uv(), "pip", "install", "--no-config", "--python", python, f"milvus-lite=={VERSION}", f"pymilvus=={CLIENT}")
        outils.runtime_msvc(python)
        (dossier / "pret").write_text("", encoding="utf-8")
        return python


class Milvus:
    """Les données d'une app, et le serveur qui les sert."""

    def __init__(self, dossier: Path):
        self.dossier, self.donnees, self.journal = dossier, dossier / "milvus", dossier / "milvus.log"
        self.port = 0
        self.processus: subprocess.Popen | None = None

    def preparer(self, besoin: dict) -> None:
        moteur()

    def demarrer(self, besoin: dict) -> None:
        if self.processus and self.processus.poll() is None:
            return
        voulu = besoin["port"]
        for port in ([voulu] if voulu and not outils.port_ouvert(voulu) else []) + [outils.port_libre(), outils.port_libre()]:
            with open(self.journal, "wb") as f:
                self.processus = outils.demarrer([str(moteur()), "-c", SERVEUR, str(self.donnees), str(port)], cwd=self.dossier,
                                                 env=outils.env_de_base(), stdin=subprocess.PIPE, stdout=f, stderr=subprocess.STDOUT)
            limite = time.time() + 120
            while time.time() < limite and self.processus.poll() is None:
                if "PRET" in lire_texte(self.journal):
                    self.port = port
                    return
                time.sleep(0.1)
            outils.tuer(self.processus)
        lignes = lire_texte(self.journal).strip().splitlines()
        raise ErreurJuice(f"Milvus n'a pas pu démarrer. {lignes[-1] if lignes else ''}"[:300])

    def arreter(self) -> None:
        self.port = 0
        if self.processus:
            try:
                self.processus.stdin.close()
                self.processus.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass
            outils.tuer(self.processus)
            self.processus = None


# --------------------------------------------------------------------------- ce que veut le projet

PILOTE = re.compile(r"pymilvus|langchain[-_]milvus|vector-stores-milvus|\"@zilliz/milvus2-sdk-node\"\s*:")
CONCURRENTS = ("qdrant", "weaviate", "chroma", "pinecone", "elasticsearch", "opensearch", "pgvector", "faiss", "lancedb")
REGLAGE = re.compile(r"(?:\w+_)?MILVUS_{0,2}(?:\w+?_)??(HOST|HOSTNAME|SERVER|IP|PORT|URI|URL|ENDPOINT|ADDRESS|ADDR)")
FICHIER = re.compile(r"\.db$|^\.{0,2}/|^[A-Za-z]:")


def _lire(projet: Path) -> tuple[str, str, str, dict[str, str]]:
    """(dépendances, code, fichiers Docker, réglages d'exemple)"""
    fichiers = [f for f in sorted(projet.rglob("*"), key=lambda f: (len(f.parts), str(f))) if f.is_file()
                and not IGNORES & {p.lower() for p in f.relative_to(projet).parts[:-1]}]
    paquets = "\n".join(lire_texte(f, 300_000) for f in fichiers if re.fullmatch(r"requirements.*\.txt|pyproject\.toml|package\.json|Pipfile|setup\.py", f.name))
    docker = "\n".join(lire_texte(f) for f in fichiers if re.fullmatch(r"(docker-)?compose.*\.ya?ml", f.name))
    modeles = "\n".join(lire_texte(f) for f in fichiers if f.name.startswith((".env", "env.")) or re.fullmatch(r"\w*\.env(\.\w+)?", f.name))
    code = "\n".join(lire_texte(f, 200_000) for f in [f for f in fichiers if f.suffix in (".py", ".js", ".ts", ".mjs", ".cjs", ".tsx", ".toml", ".ini", ".json", ".yaml", ".yml", ".cfg")
                                                      and "compose" not in f.name and "lock" not in f.name and f.name not in ("package.json", "pyproject.toml")][:1500])
    sans_notes = lambda t: re.sub(r"(?m)^\s*(?:#|//).*$", "", t)
    connus = {**affectations(docker), **{k: v for k, v in affectations(sans_notes(modeles)).items() if v}}
    return sans_notes(paquets), sans_notes(code), docker, {k: developper(v, connus) for k, v in connus.items()}


def besoin(projet: Path) -> dict | None:
    """Le Milvus attendu : port, et réglages à fournir. None si le projet s'en passe."""
    paquets, code, docker, connus = _lire(projet)
    if not PILOTE.search(paquets):
        return None
    if sum(c in paquets.lower() for c in CONCURRENTS) >= 2 and not any(
            v.lower() in ("milvus", "milvusdb") for k, v in connus.items() if re.search(r"VECTOR|STORE|DB", k.upper())):
        return None  # un choix parmi d'autres, et ce n'est pas celui du projet
    en_dur = bool(re.search(r"\b19530\b", code))
    noms = {n for n in set(re.findall(r"\b[A-Z][A-Z0-9_]{4,}\b", code)) | set(connus) if REGLAGE.fullmatch(n.upper())}
    noms |= {n.upper() for n in re.findall(r"(?m)^\s+([a-z]\w*)\s*:\s*(?:str|int|Optional)\b", code) if REGLAGE.fullmatch(n.upper())}  # réglages Pydantic
    reglages = {}
    for nom in sorted(noms):
        genre, valeur = REGLAGE.fullmatch(nom.upper())[1], connus.get(nom, "")
        if re.search(r"METRIC|MINIO|ETCD|WEB|HEALTH|EMBED|MODEL", nom.upper()):
            continue
        if genre in ("HOST", "HOSTNAME", "SERVER", "IP"):
            reglages[nom] = "http://127.0.0.1" if valeur.startswith("http") else "127.0.0.1:{port}" if ":" in valeur else "127.0.0.1"
        elif genre == "PORT":
            reglages[nom] = "{port}"
        elif not (valeur and FICHIER.search(valeur)):  # un simple fichier : le projet s'en occupe
            reglages[nom] = "127.0.0.1:{port}" if genre.startswith("ADDR") or (valeur and "://" not in valeur) else "http://127.0.0.1:{port}"
    if not (en_dur or reglages or re.search(r"(?m)^\s*image:\s*[\"']?\S*milvusdb/", docker)):
        return None
    return dict(port=19530 if en_dur else 0, variables=reglages)


def fichier_local(projet: Path) -> bool:
    """Le projet range-t-il ses données Milvus dans un simple fichier, sans serveur ?"""
    paquets, code, _, connus = _lire(projet)
    if sum(c in paquets.lower() for c in CONCURRENTS) >= 2:
        return False
    return bool(PILOTE.search(paquets) and (re.search(r"milvus[-_]lite", paquets + code) or re.search(r"(?i)milvus[^\n]{0,80}[\"'][^\"'\n]*\.db[\"']", code)
                                            or any(v.endswith(".db") for k, v in connus.items() if "MILVUS" in k.upper())))
