"""rembg : enlève le fond d'une photo."""

import os
import shutil
import threading
import uuid

from atelier import DONNEES, FICHES, Erreur, Tache, en_taches, libre

os.environ.setdefault("U2NET_HOME", str(DONNEES / "modeles"))
FICHE = dict(
    jus=5, nom="rembg", entree="fichiers", accepte="image/*", verbe="Enlever le fond", parallele=1, contenu="photos",
    invite="Dépose une ou plusieurs photos", accroche="La personne ou l'objet reste, le fond disparaît. Rien ne sort de ton PC.",
    vide="Tes photos détourées arriveront ici. Ouvre-en une pour comparer et choisir un nouveau fond.",
    options=[
        dict(cle="modele", libelle="Ce que c'est", genre="segments", defaut="isnet-general-use",
             choix=[["isnet-general-use", "Une photo"], ["birefnet-portrait", "Un portrait"], ["isnet-anime", "Un dessin"]],
             aide="« Un portrait » soigne les cheveux, mais télécharge près de 1 Go la première fois et prend plus de temps."),
        dict(cle="doux", libelle="Contours plus fins", genre="interrupteur", defaut=False, plus=True, aide="Utile pour les cheveux et la fourrure. Plus lent."),
    ],
)
_sessions, _verrou = {}, threading.Lock()


def preparer(source, options, dossier, vu) -> list[Tache]:
    return en_taches(source, options, dossier)


def faire(tache: Tache) -> None:
    from PIL import Image, ImageOps
    from rembg import new_session, remove

    nom = tache.options.get("modele")
    nom = nom if nom in ("isnet-general-use", "birefnet-portrait", "isnet-anime") else "isnet-general-use"
    tache.dire("Préparation du modèle", details="téléchargé une seule fois")
    with _verrou:
        if nom not in _sessions:
            _sessions.clear()
            _sessions[nom] = new_session(nom, providers=["CPUExecutionProvider"])
    try:
        photo = ImageOps.exif_transpose(Image.open(tache.source)).convert("RGB")
    except Exception as erreur:
        raise Erreur("Je n'arrive pas à lire cette photo. Essaie avec un JPG ou un PNG.") from erreur
    tache.dire("Détourage")
    resultat = remove(photo, session=_sessions[nom], alpha_matting=bool(tache.options.get("doux")), post_process_mask=True)
    sortie = tache.temporaire / f"{tache.source.stem}.png"
    resultat.save(sortie)
    originaux = DONNEES / "originaux"
    originaux.mkdir(exist_ok=True)
    avant = originaux / f"{uuid.uuid4().hex}.jpg"
    photo.save(avant, quality=88)
    tache.ranger(sortie, avant=avant.name)


def action(chemin, corps):
    """Enregistre une copie avec un fond uni, ou avec une autre photo derrière."""
    from PIL import Image, ImageColor, ImageOps

    devant = Image.open(chemin).convert("RGBA")
    if cle := corps.get("photo"):
        from atelier import depot

        fond = ImageOps.fit(ImageOps.exif_transpose(Image.open(depot([cle])[0])).convert("RGBA"), devant.size)
        shutil.rmtree(DONNEES / "deposes" / cle, ignore_errors=True)
        nom = "autre fond"
    else:
        try:
            fond = Image.new("RGBA", devant.size, ImageColor.getrgb(str(corps.get("couleur"))))
        except ValueError as erreur:
            raise Erreur("Choisis une couleur.") from erreur
        nom = "fond uni"
    cible = libre(chemin.with_name(f"{chemin.stem}, {nom}.jpg"))
    Image.alpha_composite(fond, devant).convert("RGB").save(cible, quality=93)
    if avant := FICHES.lire(chemin).get("avant"):
        FICHES.ecrire(cible, avant=avant)
    return cible
