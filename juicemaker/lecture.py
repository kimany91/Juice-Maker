"""Lit la page GitHub d'un projet (README et guides) pour en tirer ce qui sert à l'installer et à
adapter son interface :

    installation   paquets supplémentaires, modèles à télécharger…
    exemples       les commandes montrées par l'auteur, qui deviennent des exemples prêts à l'emploi
    options        ses explications, quand le programme n'en donne pas lui-même
    apercu         sa première capture d'écran

Seules des étapes connues et sans danger particulier sont reconnues : aucune commande du README
n'est exécutée telle quelle dans un terminal.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

from .analyse import lire_texte, trouver_readme

GUIDES = re.compile(r"^(install\w*|usage|quick[_-]?start|getting[_-]?started|setup|guide|tutorial)\.(md|rst|txt)$", re.I)
HORS_SUJET = re.compile(
    r"develop|contribut|\btest|docker|colab|evaluat|benchmark|citation|licen[cs]e|uninstall|changelog|release|"
    r"training|\btrain\b|fine-?tun|macos|\bmac\b|apple|nvidia only|\bamd\b|rocm|from source|troubleshoot", re.I)
VARIANTE = re.compile(r"gpu|cuda|rocm|amd|directml|silicon|metal|\bmac|tpu|jetson|xformers|flash[-_]?attn|deepspeed|triton|apex", re.I)
OUTILS_PIP = {"pip", "setuptools", "wheel", "virtualenv", "venv", "conda", "uv", "poetry", "pipx", "pipenv", "torch",
              "torchvision", "torchaudio", "pre-commit", "pytest", "black", "flake8", "ruff", "mypy", "build", "twine"}
DONNEES = re.compile(r"\.(pth?|onnx|safetensors|ckpt|bin|gguf|npy|npz|tflite|task|caffemodel|prototxt|weights|cfg|"
                     r"json|ya?ml|names|xml|h5|pkl|dat|txt|csv|ttf|otf|mp3|wav|png|jpg|mp4)$", re.I)
A_COMPLETER = re.compile(r"<[^>]*>?|\.\.\.|…|\$\{?\w|/path/|path/to|\b[Yy]our[_-]|YOUR_|\[[A-Z_ ]+\]|\{\w+\}")


def page_github(racine: Path) -> str:
    """README suivi des guides d'installation et d'utilisation."""
    chemins = [trouver_readme(racine)]
    for dossier in (racine, racine / "docs", racine / "doc"):
        if dossier.is_dir():
            chemins += sorted(p for p in dossier.iterdir() if p.is_file() and GUIDES.match(p.name))[:5]
    return "\n\n".join(lire_texte(c, 400_000) for c in dict.fromkeys(chemins) if c)


def commandes(texte: str) -> list[tuple[str, list[str]]]:
    """Toutes les commandes montrées dans la page : (titre de la section, mots)."""
    resultat, titres, dans_code, suite = [], {}, False, ""
    for ligne in texte.splitlines():
        if re.match(r"\s*(```|~~~)", ligne):
            dans_code, suite = not dans_code, ""
            continue
        titre = None if dans_code else re.match(r"(#{1,6})\s+(.*)", ligne)
        if titre:
            niveau = len(titre[1])
            titres = {n: t for n, t in titres.items() if n < niveau}
            titres[niveau] = titre[2]
            continue
        bruts = [ligne] if dans_code or re.match(r"( {4}|\t)", ligne) else re.findall(r"`([^`]+)`", ligne)
        for brut in bruts:
            brut = re.sub(r"^\s*(?:\(\w+\)\s*)?(?:[$>%]|PS [^>]*>|[A-Z]:\\[^>]*>)?\s*", "", brut)
            brut = suite + re.sub(r"\s+#\s.*$", "", brut).rstrip()
            suite = ""
            if re.search(r"[\\^`]$", brut) and dans_code:
                suite = brut[:-1] + " "
                continue
            for commande in re.split(r"\s*(?:&&|;)\s*", brut):
                try:
                    mots = shlex.split(commande.replace("\\", "/") if re.search(r"\w\\\w", commande) else commande)
                except ValueError:
                    continue
                if mots and re.fullmatch(r"[\w./-]+", mots[0]):
                    resultat.append((" ".join(t for t in titres.values() if len(t) < 90), mots))
    return resultat


# --------------------------------------------------------------------------- installation


def etapes_installation(texte: str, racine: Path, nom_projet: str) -> dict:
    """Ce que l'auteur demande d'installer en plus des dépendances déclarées."""
    paquets: list[str] = []
    fichiers: list[str] = []
    extras: set[str] = set()
    telechargements: list[dict] = []
    python: list[list[str]] = []
    memes_noms = {normaliser(nom_projet), normaliser(re.sub(r"^(open-?ai|py|python)-?", "", nom_projet))}

    for titre, mots in commandes(texte):
        hors_sujet = bool(HORS_SUJET.search(titre))
        ligne = " ".join(mots)
        mots = [m for m in mots if m != "sudo"]
        if mots[:2] == ["uv", "pip"]:
            mots = mots[1:]
        if len(mots) > 2 and re.fullmatch(r"python[\d.]*|py", mots[0]) and mots[1] == "-m":
            module = mots[2]
            if module == "pip":
                mots = mots[2:]
            elif module == "spacy" and mots[3:4] == ["download"] and len(mots) > 4 and not A_COMPLETER.search(ligne):
                python.append(["-m", "spacy", "download", mots[4]])
                continue
            elif module == "nltk.downloader" and not A_COMPLETER.search(ligne):
                python.append(["-m", *mots[2:]])
                continue
            elif module == "playwright" and mots[3:4] == ["install"]:
                python.append(["-m", "playwright", "install", "chromium"])
                continue
        if mots[:2] == ["playwright", "install"]:
            python.append(["-m", "playwright", "install", "chromium"])
        elif re.fullmatch(r"pip[\d.]*", mots[0]) and mots[1:2] == ["install"]:
            if "<" in ligne or "{" in ligne:
                continue
            _lire_pip(mots[2:], hors_sujet, racine, memes_noms, paquets, fichiers, extras)
        elif hors_sujet:
            continue
        elif re.fullmatch(r"python[\d.]*|py", mots[0]) and len(mots) > 1:
            script = mots[1].removeprefix("./")
            if (re.search(r"(download|fetch)\w*\.py$", script) and (racine / script).is_file()
                    and not A_COMPLETER.search(ligne)):
                python.append([script, *mots[2:]])
        elif mots[0] in ("wget", "curl"):
            fichier = _lire_telechargement(mots, ligne)
            if fichier and fichier not in telechargements:
                telechargements.append(fichier)
        elif (mots[0] in ("huggingface-cli", "hf") and mots[1:2] == ["download"] and "--local-dir" in mots
              and not A_COMPLETER.search(ligne)):
            cible = mots[mots.index("--local-dir") + 1:][:1]
            if cible and _interne(cible[0]):
                python.append(["-m", "huggingface_hub.cli.hf", *[m for m in mots[1:] if not m.startswith("--local-dir-use")]])
    uniques = [list(p) for p in dict.fromkeys(tuple(p) for p in python)]
    return dict(paquets=list(dict.fromkeys(paquets))[:12], fichiers=list(dict.fromkeys(fichiers))[:3],
                extras=sorted(extras), telechargements=telechargements[:8], python=uniques[:6])


def normaliser(nom: str) -> str:
    return re.sub(r"[-_.]+", "-", nom).lower()


def _interne(chemin: str) -> bool:
    return not re.match(r"[/~]|[A-Za-z]:", chemin) and ".." not in Path(chemin).parts


def _lire_pip(mots, hors_sujet, racine, memes_noms, paquets, fichiers, extras) -> None:
    if any(m.startswith(("--index-url", "--extra-index-url", "-i", "-f", "--find-links")) for m in mots):
        return  # presque toujours PyTorch, déjà choisi selon la carte graphique
    iterateur = iter(mots)
    for mot in iterateur:
        if mot in ("-r", "--requirement"):
            fichier = next(iterateur, "").removeprefix("./")
            if (not hors_sujet and _interne(fichier) and (racine / fichier).is_file() and not VARIANTE.search(fichier)
                    and not re.search(r"dev|test|doc|lint|train|cpu", fichier, re.I)):
                fichiers.append(fichier)
            continue
        local = re.fullmatch(r"\.(?:/)?\[([\w,-]+)\]", mot)
        nom = re.fullmatch(r"([A-Za-z0-9][\w.-]*)(?:\[([\w,-]+)\])?([<>=!~]=?[\w.,<>=!~*]+)?", mot)
        propre = local[1] if local else nom[2] if nom and normaliser(nom[1]) in memes_noms else None
        if propre:
            extras.update(e for e in propre.split(",") if not VARIANTE.search(e)
                          and not re.search(r"dev|test|doc|lint|pin|build", e, re.I))
        elif nom and not hors_sujet and not any(
                normaliser(nom[1]) == m or normaliser(nom[1]).endswith("-" + m) for m in memes_noms if m):
            if (normaliser(nom[1]) not in OUTILS_PIP and not VARIANTE.search(nom[1])
                    and not re.search(r"\.(txt|whl|gz|toml)$", mot)):
                paquets.append(mot)


def _lire_telechargement(mots: list[str], ligne: str) -> dict | None:
    if A_COMPLETER.search(ligne) or "|" in mots or ">" in mots:
        return None
    url = next((m for m in mots if m.startswith("https://")), None)
    if not url:
        return None
    dossier, nom = "", url.split("?")[0].rsplit("/", 1)[-1]
    wget = mots[0] == "wget"
    for i, mot in enumerate(mots[:-1]):
        if mot in ("-P", "--directory-prefix") and wget:
            dossier = mots[i + 1]
        elif mot == ("-O" if wget else "-o") or mot in ("--output", "--output-document"):
            nom = mots[i + 1]
    chemin = nom if "/" in nom else f"{dossier.rstrip('/')}/{nom}" if dossier else nom
    chemin = chemin.removeprefix("./")
    if not DONNEES.search(chemin) or not _interne(chemin):
        return None
    return dict(url=url, chemin=chemin)


# --------------------------------------------------------------------------- interface


def exemples(texte: str, entree: dict) -> list[list[str]]:
    """Arguments des commandes de la page qui lancent cette entrée."""
    fichier = Path(entree.get("fichier") or "")
    module = ".".join(fichier.with_suffix("").parts if fichier.name else ()).removesuffix(".__main__").removeprefix("src.")
    resultat = []
    for titre, mots in commandes(texte):
        arguments = None
        if re.fullmatch(r"python[\d.]*|py", mots[0]) or mots[:2] == ["uv", "run"]:
            reste = mots[2:] if mots[0] == "uv" else mots[1:]
            if reste[:1] and re.fullmatch(r"python[\d.]*", reste[0]):
                reste = reste[1:]
            if reste[:1] == ["-m"] and len(reste) > 1 and module and reste[1] == module:
                arguments = reste[2:]
            elif reste and fichier.name and reste[0].removeprefix("./") in (fichier.as_posix(), fichier.name):
                arguments = reste[1:]
        if arguments is None and mots[0].removeprefix("./") in {entree["titre"], fichier.name} - {""}:
            arguments = mots[1:]
        if arguments is None or any(a in ("|", ">", ">>", "<", "-h", "--help", "--version", "-U", "--update") for a in arguments):
            continue
        if arguments and not re.search(r"[\[\]]", " ".join(arguments)) and arguments not in resultat:
            resultat.append(arguments)
    return resultat[:8]


def _champs(formulaire: dict) -> tuple[dict, list[dict]]:
    options = {}
    for c in formulaire["champs"]:
        for d in [c["drapeau"], c.get("drapeau_non"), *c.get("drapeaux", [])]:
            if d:
                options[d] = c
    return options, [c for c in formulaire["champs"] if not c["drapeau"]]


def valeurs_depuis_arguments(formulaire: dict, arguments: list[str]) -> dict | None:
    """Remplit le formulaire d'après une commande. None si elle n'est pas comprise entièrement."""
    options, positions = _champs(formulaire)
    sous = {s["nom"]: s for s in formulaire["sous"]}
    valeurs: dict = {"champs": {}}
    libres: list[str] = []
    i = 0
    while i < len(arguments):
        mot = arguments[i]
        i += 1
        if mot in sous:
            interieur = valeurs_depuis_arguments(sous[mot], arguments[i:])
            if interieur is None:
                return None
            valeurs.update(sous=mot, sous_valeurs=interieur)
            break
        nom, egal, valeur = mot.partition("=") if mot.startswith("--") else (mot, "", "")
        if nom.startswith("-") and not re.fullmatch(r"-\d+(\.\d+)?", nom):
            c = options.get(nom)
            if c is None:
                return None
            if c["genre"] == "bascule" and c.get("ecrit_valeur"):
                valeur, i = (valeur, i) if egal else (arguments[i] if i < len(arguments) else "", i + 1)
                valeurs["champs"][c["cle"]] = valeur.lower() in ("true", "1", "yes")
                continue
            if c["genre"] == "bascule":
                valeurs["champs"][c["cle"]] = not (nom == c.get("drapeau_non") or c.get("inverse"))
                continue
            if c.get("compteur"):
                valeurs["champs"][c["cle"]] = int(valeurs["champs"].get(c["cle"], 0)) + 1
                continue
            morceaux = [valeur] if egal else []
            while not egal and i < len(arguments) and (not morceaux or c["multiple"]):
                if arguments[i].startswith("--") or arguments[i] in options:
                    break
                morceaux.append(arguments[i])
                i += 1
            if not morceaux:
                return None
            avant = valeurs["champs"].get(c["cle"])
            valeurs["champs"][c["cle"]] = "\n".join(([avant] if avant and c.get("repete") else []) + morceaux)
        else:
            libres.append(mot)
    for rang, c in enumerate(positions):
        if not libres:
            break
        restants = len([p for p in positions[rang + 1:] if p["requis"]])
        prendre = max(1, len(libres) - restants) if c["multiple"] else 1
        valeurs["champs"][c["cle"]] = "\n".join(libres[:prendre])
        libres = libres[prendre:]
    return None if libres else valeurs


def _mettre_en_vedette(formulaire: dict, valeurs: dict) -> None:
    for c in formulaire["champs"]:
        if c["cle"] in valeurs["champs"]:
            c["vedette"] = True
    for s in formulaire["sous"]:
        if s["nom"] == valeurs.get("sous"):
            s["vedette"] = True
            _mettre_en_vedette(s, valeurs["sous_valeurs"])


def _explications(texte: str) -> dict[str, str]:
    """Descriptions d'options trouvées dans les tableaux et les listes de la page."""
    trouvees: dict[str, str] = {}
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if ligne.startswith("|"):
            cellules = [c.strip() for c in ligne.strip("|").split("|")]
            noms = re.findall(r"--?[A-Za-z][\w-]*", cellules[0])
            aide = max(cellules[1:], key=len, default="")
        else:
            m = re.match(r"[-*+]\s+(?:\*\*)?`?((?:--?[A-Za-z][\w-]*[ ,/|`]*(?:\*\*)?)+)[^:–—]{0,30}?(?:\*\*)?\s*[:–—-]\s+(.+)", ligne)
            noms, aide = (re.findall(r"--?[A-Za-z][\w-]*", m[1]), m[2]) if m else ([], "")
        aide = re.sub(r"\[([^\]]*)\]\([^)]*\)|[*`]|<[^>]+>", r"\1", aide).strip()
        if len(aide) >= 8 and re.search(r"[A-Za-z一-鿿]{3}", aide):
            for nom in noms:
                trouvees.setdefault(nom, aide[:300])
    return trouvees


def _sans_fichiers_fictifs(formulaire: dict, valeurs: dict, dossier: Path) -> None:
    """Retire « path/to/input.png » ou « photo.jpg » : c'est à l'utilisateur de choisir son fichier."""
    for c in formulaire["champs"]:
        valeur = valeurs["champs"].get(c["cle"])
        if isinstance(valeur, str) and c["genre"] in ("fichier", "dossier", "sortie", "texte", "zone"):
            fictif = A_COMPLETER.search(valeur) or (
                c["genre"] == "fichier" or not c["drapeau"]) and re.search(r"\.\w{2,5}$", valeur) \
                and "://" not in valeur and not (dossier / valeur.splitlines()[0]).exists()
            if fictif:
                c.setdefault("modele", valeur.splitlines()[0])  # son extension dit ce que le programme attend
                del valeurs["champs"][c["cle"]]
                continue
        if valeur not in (None, "", True, False) and str(valeur) not in c.get("exemples", []):
            c.setdefault("exemples", []).append(str(valeur))
    for s in formulaire["sous"]:
        if s["nom"] == valeurs.get("sous"):
            _sans_fichiers_fictifs(s, valeurs["sous_valeurs"], dossier)


def adapter(entree: dict, texte: str, dossier: Path) -> None:
    """Adapte le formulaire d'une entrée à ce que raconte la page GitHub."""
    formulaire = entree.get("formulaire")
    if not formulaire:
        return
    explications = _explications(texte)

    def completer(f: dict) -> None:
        for c in f["champs"]:
            if not c["aide"]:
                c["aide"] = next((explications[d] for d in [c["drapeau"], *c.get("drapeaux", [])]
                                  if d in explications), "")
        for s in f["sous"]:
            completer(s)

    completer(formulaire)
    entree["exemples"] = []
    for arguments in exemples(texte, entree):
        valeurs = valeurs_depuis_arguments(formulaire, arguments)
        if not valeurs:
            continue
        _mettre_en_vedette(formulaire, valeurs)
        _sans_fichiers_fictifs(formulaire, valeurs, dossier)
        if (valeurs["champs"] or valeurs.get("sous")) and all(e["valeurs"] != valeurs for e in entree["exemples"]):
            entree["exemples"].append(dict(titre=" ".join(arguments), valeurs=valeurs))


def apercu(texte: str, racine: Path) -> str:
    """Première vraie image de la page : capture d'écran ou démonstration, pas un badge ni un logo."""
    motif = r"!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img[^>]+src=[\"']([^\"']+)"
    for m in re.finditer(motif, texte):
        source = (m[1] or m[2]).split("?raw")[0]
        if re.search(r"badge|shields\.io|logo|icon|banner|star-history|contrib|sponsor|trendshift|\.svg|"
                     r"matrix|install|architect|approach|diagram|pipeline|overview|framework|workflow|wechat|qrcode|buymeacoffee|bmc-|button|favicon|ko-fi|colab|vercel\.(com|app)|discord", source, re.I):
            continue
        if source.startswith("https://"):
            source = re.sub(r"^https://github\.com/([^/]+/[^/]+)/(?:blob|raw)/", r"https://raw.githubusercontent.com/\1/", source)
            if re.search(r"\.(png|jpe?g|gif|webp)($|\?)|user-attachments|user-images", source, re.I):
                return source
        elif _interne(source) and (racine / source).is_file() and re.search(r"\.(png|jpe?g|gif|webp)$", source, re.I):
            return Path(source).as_posix()
    return ""


def apercu_distant(texte: str, depot_: str) -> str:
    """Comme apercu(), pour un dépôt pas encore téléchargé."""
    absolu = re.sub(r"(!\[[^\]]*\]\(\s*<?|<img[^>]+src=[\"'])(?!https?:)\.?/?([^)\s>\"']+)",
                    rf"\g<1>https://raw.githubusercontent.com/{depot_}/HEAD/\2", texte)
    return apercu(absolu, Path("/inexistant"))


# Services en ligne où il faut s'inscrire -> les bibliothèques qui les appellent.
# OpenAI et ses semblables n'y sont pas : l'IA locale les remplace.
SERVICES = {
    "HikerAPI": ("hikerapi",), "SerpAPI": ("serpapi", "google-search-results"), "Apify": ("apify-client",), "RapidAPI": (),
    "ScraperAPI": ("scraperapi-sdk",), "ScrapingBee": ("scrapingbee",), "Bright Data": ("brightdata-sdk",), "Zyte": ("zyte-api",),
    "ScrapeCreators": (), "EnsembleData": ("ensembledata",), "Lamatok": ("lamatok",), "TikAPI": ("tikapi",),
    "Shodan": ("shodan",), "Hunter.io": ("pyhunter",), "VirusTotal": ("vt-py",), "HaveIBeenPwned": (), "Pipl": ("piplapis-python",),
    "ElevenLabs": ("elevenlabs",), "Replicate": ("replicate",), "fal.ai": ("fal-client",), "AssemblyAI": ("assemblyai",),
    "Deepgram": ("deepgram-sdk",), "Stability AI": ("stability-sdk",), "Runway": ("runwayml",), "Twilio": ("twilio",),
    "SendGrid": ("sendgrid",), "Pinecone": ("pinecone", "pinecone-client"), "Tavily": ("tavily-python",), "Firecrawl": ("firecrawl-py",),
    "Alpha Vantage": ("alpha-vantage",), "Binance": ("python-binance",), "Alpaca": ("alpaca-py",), "OpenWeatherMap": ("pyowm",),
    "TMDB": ("tmdbsimple", "tmdbv3api"), "Genius": ("lyricsgenius",), "Last.fm": ("pylast",),
}
# Même travail sans clé ni compte : (de quoi parle le projet, dépôt conseillé ou mots à chercher)
RESEAUX = (r"instagram|tik ?tok|twitter|facebook|linkedin|snapchat|reddit|telegram|discord|pinterest|twitch|youtube|threads|bluesky|"
           r"mastodon|vk\b|onlyfans|social (?:media|networks?)")
GRATUITS = [
    (rf"(?=.*(?:{RESEAUX}))(?=.*(?:osint|usernames?|profiles?|followers?|accounts?|investigat|intelligence|spy))", "soxoj/maigret"),
    (r"osint|investigat", "soxoj/maigret"),
    (r"text[- ]to[- ]speech|\btts\b|voice", "text to speech local"),
    (r"transcri|speech[- ]to[- ]text|subtitle", "speech to text local"),
    (r"text[- ]to[- ]image|image generat|stable diffusion", "text to image local"),
    (rf"(?=.*(?:{RESEAUX}|videos?))(?=.*download)", "yt-dlp/yt-dlp"),
]
CLE = re.compile(r"\b(?:(?:\w*api|access|secret)[ _-]?(?:keys?|tokens?)|tokens?|credentials)\b", re.I)
FACULTATIF = re.compile(r"\b(?:optional(?:ly)?|facultati\w+|not (?:required|needed|necessary)|no (?:api )?keys?|without|free of|if you (?:want|wish|prefer)|"
                        r"n(?:o|'t|ot) (?:need|require)|alternatively|or use|instead of)\b", re.I)
EXIGE = re.compile(r"\b(?:you(?:'ll| will| must)? (?:need|have) (?:to (?:have|get|create|obtain) )?(?:an?|your(?: own)?)\b[^.\n]{0,40}\b(?:api key|api token|access token)"
                   r"|(?:api key|api token)s?\b[^.\n]{0,30}\b(?:is|are) required|requires? (?:an?|your(?: own)?)\b[^.\n]{0,30}\b(?:api key|api token))", re.I)
IA = re.compile(r"\b(?:openai|anthropic|claude|gemini|gpt|llm|groq|mistral|deepseek|openrouter|ollama)\b", re.I)


def paquets_declares(projet: Path) -> set[str]:
    """Les bibliothèques demandées par le projet."""
    fichiers = [f for motif in ("requirements*.txt", "*/requirements*.txt", "pyproject.toml", "setup.py", "Pipfile") for f in sorted(projet.glob(motif))[:5]]
    return paquets_cites("\n".join(lire_texte(f, 200_000) for f in fichiers))


def paquets_cites(texte: str) -> set[str]:
    connus = {p for paquets in SERVICES.values() for p in paquets}
    texte = re.sub(r"(?m)#.*$", "", texte).lower().replace("_", "-")
    return {p for p in connus if re.search(rf"(?m)(?:^|[\"'\s,\[]){re.escape(p)}(?=$|[\"'\s\[<>=~!;,])", texte)}


def compte_exige(page: str, paquets: set[str] = frozenset()) -> str:
    """Le ou les services en ligne sans lesquels le projet ne sert à rien (« SerpAPI et Apify »), sinon ""."""
    page = re.sub(r"\]\([^)\s]*\)", " ", page).replace("[", "").replace("`", "")  # le texte des liens, sans les adresses
    page = re.sub(r"  +", " ", page)
    fermes = [l for l in page.splitlines() if CLE.search(l) and not FACULTATIF.search(l)]
    trouves = []
    for service, bibliotheques in SERVICES.items():
        motif = re.compile(rf"(?<!\w){re.escape(service)}(?!\w)", re.I)
        # Cité avec sa clé, et le projet repose dessus : dans sa présentation, ou dans ses dépendances.
        if (paquets & set(bibliotheques) or motif.search(page[:2500])) and any(motif.search(l) for l in fermes):
            trouves.append(service)
    if trouves:
        return " et ".join([", ".join(trouves[:-1]), trouves[-1]] if len(trouves) > 1 else trouves)
    # Au-delà du début, c'est une option parmi d'autres.
    return "un service en ligne" if any(EXIGE.search(l) and not IA.search(l) and l in page[:6000] for l in fermes) else ""


# Serveurs de données à installer à part (bases.py et milvus.py fournissent PostgreSQL et Milvus) : (nom, son image Docker, la bibliothèque qui s'y connecte)
SERVEURS = [
    ("PostGIS", r"postgis", r"psycopg|asyncpg|pg8000|\"(?:pg|postgres|@prisma/client)\""),
    ("TimescaleDB", r"timescale", r"psycopg|asyncpg|pg8000|\"(?:pg|postgres|@prisma/client)\""),
    ("MySQL", r"mysql|mariadb", r"mysql|mariadb"),
    ("MongoDB", r"mongo", r"pymongo|motor|mongoengine|beanie|mongoose|\"mongodb\""),
    ("Elasticsearch", r"elasticsearch|opensearch", r"elasticsearch|opensearch"),
    ("Neo4j", r"neo4j", r"neo4j|neomodel"),
]


def serveurs_exiges(projet: Path) -> str:
    """Les serveurs de données sans lesquels le projet ne démarre pas (« MySQL et MongoDB »), sinon ""."""
    def lire(*motifs):
        return "\n".join(lire_texte(f, 200_000) for m in motifs for d in ("", "*/") for f in sorted(projet.glob(d + m))[:5]).lower()

    images = "\n".join(re.findall(r"(?m)^\s*image:\s*(\S+)", lire("docker-compose*.y*ml", "compose*.y*ml")))
    if not images:
        return ""
    paquets = re.sub(r"(?m)^\s*#.*$", "", lire("requirements*.txt", "pyproject.toml", "package.json", "Pipfile"))
    trouves = [nom for nom, image, paquet in SERVEURS if re.search(image, images) and re.search(paquet, paquets)]
    if not trouves:
        return ""
    if re.search("redis|valkey", images) and "redis" in paquets:  # seul, il est souvent facultatif
        trouves.append("Redis")
    # Avec SQLite, le projet sait aussi se débrouiller sans serveur.
    sources = [f for f in projet.rglob("*") if (f.suffix in (".py", ".js", ".ts", ".md", ".prisma", ".toml") or f.name.startswith(".env"))
               and "node_modules" not in f.parts and f.is_file()][:1500]
    if any(re.search(r"(?<![.\w])\w*sqlite", lire_texte(f, 200_000), re.I) for f in sources):  # pas « .sqlite », une extension
        return ""
    return " et ".join([", ".join(trouves[:-1]), trouves[-1]] if len(trouves) > 1 else trouves)


def equivalent_gratuit(texte: str) -> str:
    """Ce qu'il faut chercher pour faire la même chose sans clé : un dépôt précis, ou des mots, ou ""."""
    texte = " ".join(texte.lower().split())
    return next((conseil for motif, conseil in GRATUITS if re.search(motif, texte)), "")


def fiche_github(depot_: str) -> tuple[str, str]:
    """La phrase « About » de la page GitHub, et la date de la dernière modification (2025-10-28)."""
    from .outils import ErreurJuice, telecharger

    try:
        infos = json.loads(telecharger(f"{os.environ.get('JUICE_GITHUB_API', 'https://api.github.com')}/repos/{depot_}"))
        return str(infos.get("description") or "")[:200], str(infos.get("pushed_at") or "")[:10]
    except (ErreurJuice, ValueError, AttributeError):
        pass
    try:  # l'API est limitée par heure, pas ce flux
        flux = telecharger(f"https://github.com/{depot_}/commits.atom").decode("utf-8", "replace")
        return "", (re.search(r"<updated>(\d{4}-\d\d-\d\d)", flux) or ["", ""])[1]
    except ErreurJuice:
        return "", ""


def depot(texte: str, nom: str) -> str:
    """« auteur/projet » sur GitHub, retrouvé grâce aux liens de la page vers elle-même."""
    notes: dict[str, int] = {}
    for auteur, projet in re.findall(r"github(?:usercontent)?\.com/(?:repos/)?([\w-]+)/([\w.-]+)", texte):
        projet = re.sub(r"(\.git|\.)$", "", projet)
        if normaliser(projet) == normaliser(nom):
            notes[f"{auteur}/{projet}"] = notes.get(f"{auteur}/{projet}", 0) + 1
    return max(notes, key=notes.get) if notes else ""
