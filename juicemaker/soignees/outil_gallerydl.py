"""gallery-dl : les images d'une page, d'un profil ou d'un album."""

import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from atelier import Erreur, Tache, dossier_voulu, nom_propre, sous_processus

A_JOUR = ["gallery-dl"]
FICHE = dict(
    jus=6, nom="gallery-dl", entree="adresse", verbe="Récupérer les images", parallele=2, contenu="images",
    invite="Colle le lien d'un album, d'un profil ou d'une page d'images",
    accroche="Pinterest, Reddit, Tumblr, DeviantArt, Flickr, Imgur, Wallhaven et plus de deux cents autres sites.",
    vide="Chaque album aura son dossier ici, avec toutes ses images.",
    options=[
        dict(cle="nombre", libelle="Combien", genre="choix", defaut="100", choix=[["20", "Les 20 premières"], ["100", "Les 100 premières"], ["500", "Les 500 premières"], ["", "Tout"]]),
        dict(cle="videos", libelle="Garder aussi les vidéos", genre="interrupteur", defaut=True),
        dict(cle="compte", libelle="Pages réservées", genre="choix", defaut="", plus=True, choix=[["", "Sans compte"], ["firefox", "Avec mon compte ouvert dans Firefox"]],
             aide="Pour ce que tu ne peux voir qu'en étant connecté."),
    ],
)
SANS_ACCES = "Ce site montre ses images seulement aux gens connectés. Essaie « Avec mon compte ouvert dans Firefox » dans Plus d'options."


def preparer(source, options, dossier, vu) -> list[Tache]:
    trouve = re.search(r"https?://\S+", str(source))
    if not trouve:
        raise Erreur("Colle un lien qui commence par https://")
    morceaux = [m for m in urlsplit(trouve[0]).path.split("/") if m]
    return [Tache(" ".join([urlsplit(trouve[0]).hostname.removeprefix("www."), *morceaux[-1:]]), dossier, options, trouve[0])]


def faire(tache: Tache) -> None:
    travail, options, nombre, erreurs = tache.temporaire / "images", tache.options, 0, []
    commande = [sys.executable, "-m", "gallery_dl", "--config-ignore", "--no-mtime", "-d", travail]
    if str(options.get("nombre", "")).isdigit():
        commande += ["--range", f"1-{options['nombre']}"]
    if not options.get("videos", True):
        commande += ["--filter", "extension not in ('mp4', 'webm', 'mov', 'm4v', 'mkv')"]
    if options.get("compte") == "firefox":
        commande += ["--cookies-from-browser", "firefox"]

    def lire(ligne):
        nonlocal nombre
        if "][error]" in ligne:
            erreurs.append(ligne.partition("][error]")[2].strip())
        elif ligne.startswith((str(travail), "# ")) or "images" in ligne:
            nombre += 1
            maximum = int(options["nombre"]) if str(options.get("nombre", "")).isdigit() else 0
            tache.etape, tache.details = f"{nombre} image{'s' if nombre > 1 else ''}", ""
            tache.progression = 100 * nombre / maximum if maximum else None
    tache.dire("Je lis la page…")
    sous_processus(tache, [*commande, "--", tache.source], lire)
    albums = sorted({f.parent for f in travail.rglob("*") if f.is_file()}) if travail.exists() else []
    if not albums:
        texte = " ".join(erreurs)
        if re.search(r"(?i)unsupported url", texte):
            raise Erreur("gallery-dl ne connaît pas ce site, ou cette page n'a pas d'images.")
        if re.search(r"(?i)login|cookies|auth|40[13]|private", texte):
            raise Erreur(SANS_ACCES)
        raise Erreur(f"Aucune image récupérée. {texte[:200]}".strip())
    for album in albums:
        nom = nom_propre(" ".join(album.relative_to(travail).parts[1:]) or album.name, "Images")
        fichiers = [f for f in album.iterdir() if f.is_file()]
        if len(fichiers) == 1:
            tache.ranger(fichiers[0], source=tache.source)
            continue
        cible = dossier_voulu(f"{tache.dossier}/{nom}")  # le même album deux fois : on complète le dossier
        for f in fichiers:
            if not (cible / f.name).exists():
                shutil.move(f, cible / f.name)
        tache.resultats.append((Path(tache.dossier) / nom).as_posix().strip("/"))
