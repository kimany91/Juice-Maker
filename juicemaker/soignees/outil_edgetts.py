"""edge-tts : lit un texte à voix haute, avec les voix de Microsoft Edge."""

import asyncio
import json
import re
import ssl
import sys
import time

from atelier import DONNEES, Erreur, Tache, en_srt

LANGUES = [["fr-FR", "Français"], ["fr-CA", "Français du Québec"], ["fr-BE", "Français de Belgique"], ["fr-CH", "Français de Suisse"], ["en-US", "Anglais américain"], ["en-GB", "Anglais britannique"],
           ["es-ES", "Espagnol"], ["de-DE", "Allemand"], ["it-IT", "Italien"], ["pt-PT", "Portugais"], ["pt-BR", "Portugais du Brésil"], ["ar-MA", "Arabe marocain"], ["ar-DZ", "Arabe algérien"],
           ["tr-TR", "Turc"], ["ja-JP", "Japonais"], ["ko-KR", "Coréen"], ["zh-CN", "Chinois"], ["ru-RU", "Russe"]]
FICHE = dict(
    jus=7, nom="Edge TTS", entree="texte", verbe="Créer la voix", parallele=2, contenu="voix", essai=True,
    invite="Écris ou colle ton texte ici", accroche="Des voix naturelles, gratuites. Le texte est envoyé à Microsoft, qui renvoie le son.",
    vide="Tes textes lus à voix haute arriveront ici.",
)


def _edge():
    import edge_tts

    for nom, module in list(sys.modules.items()):
        if nom.startswith("edge_tts"):
            for contexte in vars(module).values():
                if isinstance(contexte, ssl.SSLContext):
                    contexte.load_default_certs()  # certains antivirus ajoutent leur certificat à Windows
    return edge_tts


def voix() -> dict:
    """Les voix par langue. La liste change peu : on la garde une semaine, et on s'en passe sans internet."""
    garde = DONNEES / "voix.json"
    try:
        if time.time() - garde.stat().st_mtime < 7 * 86400:
            return json.loads(garde.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    par_langue: dict = {}
    try:
        for v in asyncio.run(asyncio.wait_for(_edge().list_voices(), 20)):
            prenom = re.sub(r"(Multilingual)?Neural$", "", v["ShortName"].split("-")[-1])
            par_langue.setdefault(v["Locale"], []).append([v["ShortName"], f"{prenom} ({'femme' if v['Gender'] == 'Female' else 'homme'})"])
        garde.write_text(json.dumps(par_langue), encoding="utf-8")
    except Exception as erreur:  # noqa: BLE001
        print("Voix :", repr(erreur), flush=True)
        try:
            return json.loads(garde.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return par_langue


def options() -> list[dict]:
    connues = voix()
    langues = [l for l in LANGUES if l[0] in connues]
    if not langues:
        raise Erreur("Je n'arrive pas à joindre les voix de Microsoft. Vérifie internet, puis rouvre l'app.")
    return [
        dict(cle="langue", libelle="Langue", genre="choix", choix=langues, defaut="fr-FR"),
        dict(cle="voix", libelle="Voix", genre="choix", selon="langue", choix={l: connues[l] for l, _ in langues}, defaut=connues[langues[0][0]][0][0]),
        dict(cle="vitesse", libelle="Vitesse", genre="curseur", min=-50, max=50, pas=5, defaut=0, unite=" %"),
        dict(cle="hauteur", libelle="Hauteur", genre="curseur", min=-30, max=30, pas=5, defaut=0, unite=" Hz", plus=True),
    ]


def dire_texte(texte: str, options: dict, avancer=lambda n: None) -> tuple[bytes, list]:
    if not re.fullmatch(r"[A-Za-z0-9-]+", str(options.get("voix"))):
        raise Erreur("Choisis une voix.")

    async def lire():
        son, phrases = bytearray(), []
        async for m in _edge().Communicate(texte, options["voix"], rate=f"{int(options.get('vitesse') or 0):+d}%", pitch=f"{int(options.get('hauteur') or 0):+d}Hz").stream():
            if m["type"] == "audio":
                son += m["data"]
            else:
                phrases.append((m["offset"] / 1e7, (m["offset"] + m["duration"]) / 1e7, m["text"]))
                avancer(sum(len(p[2]) for p in phrases))
        return bytes(son), phrases
    son, phrases = asyncio.run(lire())
    if not son:
        raise Erreur("Microsoft n'a rien renvoyé. Réessaie dans un instant.")
    return son, phrases


def essai(options: dict, texte: str) -> bytes:
    """Quelques mots, pour entendre la voix avant de la choisir."""
    texte = " ".join(texte.split())[:160] or ("Bonjour, voici ma voix. Est-ce qu'elle te plaît ?" if str(options.get("langue", "fr")).startswith("fr") else "Hello! 1, 2, 3.")
    return dire_texte(texte, options)[0]


def preparer(source, options, dossier, vu) -> list[Tache]:
    texte = str(source or "").strip()
    if not texte:
        raise Erreur("Écris d'abord un texte.")
    premiers = re.split(r"[\n.!?…]", texte)[0].strip() or texte
    return [Tache(premiers[:60], dossier, options, texte)]


def faire(tache: Tache) -> None:
    tache.dire("Lecture", 0)
    son, phrases = dire_texte(tache.source, tache.options, lambda n: tache.dire("Lecture", min(99, 100 * n / len(tache.source))))
    fichier = tache.temporaire / "voix.mp3"
    fichier.write_bytes(son)
    fichier.with_suffix(".srt").write_text(en_srt(phrases), encoding="utf-8")
    tache.ranger(fichier, tache.titre)
