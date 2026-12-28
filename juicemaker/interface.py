"""Fait d'un formulaire technique l'interface d'une vraie app.

Le reste du code connaît des options (« --outscale », nombre, défaut 4). Ici, on décide de ce que
voit l'utilisateur : un curseur « Agrandissement » de 1 à 8, une zone où déposer son image, un bouton
« Améliorer l'image ». Aucune commande ne doit apparaître à l'écran.

Chaque champ reçoit :
    groupe      "principal", "plus", "technique" ou "cache" (géré tout seul)
    libelle     en français quand on connaît le mot ; fr=True signale qu'il n'est plus à traduire
    bornes      {min, max, pas} : le nombre devient un curseur
    reperes     [gauche, droite] : ce que veulent dire les deux bouts du curseur
    etiquettes  {valeur: texte lisible} pour les choix ; souple=True autorise une autre valeur
    media       image, audio, video, pdf… : ce que la zone de dépôt attend
    style       couleur, hasard, cases, taille : contrôles particuliers
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

LIBELLES = {
    "input": "", "inputs": "", "file": "", "files": "", "path": "", "source": "", "src": "", "infile": "", "filename": "",
    "model": "Modèle", "model_name": "Modèle", "model_type": "Type de modèle", "model_size": "Taille du modèle",
    "language": "Langue", "lang": "Langue", "target_language": "Langue d'arrivée", "source_language": "Langue de départ",
    "target_lang": "Langue d'arrivée", "source_lang": "Langue de départ", "to": "Vers", "from": "Depuis",
    "task": "Que faire", "mode": "Mode", "action": "Action", "method": "Méthode", "algorithm": "Méthode", "type": "Type", "preset": "Préréglage",
    "prompt": "Décris ce que tu veux", "negative_prompt": "Ce que tu ne veux pas", "initial_prompt": "Contexte pour aider",
    "text": "Ton texte", "texte": "Ton texte", "message": "Ton message", "question": "Ta question", "query": "Ta recherche",
    "url": "Lien", "urls": "Liens", "link": "Lien", "website": "Site web", "title": "Titre", "name": "Nom", "username": "Nom d'utilisateur",
    "usernames": "Noms d'utilisateur", "user": "Utilisateur", "author": "Auteur", "email": "Adresse e-mail", "password": "Mot de passe",
    "voice": "Voix", "speaker": "Voix", "speaker_id": "Voix", "speed": "Vitesse", "rate": "Vitesse", "pitch": "Hauteur de la voix", "volume": "Volume",
    "output_format": "Format du résultat", "format": "Format", "ext": "Format", "extension": "Format", "audio_format": "Format audio",
    "video_format": "Format vidéo", "extract_audio": "Garder seulement le son", "audio_only": "Garder seulement le son",
    "audio_quality": "Qualité du son", "quality": "Qualité", "resolution": "Résolution", "bitrate": "Débit", "fps": "Images par seconde",
    "size": "Taille", "width": "Largeur", "height": "Hauteur", "scale": "Agrandissement", "outscale": "Agrandissement", "upscale": "Agrandissement",
    "scale_factor": "Agrandissement", "factor": "Facteur", "zoom": "Zoom", "length": "Longueur", "duration": "Durée", "start": "Début", "end": "Fin",
    "strength": "Intensité", "denoise_strength": "Réduction du bruit", "denoise": "Réduire le bruit", "noise": "Bruit", "intensity": "Intensité",
    "opacity": "Opacité", "brightness": "Luminosité", "contrast": "Contraste", "saturation": "Saturation", "sharpness": "Netteté",
    "blur": "Flou", "rotate": "Rotation", "rotation": "Rotation", "angle": "Angle", "flip": "Retourner", "crop": "Recadrer", "invert": "Inverser les couleurs",
    "color": "Couleur", "colour": "Couleur", "colors": "Nombre de couleurs", "bgcolor": "Couleur du fond", "background_color": "Couleur du fond",
    "background": "Fond", "palette": "Palette", "font": "Police", "font_size": "Taille du texte", "style": "Style", "theme": "Thème",
    "steps": "Nombre d'étapes", "num_steps": "Nombre d'étapes", "num_inference_steps": "Nombre d'étapes", "iterations": "Nombre de passages",
    "guidance_scale": "Fidélité à la description", "cfg_scale": "Fidélité à la description", "temperature": "Créativité", "seed": "Hasard",
    "count": "Combien de fois", "number": "Nombre", "num": "Nombre", "n": "Nombre", "num_images": "Nombre d'images", "limit": "Nombre maximum",
    "max_tokens": "Longueur maximale", "max_length": "Longueur maximale", "repeat": "Répétitions", "loop": "En boucle",
    "face_enhance": "Améliorer les visages", "only_mask": "Garder seulement le masque", "alpha_matting": "Contours plus fins",
    "post_process_mask": "Nettoyer le masque", "word_timestamps": "Repérer chaque mot", "highlight_words": "Surligner les mots",
    "subtitles": "Sous-titres", "write_subs": "Télécharger les sous-titres", "write_subtitles": "Télécharger les sous-titres", "embed_subs": "Incruster les sous-titres",
    "write_thumbnail": "Télécharger la miniature", "playlist": "Toute la playlist", "yes_playlist": "Toute la playlist", "no_playlist": "Seulement cette vidéo",
    "watch": "Surveiller le dossier", "recursive": "Inclure les sous-dossiers", "overwrite": "Remplacer les fichiers existants",
    "force": "Forcer", "delete_input": "Supprimer l'original ensuite", "shout": "Crier", "csv": "Tableau CSV", "xlsx": "Tableau Excel", "json": "Fichier JSON",
    "print_all": "Tout afficher", "print_found": "Seulement ce qui est trouvé", "nsfw": "Contenu pour adultes", "suffix": "Ajouter au nom du fichier",
    "output": "Enregistrer sous", "output_file": "Enregistrer sous", "output_path": "Enregistrer sous", "output_dir": "Dossier du résultat",
    "outdir": "Dossier du résultat", "outfile": "Enregistrer sous", "out": "Enregistrer sous", "folder": "Dossier", "directory": "Dossier", "dir": "Dossier",
}
ENTREES = dict(image="Ton image", video="Ta vidéo", audio="Ton fichier audio", pdf="Ton PDF", texte="Ton document", tableau="Ton tableau", fichier="Ton fichier")
ENTREES_PLURIEL = dict(image="Tes images", video="Tes vidéos", audio="Tes fichiers audio", pdf="Tes PDF", texte="Tes documents",
                       tableau="Tes tableaux", fichier="Tes fichiers")
VALEURS = {
    "auto": "Automatique", "default": "Normal", "none": "Aucun", "off": "Désactivé", "on": "Activé", "all": "Tout", "true": "Oui", "false": "Non",
    "yes": "Oui", "no": "Non", "transcribe": "Transcrire", "translate": "Traduire", "fast": "Rapide", "slow": "Lent", "normal": "Normal",
    "low": "Faible", "medium": "Moyen", "high": "Élevé", "ultra": "Maximum", "best": "Le meilleur", "worst": "Le plus léger", "tiny": "Minuscule",
    "small": "Petit", "base": "Basique", "large": "Grand", "big": "Grand", "huge": "Très grand", "turbo": "Turbo", "full": "Complet",
    "gray": "Gris", "grey": "Gris", "grayscale": "Noir et blanc", "color": "Couleur", "black": "Noir", "white": "Blanc", "red": "Rouge",
    "green": "Vert", "blue": "Bleu", "yellow": "Jaune", "orange": "Orange", "pink": "Rose", "purple": "Violet", "dark": "Sombre", "light": "Clair",
    "male": "Homme", "female": "Femme", "man": "Homme", "woman": "Femme", "horizontal": "Horizontal", "vertical": "Vertical", "both": "Les deux",
    "left": "Gauche", "right": "Droite", "top": "Haut", "bottom": "Bas", "center": "Centre", "random": "Au hasard", "image": "Image",
    "video": "Vidéo", "audio": "Son", "text": "Texte", "file": "Fichier", "folder": "Dossier", "easy": "Facile", "hard": "Difficile",
}
VERBES = [
    (r"(remov\w*|eras\w*|delet\w*|cut\w*)\W+(\w+\W+){0,3}background|background\W+remov", "Enlever le fond"),
    (r"transcri(be|pt)|speech[- ](to[- ]text|recognition)", "Transcrire"),
    (r"text[- ]to[- ]speech|\btts\b", "Créer la voix"),
    (r"upscal|super[- ]resolution|restoration|restor\w+ (images?|photos?|faces?)|denois", "Améliorer"),
    (r"(audio|video|media|youtube)\W+(\w+\W+){0,3}download|download(er|ing|s)?\b", "Télécharger"),
    (r"face[- ]?swap|deepfake", "Échanger les visages"),
    (r"colori[sz](e|ation)", "Coloriser"),
    (r"compress|optimi[sz]e (images?|files?)", "Compresser"),
    (r"separat\w* (vocals?|music|audio|stems?)|source separation", "Séparer les pistes"),
    (r"translat(e|or|ion)", "Traduire"),
    (r"summari[sz]", "Résumer"),
    (r"\bocr\b|extract\w* text", "Lire le texte"),
    (r"convert|\bturns? (any|your|an?|images?|photos?)\b|transform", "Convertir"),
    (r"hunt|search|find\b|look ?up", "Rechercher"),
    (r"generat|creat\w+|synthesi[sz]", "Créer"),
    (r"organi[sz]e|sort files|renam", "Ranger"),
    (r"analy[sz]", "Analyser"),
    (r"extract", "Extraire"),
]
ACTIONS = {
    "download": "Télécharger", "convert": "Convertir", "list": "Voir la liste", "search": "Rechercher", "create": "Créer", "generate": "Créer",
    "new": "Nouveau", "add": "Ajouter", "remove": "Retirer", "delete": "Supprimer", "extract": "Extraire", "compress": "Compresser",
    "merge": "Fusionner", "split": "Découper", "translate": "Traduire", "transcribe": "Transcrire", "train": "Entraîner", "info": "Informations",
    "show": "Afficher", "export": "Exporter", "import": "Importer", "encrypt": "Chiffrer", "decrypt": "Déchiffrer", "rename": "Renommer",
    "start": "Démarrer", "play": "Jouer", "record": "Enregistrer", "resize": "Redimensionner", "rotate": "Tourner", "crop": "Recadrer",
    "watermark": "Filigrane", "upscale": "Agrandir", "separate": "Séparer", "edit": "Modifier", "preview": "Aperçu", "update": "Mettre à jour",
}

TECHNIQUE = re.compile(
    r"(^|_)(device|devices|gpu|gpus|cuda|cpu|mps|onnx|providers?|fp16|fp32|half|precision|dtype|threads?|workers?|jobs?|proc|processes|batch|"
    r"tile|tiles|pad|cache|log|logs|logging|loglevel|verbose|verbosity|debug|quiet|silent|dry|config|cfg|port|host|listen|server|proxy|"
    r"timeout|retry|retries|checkpoint|ckpt|weights|token|tokens|key|agent|cookies?|rank|backend|profile|trace|progress|beam|patience|logprob|"
    r"suppress|penalty|extras?|sessions?|memory|vram|offload|compile|seed_everything|env|encoding|punctuations?|plugin|plugins|internal|"
    r"experimental|legacy|ignore|update|upgrade|sleep|interval|ipv4|ipv6|http|hls|dash|xff|metafiles|extractors?|postprocessors?|args|compat|alias|traffic|insecure|simulate|xattrs|api|mso|twofactor|cmd|newline|console|mtime|workaround|multistreams|regex|address|best_of|fallback|compression_ratio_threshold|upsampler|socket|rate_limit|fragment|fragments|buffer|netrc|exec|"
    r"certificate|headers?|impersonate|abort|archive|local|tor|dump|manifest|ffmpeg|template)(_|$)|(model|ckpt|config)_(dir|path|file)|^no_")
SORTIE = re.compile(r"(^|_)(out|output|outputs|save|dest|destination|export|result|results|outfile|outdir)(_|$)")
ACTION_TECHNIQUE = re.compile(r"server|https?\b|byte stream|stdin|migrat|debug|completion|config|cache|telemetry|benchmark|daemon|shell|login|token", re.I)

MEDIAS = [
    ("pdf", r"\bpdfs?\b"), ("tableau", r"\b(csv|xlsx?|spreadsheet)s?\b"),
    ("video", r"\b(videos?|movies?|clips?|mp4|mkv)\b"), ("audio", r"\b(audios?|sounds?|songs?|music|vocals?|speech|wav|mp3|flac)\b"),
    ("image", r"\b(images?|img|pictures?|photos?|faces?|png|jpe?g|webp|mask)\b"), ("texte", r"\b(documents?|text files?|markdown|txt|docx?|epub|srt)\b"),
]
EXTENSIONS = {**{e: "image" for e in "png jpg jpeg webp bmp gif tiff".split()}, **{e: "audio" for e in "mp3 wav flac ogg m4a opus".split()},
              **{e: "video" for e in "mp4 mkv mov avi webm".split()}, "pdf": "pdf", **{e: "tableau" for e in "csv xlsx xls tsv".split()},
              **{e: "texte" for e in "txt md srt docx epub html".split()}}


BANAL = set("""a an the of to or and for from in is this your input inputs output file files path paths folder directory image images
video videos audio model name use used using text value set be process processed option optional""".split())


def _cle(c: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (c["cle"] or "").lower()).strip("_")


def humaniser(texte: str) -> str:
    if texte.lower() in VALEURS:
        return VALEURS[texte.lower()]
    if texte.lower() in EXTENSIONS or re.fullmatch(r"(vtt|tsv|json|jsonl|xml|svg|ico|avif|aac|yaml|zip|psd|bmp)", texte.lower()):
        return texte.upper()
    mots = re.sub(r"(?<=\w)[-_]+(?=\w)", " ", texte).strip()
    return mots[:1].upper() + mots[1:]


def nettoyer_aide(aide: str) -> str:
    """Garde ce qui aide à comprendre : pas de drapeaux, d'adresses ni de valeurs par défaut."""
    aide = re.sub(r"https?://\S+|\[(option|optional|experimental)\]|\((experimental|optional)\)", "", aide, flags=re.I)
    aide = re.sub(r"[(\[][^()\[\]]*(--\w|%[sd(]|default)[^()\[\]]*[)\]]", "", aide, flags=re.I)
    aide = re.sub(r"[;,.]?\s*\bdefaults?( value| is|:| to|=)\s*\S+.*$|<\|\w+\|>|`", "", aide, flags=re.I)
    aide = re.sub(r"\s+", " ", aide).strip(" .;,:-")
    if len(aide) > 150:
        phrase = re.match(r".{30,150}?[.;](?= )", aide)
        aide = phrase[0].rstrip(".;") if phrase else aide[:150].rsplit(" ", 1)[0] + "…"
    aide = re.sub(r",? (you can )?specify None .*$", "", aide)
    if re.search(r"(^|\s)--?\w|%\(", aide):
        return ""
    return aide[:1].upper() + aide[1:]


# --------------------------------------------------------------------------- choix et curseurs

MOTS_VIDES = set("s e g the a an of to see if is are be it this that and with for in on by etc separated use".split())
FAVORIS = {"extract_audio", "audio_only", "prompt", "language", "quality", "scale", "outscale", "style", "voice", "size"}


def choix_dans_aide(c: dict) -> list[str]:
    """« Options: auto | jpg | png », « {a,b,c} », « 'x' or 'y' » : une liste cachée dans l'explication."""
    aide = re.sub(r"\s*\((default|best|worst|recommended)[^)]*\)", "", c.get("aide") or "", flags=re.I)
    element = r"[\"'`]?([\w][\w.+-]*)[\"'`]?"
    motifs = (
        r"(?:(?:options?|values?|names?|formats?|types?|modes?|supported|available(?: \w+)?|supports)\s*(?:are|is|:|=|\()+|(?:choices|choose (?:from|between)|one of|either)\s*:?)"
        rf"\s*[\[({{]?((?:{element}\s*(?:\||,|/|\bor\b)\s*(?:or\s+)?)+{element})",
        rf"((?:{element}\s*\|\s*)+{element})", r"\{([\w.+-]+(?:\s*,\s*[\w.+-]+)+)\}",
        r"((?:[\"'`][\w.+-]+[\"'`]\s*(?:\([^)]*\))?\s*(?:,|/|\bor\b)\s*(?:or\s+)?)+[\"'`][\w.+-]+[\"'`])",
    )
    defaut = "" if c.get("defaut") is None else str(c["defaut"])
    for motif in motifs:
        m = re.search(motif, aide, re.I)
        if not m:
            continue
        valeurs = [v.strip("\"'`.") for v in re.split(r"\s*(?:\||,|/|\bor\b)\s*", re.sub(r"\([^)]*\)", "", m[1]))]
        valeurs = list(dict.fromkeys(v for v in valeurs if v))
        if 2 <= len(valeurs) <= 40 and (not defaut or defaut in valeurs) and all(re.fullmatch(r"[\w.+-]{1,40}", v) for v in valeurs) \
                and not all(re.fullmatch(r"[\d.]+", v) for v in valeurs) and not MOTS_VIDES & {v.lower() for v in valeurs}:
            return valeurs
    return []


def _nombre(valeur) -> float | None:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return None


BOUTS = {"best": "Meilleur", "worst": "Moins bon", "slow": "Lent", "slowest": "Lent", "fast": "Rapide", "fastest": "Rapide", "low": "Faible",
         "lowest": "Faible", "high": "Fort", "highest": "Fort", "weak": "Faible", "strong": "Fort", "none": "Aucun", "off": "Aucun", "full": "Maximum",
         "small": "Petit", "smallest": "Petit", "large": "Grand", "largest": "Grand"}


def reperes(aide: str, plage: dict) -> list[str] | None:
    """« 0 (best) and 10 (worst) » : sans ces mots, on croirait que pousser à droite améliore."""
    dits = {float(n): BOUTS[mot.lower()] for n, mot in re.findall(r"(-?\d+(?:\.\d+)?)\s*(?:\(|=|is |for |means )\s*(?:the )?([a-z]+)", aide, re.I)
            if mot.lower() in BOUTS}
    bouts = [dits.get(float(plage["min"]), ""), dits.get(float(plage["max"]), "")]
    return bouts if all(bouts) else None


def bornes(c: dict, cle: str) -> dict | None:
    """Plage raisonnable d'un curseur, d'après l'explication, puis le nom, puis la valeur habituelle."""
    aide, defaut, entier = c.get("aide") or "", _nombre(c.get("defaut")), c["genre"] == "entier"

    def plage(mini, maxi, pas=None):
        if defaut is not None and not mini <= defaut <= maxi:
            return None
        if pas is None:
            pas = 1 if entier else 0.05 if maxi - mini <= 2 else 0.1 if maxi - mini <= 20 else 1
        if defaut is not None and abs(round((defaut - mini) / pas) * pas + mini - defaut) > 1e-6:
            pas = 1 if entier else 0.01
        propre = (lambda x: int(x) if float(x).is_integer() else x)
        return dict(min=propre(mini), max=propre(maxi), pas=pas)

    if c.get("mini") is not None and c.get("maxi") is not None:
        return plage(c["mini"], c["maxi"])
    if re.search(r"\b0\b[^.]{0,60}\b1\b (for|is|means|=)|\b0(\.0)?\s*(-|–|to|and|,)\s*1(\.0)?\b(?!\d)", aide) and not entier:
        return plage(0, 1)
    aide = re.sub(r"\s*\((best|worst|default|slow|fast)\w*\)", "", aide, flags=re.I)
    m = re.search(r"(?:between|from|range|in|[(\[])\s*:?\s*[(\[]?(-?\d+(?:\.\d+)?)\s*(?:-|–|to|and|\.\.|,|~)\s*(-?\d+(?:\.\d+)?)\b(?!\s*,)", aide, re.I)
    if m and float(m[1]) < float(m[2]) and (trouve := plage(float(m[1]), float(m[2]))):
        return trouve
    unitaire = not entier and (defaut is None or 0 <= defaut <= 1)
    noms = [
        (r"quality|percent|opacity|volume", (0, 1) if unitaire and defaut is not None else (0, 100)),
        (r"strength|probability|confidence|conf|iou|top_p|ratio|weight|alpha|similarity|intensity", (0, 1) if unitaire else None),
        (r"threshold", (0, 1) if unitaire else (0, 255) if entier else None), (r"temperature", (0, 2, 0.1)),
        (r"fps", (1, 60)), (r"guidance|cfg", (1, 20, 0.5)), (r"steps|iterations", (1, 150)),
        (r"speed|rate|pitch|tempo", None if entier else (0.25, 4, 0.05)), (r"(up|out)?scale|zoom|factor", (1, 8, 1 if entier else 0.5)),
        (r"width|height|size|resolution", (64, 2048, 8) if (defaut or 0) >= 64 else None), (r"font", (6, 120)),
        (r"angle|rotat\w*|degrees?", (0, 360)), (r"blur|radius|erode|dilate|feather|margin|border", (0, 50)),
        (r"count|num|number|n|repeat|limit|top_k", (1, 20) if (defaut or 1) <= 10 else None),
    ]
    for motif, valeurs in noms:
        if re.search(rf"(^|_)({motif})(_|$)", cle) and valeurs and (trouve := plage(*valeurs)):
            return trouve
    if defaut and defaut > 0:
        if unitaire:
            return plage(0, 1)
        ampleur = next(p for p in (5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 1e9) if p >= defaut * 2.5)
        return plage(1 if entier else 0, ampleur) if ampleur < 1e9 else None
    return None


# --------------------------------------------------------------------------- champs


def _media(c: dict, cle: str, contexte: str) -> str:
    extension = Path(c.get("modele") or "").suffix.lstrip(".").lower()
    if extension in EXTENSIONS:
        return EXTENSIONS[extension]
    for texte in (cle.replace("_", " "), c.get("aide") or "", contexte):
        trouves = [(m.start(), nom) for nom, motif in MEDIAS if (m := re.search(motif, texte, re.I))]
        if trouves:
            return min(trouves)[1]
    return "fichier"


def _sortie_auto(c: dict, cle: str) -> bool:
    return c["genre"] in ("sortie", "dossier") and bool(SORTIE.search(cle))


def habiller_champ(c: dict, contexte: str) -> None:
    cle, brut = _cle(c), c.get("aide") or ""
    exemples = [e for e in c.get("exemples", []) if e]
    if c["genre"] == "texte" and c.get("modele") and Path(c["modele"]).suffix.lstrip(".").lower() in EXTENSIONS:
        c["genre"] = "fichier"
    if c["genre"] in ("texte", "zone") and re.search(r"(^|_)(urls?|links?)(_|$)", cle):
        c["genre"], c["style"] = "texte", "lien"

    if c["genre"] == "texte" and not c["multiple"] and _nombre(c["defaut"]) is not None and bornes(dict(c, genre="entier"), cle):
        c["genre"] = "nombre" if "." in str(c["defaut"]) else "entier"

    # Une liste de choix, déclarée ou devinée.
    if c["genre"] == "choix" and len(c["choix"]) > 3 and all(re.fullmatch(r"-?\d+", v) for v in c["choix"]):
        nombres = sorted(map(int, c["choix"]))
        if nombres[-1] - nombres[0] == len(nombres) - 1:  # choices=range(1, 11)
            c.update(genre="entier", mini=nombres[0], maxi=nombres[-1])
            del c["choix"]
    if c["genre"] in ("texte", "fichier", "sortie") and not c["multiple"] and not c.get("style") and (trouves := choix_dans_aide(c)):
        c.update(genre="choix", choix=trouves, souple=True)
    elif c["genre"] == "texte" and not c["multiple"] and c["drapeau"] and exemples and c["defaut"] not in (None, "") \
            and all(re.fullmatch(r"[\w.+-]{1,40}", e) for e in exemples):
        c.update(genre="choix", choix=list(dict.fromkeys([str(c["defaut"]), *exemples])), souple=True)
    if c["genre"] == "choix":
        c["etiquettes"] = {v: humaniser(v) for v in c["choix"]}
        c["conseilles"] = [e for e in dict.fromkeys(exemples) if e in c["choix"]]
        if cle in ("task", "action", "command") and all(v.lower() in VALEURS or v.lower() in ACTIONS for v in c["choix"]):
            c["etiquettes"] = {v: ACTIONS.get(v.lower()) or VALEURS[v.lower()] for v in c["choix"]}
            c["verbes"] = True  # le bouton principal reprend le choix
        if re.search(r"(^|_)(lang|language|langue|locale)s?(_|$)", cle):
            c["style"] = "langue"

    # Contrôles particuliers.
    if re.search(r"(^|_)(bg|background|text|font|fill|stroke)?_?colou?r(_|$)", cle) and c["genre"] in ("texte", "entier", "zone"):
        lignes = str(c["defaut"] or "").split("\n")
        if len(lignes) in (3, 4) and all(re.fullmatch(r"\d{1,3}", v) for v in lignes):
            c.update(style="couleur", format="rgba" if len(lignes) == 4 else "rgb")
        elif re.fullmatch(r"#[0-9a-fA-F]{6}", str(c["defaut"] or "")) or re.search(r"\bhex\b|#[0-9a-f]{6}", brut, re.I):
            c.update(style="couleur", format="hex")
    elif c["genre"] in ("entier", "nombre") and not c["multiple"]:
        if re.search(r"(^|_)seed$", cle):
            c["style"] = "hasard"
        elif not c.get("compteur") and (plage := bornes(c, cle)):
            c["bornes"] = plage
            c["reperes"] = reperes(brut, plage)
    elif isinstance(c.get("cases"), int) and 2 <= c["cases"] <= 4:
        c["style"] = "cases"

    # Le bon mot, et le bon groupe.
    c["fr"] = cle in LIBELLES
    entree = c["genre"] == "fichier" and not SORTIE.search(cle) and not re.search(r"config|cfg|ckpt|weights|model|cookies|log", cle)
    if entree:
        c["media"] = _media(c, cle, contexte)
        c["dossier_possible"] = bool(re.search(r"\b(folder|directory|dir)\b", brut, re.I))
        if cle not in LIBELLES or not LIBELLES[cle]:
            generique = re.sub(r"(^|_)(input|inputs|in|file|files|path|paths|filename|source|src|image|images|img|audio|audios|video|videos|pdf|photo|infile|"
                               r"document|documents|csv|music|song|media)(?=_|$)", "", cle).strip("_") == ""
            if generique:
                c.update(libelle=(ENTREES_PLURIEL if c["multiple"] else ENTREES)[c["media"]], fr=True)
        if not c["drapeau"] and c["defaut"] in (None, "-") or c.get("modele"):
            c.update(requis=True, defaut=None)
    elif LIBELLES.get(cle):
        c["libelle"] = LIBELLES[cle]
    elif c["genre"] == "dossier" and cle in ("path", "input", "source"):
        c.update(libelle="Ton dossier", fr=True)
    else:
        c.update(libelle=humaniser(c["libelle"]), fr=False)

    technique = bool(TECHNIQUE.search(cle) or re.search(r"\b(terminal|ansi|emit color|stdout|stderr|debugging)\b", brut, re.I)) or c["genre"] == "secret" and not c["requis"]
    destination = c["drapeau"] and c["genre"] in ("fichier", "dossier") and re.search(
        r"\b(where|should be|to|will be) (\w+ ){0,4}(saved?|stored?|written|downloaded)\b", brut, re.I)
    if _sortie_auto(c, cle) or destination:
        c["groupe"] = "cache"
        c["requis"] = False
    elif c["requis"] or not c["drapeau"]:
        c["groupe"] = "principal"
    elif technique:
        c["groupe"] = "technique"
    else:
        c["groupe"] = "plus"
    c["aide"] = nettoyer_aide(brut)
    if c.get("souple") and re.search(r"\||options?:|choices", c["aide"], re.I):
        c["aide"] = nettoyer_aide(re.split(r"\b(options?|choices|names?|values|formats?)\b\s*:|\w+\s*\|", brut, flags=re.I)[0])
    if len(c["aide"]) < 4 or not set(re.findall(r"[a-z]+", c["aide"].lower())) - BANAL - set(cle.split("_")):
        c["aide"] = ""  # « Model name », « Input image or folder » : le titre le dit déjà
    if c["genre"] in ("texte", "zone") and exemples and "\n" not in exemples[0]:
        c["exemple"] = exemples[0][:160]


def _interet(c: dict) -> float:
    note = {"fichier": 7, "zone": 4, "choix": 3, "texte": 1, "bascule": 1, "dossier": 1}.get(c["genre"], 1)
    note -= 8 * bool(re.search(r"suffix|prefix|initial_prompt", _cle(c)))
    note -= 5 * (c["genre"] == "fichier" and not c.get("vedette"))  # un second fichier, facultatif
    note += 2 * (_cle(c) in FAVORIS)
    note += 6 * bool(c.get("vedette")) + 3 * bool(c.get("fr")) + 1.5 * bool(c.get("bornes")) + bool(c.get("aide")) + 2 * (c.get("style") in ("couleur", "lien"))
    return note


def habiller_formulaire(f: dict, contexte: str) -> dict:
    for c in f["champs"]:
        habiller_champ(c, contexte)
    # Un fichier à traiter suffit : les entrées d'abord, puis les réglages les plus parlants.
    libres = [c for c in f["champs"] if c["groupe"] == "plus"]
    places = 6 - sum(c["groupe"] == "principal" for c in f["champs"])
    if len(libres) <= places + 1:
        choisis = [c for c in libres if _interet(c) > 0]
    else:
        choisis = [c for c in sorted(libres, key=_interet, reverse=True) if _interet(c) >= 4][:max(3, places)]
    for c in choisis:
        c["groupe"] = "principal"
    if len(libres) > 25:  # des dizaines d'options : seules celles qu'on sait nommer restent à portée de main
        for c in libres:
            if c["groupe"] == "plus" and not (c["fr"] or c.get("vedette") or c["genre"] == "choix"):
                c["groupe"] = "technique"
    ordre = {"fichier": 0, "zone": 1, "texte": 2, "dossier": 2, "choix": 3, "entier": 4, "nombre": 4, "bascule": 6}
    f["champs"].sort(key=lambda c: (c["groupe"] != "principal", not c["requis"], bool(c["drapeau"]), ordre.get(c["genre"], 5)) if c["groupe"] == "principal" else (True, False, 0))
    for s in f["sous"]:
        habiller_formulaire(s, contexte)
        aide = nettoyer_aide(s["aide"])
        s["technique"] = bool(ACTION_TECHNIQUE.search(f"{s['nom']} {s['aide']}"))
        s["fr"] = True
        fichier = next((c for c in s["champs"] if c.get("media") and c["groupe"] == "principal"), None)
        if re.search(r"\b(folder|directory)\b.{0,12}\binput\b", s["aide"], re.I):
            s.update(titre="Tout un dossier", aide="")
            for c in s["champs"]:
                if c is fichier:
                    c.update(genre="dossier", libelle="Ton dossier", fr=True)
        elif re.search(r"\bfile\b.{0,12}\binput\b", s["aide"], re.I) and fichier:
            s.update(titre=dict(image="Une image", video="Une vidéo", audio="Un son", pdf="Un PDF").get(fichier["media"], "Un fichier"), aide="")
        elif s["nom"].lower() in ACTIONS:
            s.update(titre=ACTIONS[s["nom"].lower()], aide=aide, verbe=ACTIONS[s["nom"].lower()])
        elif len(s["nom"]) <= 2 and aide:
            s.update(titre=aide[:60], aide="", fr=False)
        else:
            s.update(titre=humaniser(s["nom"]), aide=aide, fr=False)
    f["sous"].sort(key=lambda s: (s["technique"], not any(c.get("media") and c["requis"] for c in s["champs"]), not s.get("vedette")))
    if f["sous"] and all(s["technique"] for s in f["sous"]):
        for s in f["sous"]:
            s["technique"] = False
    return f


def habiller(entree: dict, infos: dict) -> dict:
    """Copie de l'entrée, prête à afficher."""
    entree = copy.deepcopy(entree)
    contexte = f"{infos.get('nom', '')} {infos.get('description', '')}"
    if entree.get("formulaire"):
        habiller_formulaire(entree["formulaire"], contexte)
    if entree["genre"] != "web" or re.search(r"\.(py|js)$", entree.get("titre") or ""):
        nom = re.sub(r"\.(py|js|sh|bat)$", "", entree.get("titre") or "")
        entree["titre"] = humaniser(re.sub(r"^(inference|run|demo|cli)[-_](?=\w)", "", nom))
    entree["verbe"] = next((verbe for texte in (f"{entree.get('titre', '')} {contexte}", infos.get("intro", ""))
                            for motif, verbe in VERBES if re.search(motif, texte, re.I)), "Lancer")
    return entree


# --------------------------------------------------------------------------- au lancement


def completer_sorties(f: dict, valeurs: dict, dossier: Path) -> dict:
    """Choisit où enregistrer le résultat quand le programme l'exige : personne n'a à y penser."""
    valeurs = copy.deepcopy(valeurs)
    saisies = valeurs.setdefault("champs", {})
    source = next((str(saisies[c["cle"]]).splitlines()[0] for c in f.get("champs", [])
                   if saisies.get(c["cle"]) and c["genre"] in ("fichier", "texte", "dossier") and not SORTIE.search(_cle(c))
                   and Path(str(saisies[c["cle"]]).splitlines()[0]).is_absolute()), "")
    for c in f.get("champs", []):
        if not _sortie_auto(c, _cle(c)) or saisies.get(c["cle"]):
            continue
        if c["defaut"] not in (None, "", "-") or not (c["requis"] or not c["drapeau"] or c.get("modele")):
            continue
        suffixe = Path(c.get("modele") or "").suffix
        if not suffixe and c["genre"] == "sortie" and source and Path(source).is_file():
            suffixe = Path(source).suffix
        base = (Path(source).stem if source else "resultat") + ("-resultat" if source else "")
        nom, rang = base + suffixe, 2
        while (dossier / nom).exists():
            nom, rang = f"{base}-{rang}{suffixe}", rang + 1
        saisies[c["cle"]] = nom
    for s in f.get("sous", []):
        if s["nom"] == valeurs.get("sous"):
            valeurs["sous_valeurs"] = completer_sorties(s, valeurs.get("sous_valeurs") or {}, dossier)
    return valeurs
