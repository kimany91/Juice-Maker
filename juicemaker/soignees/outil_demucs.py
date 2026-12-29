"""Demucs : sépare la voix et les instruments d'une chanson."""

import subprocess
import threading

from atelier import FICHES, SANS_CONSOLE, Erreur, Tache, dossier_voulu, en_taches, libre, nom_propre, relatif
import shutil

NOMS = {"vocals": "Voix", "drums": "Batterie", "bass": "Basse", "other": "Autres instruments", "guitar": "Guitare", "piano": "Piano"}
FICHE = dict(
    jus=0, nom="Demucs", entree="fichiers", accepte="audio/*,video/*", verbe="Séparer", parallele=1, contenu="morceaux",
    invite="Dépose une chanson", accroche="La voix d'un côté, la musique de l'autre. Rien ne sort de ton PC.",
    vide="Chaque chanson aura son dossier ici, avec une table de mixage pour régler ses pistes.",
    options=[
        dict(cle="pistes", libelle="Séparer en", genre="segments", defaut="2", choix=[["2", "Voix et musique"], ["4", "4 pistes"], ["6", "6 pistes"]],
             aide="4 pistes : voix, batterie, basse, le reste. 6 pistes ajoute la guitare et le piano, avec un peu moins de précision."),
        dict(cle="soin", libelle="Prendre son temps", genre="interrupteur", defaut=False, plus=True, aide="Un résultat un peu plus propre, deux fois plus long."),
    ],
)
_verrou, _separateur, _nom = threading.Lock(), None, ""


def preparer(source, options, dossier, vu) -> list[Tache]:
    return en_taches(source, options, dossier)


def faire(tache: Tache) -> None:
    global _separateur, _nom
    import numpy
    import torch
    from demucs.api import Separator

    pistes = str(tache.options.get("pistes"))
    nom = "htdemucs_6s" if pistes == "6" else "htdemucs"
    tache.dire("Préparation du modèle", details="téléchargé une seule fois")
    with _verrou:
        if _nom != nom:
            _separateur = None
            _separateur, _nom = Separator(nom, device="cuda" if torch.cuda.is_available() else "cpu"), nom
        s = _separateur
    lu = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-i", str(tache.source), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(s.samplerate), "-"],
                        capture_output=True, stdin=subprocess.DEVNULL, creationflags=SANS_CONSOLE)
    son = torch.from_numpy(numpy.frombuffer(lu.stdout, dtype="float32").copy().reshape(-1, 2).T)
    if son.shape[1] < s.samplerate // 2:
        raise Erreur("Je n'arrive pas à lire ce morceau.")
    tours = 2 if tache.options.get("soin") else 1

    def avancer(d):
        # « shift_idx » compte les passages, « segment_offset » l'avancée dans la chanson.
        part = (d.get("shift_idx", 0) + d.get("segment_offset", 0) / max(d.get("audio_length", 1), 1)) / tours
        modele = (d.get("model_idx_in_bag", 0) + min(part, 1)) / max(d.get("models", 1), 1)
        tache.dire("Séparation", min(100 * modele, 99))
    s.update_parameter(callback=avancer, shifts=tours)
    tache.dire("Séparation", 0)
    _, morceaux = s.separate_tensor(son, s.samplerate)
    if pistes == "2":
        morceaux = {"Voix": morceaux["vocals"], "Musique": sum(v for k, v in morceaux.items() if k != "vocals")}
    dossier = libre(dossier_voulu(tache.dossier) / nom_propre(tache.source.stem, "Chanson"))
    travail, noms = tache.temporaire / "pistes", []
    travail.mkdir()
    for cle, piste in morceaux.items():
        fichier = travail / f"{NOMS.get(cle, cle)}.mp3"
        tache.dire("Enregistrement", details=fichier.stem)
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-y", "-f", "f32le", "-ac", "2", "-ar", str(s.samplerate), "-i", "-", "-b:a", "256k", str(fichier)],
                       input=piste.clamp(-1, 1).cpu().numpy().T.astype("float32").tobytes(), capture_output=True, creationflags=SANS_CONSOLE)
        noms.append(fichier.name)
    shutil.move(travail, dossier)
    FICHES.ecrire(dossier, pistes=noms)
    tache.resultats.append(relatif(dossier))
