"""Whisper (faster-whisper) : ce qui est dit dans une vidéo ou un son, en texte et en sous-titres."""

import shutil
import threading

from atelier import DONNEES, Erreur, Tache, dossier_voulu, en_srt, en_taches, ffmpeg, libre, nom_propre, relatif

LISIBLES = {".mp4", ".webm", ".m4v", ".mp3", ".m4a", ".ogg", ".opus", ".wav", ".flac", ".aac"}
FICHE = dict(
    jus=3, nom="Whisper", entree="fichiers", accepte="video/*,audio/*,.mkv", verbe="Transcrire", parallele=1, contenu="fichiers",
    invite="Dépose une vidéo ou un enregistrement", accroche="Tout ce qui est dit, écrit et sous-titré. Rien ne sort de ton PC.",
    vide="Tes vidéos transcrites arriveront ici. Ouvre-les pour lire le texte, phrase par phrase.",
    options=[
        dict(cle="modele", libelle="Précision", genre="segments", defaut="small", choix=[["base", "Rapide"], ["small", "Équilibrée"], ["large-v3-turbo", "La meilleure"]],
             aide="Le modèle se télécharge la première fois : 150 Mo, 500 Mo ou 1,6 Go. « La meilleure » est lente sur un petit PC."),
        dict(cle="langue", libelle="Langue parlée", genre="choix", defaut="", choix=[["", "Je ne sais pas, devine"], ["fr", "Français"], ["en", "Anglais"], ["es", "Espagnol"], ["de", "Allemand"],
             ["it", "Italien"], ["pt", "Portugais"], ["ar", "Arabe"], ["ja", "Japonais"], ["zh", "Chinois"], ["ru", "Russe"], ["tr", "Turc"]]),
    ],
)
_modele, _nom, _verrou = None, "", threading.Lock()


def preparer(source, options, dossier, vu) -> list[Tache]:
    return en_taches(source, options, dossier)


def modele(nom: str):
    global _modele, _nom
    from faster_whisper import WhisperModel

    with _verrou:
        if _nom != nom:
            _modele = None  # libère la mémoire avant de charger l'autre
            _modele, _nom = WhisperModel(nom, device="cpu", compute_type="int8", download_root=str(DONNEES / "modeles")), nom
        return _modele


def ecouter(source):
    """Le son en 16 kHz, lu par notre ffmpeg : celui de faster-whisper casse à chaque nouvelle version de PyAV."""
    import numpy

    son = numpy.frombuffer(ffmpeg("-i", source, "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-", delai=3600).stdout, dtype="int16")
    if len(son) < 1600:
        raise Erreur("Je n'entends aucun son dans ce fichier.")
    return son.astype("float32") / 32768


def faire(tache: Tache) -> None:
    source, options = tache.source, tache.options
    nom = options.get("modele") if options.get("modele") in ("base", "small", "large-v3-turbo") else "small"
    tache.dire("Préparation du modèle", details="téléchargé une seule fois")
    m = modele(nom)
    son = ecouter(source)
    duree = len(son) / 16000
    tache.dire("Écoute", 0)
    morceaux, infos = m.transcribe(son, language=options.get("langue") or None, vad_filter=True, beam_size=5 if nom != "base" else 1)
    phrases = []
    for s in morceaux:
        if s.text.strip():
            phrases.append((s.start, s.end, s.text))
        tache.dire("Écoute", min(100 * s.end / duree, 99) if duree else None, f"{len(phrases)} phrases")
    if not phrases:
        raise Erreur("Je n'entends personne parler dans ce fichier.")
    dossier = dossier_voulu(tache.dossier)
    if source.suffix.lower() in LISIBLES:
        cible = libre(dossier / (nom_propre(source.stem) + source.suffix.lower()))
        sortie = source
    else:  # un format que la page ne sait pas lire
        tache.dire("Conversion")
        sortie = tache.temporaire / "media.mp4"
        ffmpeg("-y", "-i", source, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "aac", sortie, delai=7200)
        if not sortie.exists() or not sortie.stat().st_size:
            raise Erreur("Je n'arrive pas à lire ce fichier.")
        cible = libre(dossier / (nom_propre(source.stem) + ".mp4"))
    cible.with_suffix(".srt").write_text(en_srt(phrases), encoding="utf-8")
    shutil.move(sortie, cible)
    tache.resultats.append(relatif(cible))
