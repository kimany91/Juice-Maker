"""yt-dlp : vidéos et musiques, depuis plus de mille sites."""

import os
import re
import shutil
from urllib.parse import urlsplit

from atelier import DONNEES, Annulee, Erreur, Tache, genre

A_JOUR = ["yt-dlp[default]"]
FICHE = dict(
    jus=1, apercu=True, nom="yt-dlp", entree="adresse", verbe="Télécharger", parallele=3, contenu="vidéos",
    invite="Colle le lien d'une vidéo, d'une playlist ou d'une chaîne",
    accroche="YouTube, TikTok, Instagram, X, Twitch, SoundCloud et plus de mille autres sites.",
    vide="Tes vidéos arriveront ici, rangées dans les dossiers que tu veux.",
    options=[
        dict(cle="format", libelle="Je veux", genre="segments", choix=[["video", "La vidéo"], ["musique", "Juste le son"]], defaut="video"),
        dict(cle="qualite", libelle="Qualité", genre="choix", si=dict(format="video"), defaut="1080",
             choix=[["max", "La meilleure"], ["1080", "1080p"], ["720", "720p"], ["480", "480p, léger"]]),
        dict(cle="son", libelle="Fichier", genre="choix", si=dict(format="musique"), defaut="mp3",
             choix=[["mp3", "MP3, lu partout"], ["m4a", "M4A, meilleur son"]]),
        dict(cle="sous_titres", libelle="Sous-titres", genre="choix", si=dict(format="video"), defaut="",
             choix=[["", "Sans"], ["fr", "Français"], ["en", "Anglais"]]),
        dict(cle="compte", libelle="Vidéos réservées", genre="choix", defaut="", plus=True,
             choix=[["", "Sans compte"], ["firefox", "Avec mon compte ouvert dans Firefox"]],
             aide="Pour ce que tu ne peux voir qu'en étant connecté."),
    ],
)
ERREURS = [
    (r"Sign in to confirm you.re not a bot|HTTP Error 429", "Le site te prend pour un robot. Attends un peu, ou choisis « Avec mon compte ouvert dans Firefox » dans Plus d'options."),
    (r"(?i)private|login required|\blog ?in\b|--cookies|members-only|confirm your age|age[- ]restricted", "Cette vidéo est réservée : il faut un compte. Essaie « Avec mon compte ouvert dans Firefox » dans Plus d'options."),
    (r"(?i)unsupported url|is not a valid url", "Je ne trouve pas de vidéo à cette adresse. Ouvre la vidéo elle-même et copie son lien."),
    (r"(?i)video unavailable|has been removed|not available|HTTP Error (?:404|410)", "Cette vidéo n'existe plus, ou n'est pas visible dans ton pays."),
    (r"(?i)DRM", "Cette vidéo est protégée contre la copie : yt-dlp ne la télécharge pas."),
    (r"HTTP Error 403|No video formats found", "Le site a refusé le téléchargement. Réessaie dans quelques minutes."),
    (r"(?i)live event will begin|premieres in", "Cette vidéo n'a pas encore commencé."),
]


def base(options=None) -> dict:
    reglages = dict(quiet=True, no_warnings=True, noprogress=True, color="never", socket_timeout=30, cachedir=str(DONNEES / "cache"))
    if node := (os.environ.get("JUICE_NODE") or shutil.which("node")):
        reglages["js_runtimes"] = {"node": {"path": node}}  # YouTube demande de résoudre un calcul en JavaScript
    if (options or {}).get("compte") == "firefox":
        reglages["cookiesfrombrowser"] = ("firefox",)
    return reglages


def adresse(source: str) -> str:
    trouve = re.search(r"(?:https?://|www\.)\S+", str(source))
    if not trouve:
        raise Erreur("Colle un lien qui commence par https://")
    return trouve[0] if trouve[0].startswith("http") else "https://" + trouve[0]


def image(infos: dict) -> str:
    toutes = [t["url"] for t in infos.get("thumbnails") or [] if t.get("url", "").startswith("https://")]
    choisie = infos.get("thumbnail") or (toutes[-1] if toutes else "")
    return choisie if str(choisie).startswith("https://") else ""


def apercu(source: str) -> dict:
    import yt_dlp

    lien = adresse(source)
    with yt_dlp.YoutubeDL(dict(base(), extract_flat="in_playlist", playlistend=500, skip_download=True)) as y:
        infos = y.extract_info(lien, download=False)
    if infos.get("_type") in ("playlist", "multi_video"):
        entrees = [e for e in infos.get("entries") or [] if e and e.get("url")]
        if not entrees:
            raise Erreur("Cette liste est vide, ou réservée.")
        return dict(titre=infos.get("title") or "Liste", auteur=infos.get("uploader") or infos.get("channel") or infos.get("extractor_key", ""), liste=len(entrees),
                    miniature=image(infos) or image(entrees[0]), dossier=infos.get("title") or "",
                    entrees=[dict(adresse=e["url"], titre=e.get("title") or f"Vidéo {n}", miniature=image(e)) for n, e in enumerate(entrees, 1)])
    return dict(titre=infos.get("title") or lien, auteur=infos.get("uploader") or infos.get("channel") or infos.get("extractor_key", ""),
                duree=infos.get("duration") or 0, miniature=image(infos), site=infos.get("extractor_key", ""), direct=bool(infos.get("is_live")))


def preparer(source, options, dossier, vu) -> list[Tache]:
    if vu.get("entrees"):
        return [Tache(str(e.get("titre")), dossier, options, adresse(e.get("adresse")), str(e.get("miniature") or "")) for e in vu["entrees"][:500]][::-1]
    lien = adresse(source)
    return [Tache(vu.get("titre") or urlsplit(lien).hostname, dossier, options, lien, vu.get("miniature") or "")]


def faire(tache: Tache) -> None:
    import yt_dlp

    options, musique = tache.options, tache.options.get("format") == "musique"
    travail = tache.temporaire
    morceaux = 0

    def avancer(d):
        nonlocal morceaux
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            fait = 100 * d.get("downloaded_bytes", 0) / total if total else None
            if d.get("fragment_count") and not total:
                fait = 100 * (d.get("fragment_index") or 0) / d["fragment_count"]
            vitesse, reste = d.get("speed") or 0, d.get("eta")
            details = [f"{vitesse / 1e6:.1f} Mo/s".replace(".", ",")] if vitesse else []
            details += [f"encore {reste // 60} min" if reste > 90 else f"encore {int(reste)} s"] if reste else []
            tache.dire("Le son" if morceaux and not musique else "Téléchargement", fait, ", ".join(details))
        elif d["status"] == "finished":
            morceaux += 1
            tache.dire("Assemblage")

    reglages = dict(base(options), outtmpl=str(travail / "media.%(ext)s"), noplaylist=True, progress_hooks=[avancer], postprocessor_hooks=[lambda d: tache.dire("Finitions")],
                    writethumbnail=True, updatetime=False, retries=5, fragment_retries=5, concurrent_fragment_downloads=4, overwrites=True)
    finitions = [dict(key="FFmpegThumbnailsConvertor", format="jpg", when="before_dl")]
    if musique:
        son = options.get("son") if options.get("son") in ("mp3", "m4a") else "mp3"
        reglages["format"] = "ba[ext=m4a]/ba/b" if son == "m4a" else "ba/b"
        finitions.append(dict(key="FFmpegExtractAudio", preferredcodec=son, preferredquality="0"))
    else:
        hauteur = options.get("qualite")
        reglages["format"] = "bv*+ba/b"
        # H.264 et AAC à qualité égale : lus par tous les lecteurs, télés et téléphones.
        reglages["format_sort"] = [f"res:{hauteur}" if str(hauteur).isdigit() else "res", "fps", "vcodec:h264", "acodec:aac"]
        reglages["merge_output_format"] = "mp4"
        finitions.append(dict(key="FFmpegVideoRemuxer", preferedformat="mov>mp4/flv>mp4/ts>mp4/m4v>mp4"))
        if langue := options.get("sous_titres"):
            reglages.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[langue, f"{langue}-orig", f"{langue}-.*"][:2], subtitlesformat="srt/vtt/best")
            finitions.append(dict(key="FFmpegSubtitlesConvertor", format="srt", when="before_dl"))
    finitions += [dict(key="FFmpegMetadata", add_metadata=True), dict(key="EmbedThumbnail", already_have_thumbnail=False)]
    reglages["postprocessors"] = finitions
    tache.dire("Je lis la page…")
    try:
        infos = telecharger(yt_dlp, reglages, tache.source)
    except yt_dlp.utils.DownloadError as erreur:
        if tache.annulee:
            raise Annulee from erreur
        if not reglages.get("writesubtitles") or "ubtitle" not in str(erreur):
            raise
        reglages.update(writesubtitles=False, writeautomaticsub=False)  # mieux vaut la vidéo sans sous-titres que rien
        infos = telecharger(yt_dlp, reglages, tache.source)
    fichier = next((f for f in sorted(travail.iterdir(), key=lambda f: -f.stat().st_size) if genre(f) in ("video", "audio")), None)
    if not fichier:
        raise Erreur("Le téléchargement s'est terminé sans fichier. Réessaie.")
    tache.titre = infos.get("title") or tache.titre
    tache.ranger(fichier, tache.titre, source=infos.get("webpage_url") or tache.source, auteur=infos.get("uploader") or infos.get("channel") or "")


def telecharger(yt_dlp, reglages, lien) -> dict:
    with yt_dlp.YoutubeDL(reglages) as y:
        infos = y.extract_info(lien, download=True)
    return infos["entries"][0] if infos.get("entries") else infos
