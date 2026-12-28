"""Démarre et arrête, avec chaque app, les serveurs de données dont son projet a besoin."""

from __future__ import annotations

import re
import threading
from pathlib import Path

from .analyse import lire_texte
from .bases import Base
from .milvus import Milvus

SERVICES = {"base": Base, "milvus": Milvus}  # clé dans juice.json -> le serveur
_verrou = threading.RLock()
_ouverts: dict[Path, "Lot"] = {}


class Lot:
    """Les serveurs d'une app. Plusieurs programmes de la même app peuvent s'en servir en même temps."""

    def __init__(self, dossier: Path, noms: list[str]):
        self.serveurs = {nom: SERVICES[nom](dossier) for nom in noms}
        self.utilisateurs = 0

    @property
    def postgres(self) -> Base | None:
        return self.serveurs.get("base")

    def arreter(self) -> None:
        for serveur in self.serveurs.values():
            serveur.arreter()


def voulus(infos: dict) -> list[str]:
    return [nom for nom in SERVICES if infos.get(nom)]


def prendre(app) -> Lot | None:
    """Démarre ce que le projet attend. À rendre avec rendre()."""
    noms = voulus(app.infos)
    if not noms:
        return None
    with _verrou:
        lot = _ouverts.get(app.dossier)
        if not lot or list(lot.serveurs) != noms:
            fermer(app.dossier)
            lot = _ouverts[app.dossier] = Lot(app.dossier, noms)
        lot.utilisateurs += 1
    try:
        for nom, serveur in lot.serveurs.items():
            if not serveur.port:
                serveur.preparer(app.infos[nom])  # hors du verrou : un téléchargement ne doit bloquer personne d'autre
        with _verrou:
            for nom, serveur in lot.serveurs.items():
                serveur.demarrer(app.infos[nom])
    except BaseException:
        rendre(lot)
        raise
    return lot


def rendre(lot: Lot | None) -> None:
    if lot:
        with _verrou:
            lot.utilisateurs = max(0, lot.utilisateurs - 1)
            if not lot.utilisateurs:
                lot.arreter()


def fermer(dossier: Path | None = None) -> None:
    """Arrête les serveurs d'une app, ou tous."""
    with _verrou:
        for cle in [c for c in _ouverts if dossier in (None, c)]:
            _ouverts.pop(cle).arreter()


def fournis(infos: dict) -> set[str]:
    """Les réglages dont Juice Maker s'occupe : inutile de les montrer."""
    return {cle for nom in voulus(infos) for cle in infos[nom]["variables"]}


def variables(app) -> dict[str, str]:
    """Ce qu'il faut dire au projet pour qu'il trouve ses serveurs."""
    lot = _ouverts.get(app.dossier)
    return {cle: valeur.replace("{port}", str(serveur.port)) for nom, serveur in (lot.serveurs.items() if lot else ()) if serveur.port
            for cle, valeur in app.infos[nom]["variables"].items()}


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
