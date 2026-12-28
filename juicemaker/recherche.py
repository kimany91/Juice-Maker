"""Cherche sur tout GitHub des programmes prêts à installer, à partir d'une idée en français.

1. Comprendre : « enlever le fond d'une photo » devient « background removal » (dictionnaire de
   thèmes, puis traducteur local pour le reste).
2. Chercher : plusieurs formulations en parallèle (nom, description, sujets du dépôt).
3. Trier : on lit la page de chaque dépôt pour garder les vrais programmes et écarter les listes de
   liens, cours, bibliothèques pour développeurs et applis de téléphone.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import lecture
from .outils import ErreurJuice

API = os.environ.get("JUICE_GITHUB_API", "https://api.github.com")
BRUT = "https://raw.githubusercontent.com"

# (ce que tape l'utilisateur, sans accents) -> (recherche en anglais, sujet GitHub)
THEMES: list[tuple[str, str, str]] = [
    (r"osint|(chercher|trouver|rechercher|retrouver|infos?)\w* .*(pseudos?|profils?|compte)|(pseudos?|profils?)\b.*(reseaux?|instagram|tiktok|twitter|snap|facebook)|reseaux sociaux",
     "username osint social networks", "osint"),
    (r"(enlever|supprimer|retirer|effacer|detourer|detourage)\w* .*(fond|arriere.?plan)|detour(er|age)|sans fond", "background removal", "background-removal"),
    (r"(agrandir|ameliorer|augmenter|qualite|restaurer|flou|defloute)\w* .*(image|photo|video)|upscal|haute resolution", "image upscaler", "upscaling"),
    (r"(generer|generateur|generation|creer|creation|fabriquer|dessiner)\w* .*(image|photo|dessin|illustration)|image.*(ia|intelligence)", "text to image webui", "stable-diffusion"),
    (r"(generer|generateur|creer|creation)\w* .*(video|film|clip)|video.*(ia\b|intelligence)", "text to video generation", "video-generation"),
    (r"(generer|generateur|creer|creation|composer)\w* .*(musique|chanson|son)|musique.*(ia\b|intelligence)", "ai music generation", "music-generation"),
    (r"(changer|echanger|remplacer|swap)\w* .*visage|deepfake", "face swap", "face-swap"),
    (r"(animer|faire parler|animation)\w* .*(photo|visage|portrait|image)|avatar.*parl", "talking head portrait animation", "talking-head"),
    (r"(colori[sz]er|coloriage|couleur)\w* .*(photo|image|film|noir)", "image colorization", "colorization"),
    (r"(retoucher|retouche|editer|editeur|edition|modifier)\w* .*(photo|image)|photoshop", "image editor", "image-editor"),
    (r"(monter|montage|editer|editeur|edition|couper|modifier)\w* .*video", "video editor", "video-editor"),
    (r"(convertir|convertisseur|conversion|changer.*format|transformer)\w* .*(video|audio|mp3|mp4)", "media converter gui", "video-converter"),
    (r"(convertir|convertisseur|conversion)\w* .*(image|photo)", "image converter", "image-converter"),
    (r"(convertir|convertisseur|conversion|transformer)\w* .*(fichier|document|word|pdf|ebook)", "document converter", "converter"),
    (r"(compresser|compression|reduire|alleger)\w* .*(video|image|photo|fichier|pdf)", "compress files images video", "compression"),
    (r"(telecharger|telechargeur|telechargement|recuperer)\w* .*(video|youtube|tiktok|instagram|musique|spotify|mp3)|youtube", "video downloader", "youtube-downloader"),
    (r"(telecharger|telechargeur|telechargement)|torrent", "download manager", "downloader"),
    (r"(separer|isoler|extraire|enlever|supprimer)\w* .*(voix|vocal|instrument|parole)|karaoke|acapella", "vocal remover source separation", "source-separation"),
    (r"(cloner|clonage|imiter|changer|modifier)\w* .*voix|voix.*(clon|ia\b)", "voice cloning", "voice-cloning"),
    (r"(lire|lecture|transformer|convertir|texte)\w* .*(voix|vocal|parole|haute)|synthese vocale|\btts\b", "text to speech", "text-to-speech"),
    (r"transcri|(voix|audio|parole|video)\w* .*(en texte|vers texte|ecrit)|dictee|reconnaissance vocale", "speech to text transcription", "speech-to-text"),
    (r"sous.?titr", "subtitle generator", "subtitles"),
    (r"(enregistrer|enregistreur|capturer|filmer)\w* .*ecran|capture d.?ecran|screenshot", "screen recorder screenshot", "screen-recorder"),
    (r"(lecteur|ecouter|jouer)\w* .*(musique|audio|mp3)", "music player", "music-player"),
    (r"(lecteur|regarder)\w* .*(video|film|serie|iptv)|iptv|streaming", "media player streaming", "media-player"),
    (r"(faire|creer|produire|production)\w* .*(musique|beat|son)|synthetiseur|\bdaw\b", "music production synthesizer", "music-production"),
    (r"(robot|assistant|agent|chat ?bot|chatbot|discuter|parler).*(ia\b|intelligence|local)?|chat ?gpt", "ai chat local llm webui", "chatbot"),
    (r"(coder|programmer|programmation|code).*(ia\b|assistant|intelligence)", "ai coding assistant", "ai-coding"),
    (r"(resumer|resume)\w*", "summarizer ai", "summarization"),
    (r"(tradui|traduct)\w*", "translator app", "translation"),
    (r"(fusionner|combiner|assembler|decouper|modifier|signer|editer)\w* .*pdf|\bpdf\b", "pdf tools editor", "pdf"),
    (r"\bocr\b|(lire|extraire|reconnaitre)\w* .*texte.*(image|photo|scan)", "ocr text recognition", "ocr"),
    (r"(prendre|prise)\w* .*notes?|bloc.?notes?|notes?\b", "note taking app", "note-taking"),
    (r"(liste|gerer|gestion|gestionnaire|organiser)\w* .*(tache|todo|projet)|to.?do", "todo task manager", "task-manager"),
    (r"(gerer|gestion|suivre|suivi)\w* .*(argent|budget|depense|finance|compte)|budget|comptabilite", "personal finance budget", "personal-finance"),
    (r"factur\w*|\bdevis\b", "invoice manager", "invoice"),
    (r"(papiers?|documents?|paperasse|scan)\w*", "document management scan archive", "document-management"),
    (r"mots? de passe", "password manager", "password-manager"),
    (r"(organiser|trier|ranger|renommer|doublon)\w* .*(fichier|photo|dossier)|doublons?", "file organizer duplicate finder", "file-organizer"),
    (r"(galerie|album|gerer|gestion)\w* .*photo", "photo gallery self-hosted", "photo-gallery"),
    (r"(sauvegarde|backup)\w*", "backup tool", "backup"),
    (r"(partager|envoyer|transferer|transfert)\w* .*fichier", "file sharing transfer", "file-sharing"),
    (r"(nettoyer|nettoyage|accelerer|optimiser)\w* .*(pc|ordinateur|windows|disque)|optimis.*windows", "windows optimizer cleaner", "windows-optimization"),
    (r"(surveiller|temperature|monitoring|performance)\w* .*(pc|ordinateur|systeme|processeur)", "system monitor", "system-monitor"),
    (r"(personnaliser|fond d.?ecran|wallpaper)\w*", "wallpaper desktop customization", "wallpaper"),
    (r"(automatiser|automatisation|macro|clic automatique|auto.?click)\w*", "automation macro auto clicker", "automation"),
    (r"(extraire|scraper|scraping|aspirer|recuperer)\w* .*(site|web|donnees)|scrap", "web scraper gui", "web-scraping"),
    (r"(controler|controle|commander)\w* .*(main|geste|doigt)", "hand gesture control", "hand-tracking"),
    (r"(detecter|detection|reconnaitre|reconnaissance)\w* .*(objet|visage|personne)", "object face detection", "object-detection"),
    (r"(modele|modelisation|objet|creer|generer)\w* .*3d|\b3d\b", "3d model generation viewer", "3d"),
    (r"(emulateur|emuler|console retro|retro ?gaming)\w*", "emulator", "emulator"),
    (r"minecraft", "minecraft launcher tool", "minecraft"),
    (r"(jeux?|jouer)\b.*(echec)|echecs", "chess game", "chess"),
    (r"(jeux?|jouer|gaming)\b.*(voiture|course)", "racing game", "racing-game"),
    (r"(jeux?|jouer|gaming)\b.*(multi|ligne|amis)", "multiplayer game", "multiplayer-game"),
    (r"(jeux?|jouer|gaming)\b", "game", "game"),
    (r"(trading|bourse|crypto|bitcoin|action)\w*", "trading bot dashboard", "trading"),
    (r"meteo", "weather app", "weather"),
    (r"(recette|cuisine|repas)\w*", "recipe manager", "recipes"),
    (r"(sport|musculation|fitness|entrainement)\w*", "workout fitness tracker", "fitness"),
    (r"(apprendre|reviser|revision|flashcard|memoriser)\w*", "flashcards learning app", "flashcards"),
    (r"(clavier|taper|dactylo)\w*", "typing trainer", "typing"),
    (r"(bot|robot) .*discord|discord", "discord bot", "discord-bot"),
    (r"(lire|lecteur|gerer|bibliotheque)\w* .*(livre|ebook|manga|bd|comic)|ebook|manga", "ebook manga reader", "ebook-reader"),
    (r"livre audio|audiobook", "audiobook creator", "audiobook"),
    (r"(carte|map|gps|itineraire)\w*", "map viewer", "maps"),
    (r"(dessin|dessiner|peinture|peindre)\w*", "drawing whiteboard app", "drawing"),
    (r"pixel ?art", "pixel art editor", "pixel-art"),
    (r"(schema|diagramme|organigramme|tableau blanc)\w*", "diagram editor whiteboard", "diagram"),
    (r"(tableur|excel|csv|graphique|visualis)\w*", "data visualization spreadsheet", "data-visualization"),
    (r"(generer|generateur|creer)\w* .*(cv|lettre)|\bcv\b", "resume builder", "resume-builder"),
    (r"(generer|creer|lire)\w* .*qr|qr ?code", "qr code generator", "qrcode-generator"),
    (r"(diaporama|presentation|slides?|powerpoint)\w*", "presentation maker ai", "presentation"),
    (r"(calendrier|agenda|planning)\w*", "calendar planner", "calendar"),
    (r"(maison|domotique)\w*", "home automation", "home-automation"),
    (r"(musique|audio|son)\b", "music audio tool", "music"),
    (r"(video|film)s?\b", "video tool", "video"),
    (r"(photo|image)s?\b", "image tool", "image-processing"),
    (r"\bia\b|intelligence artificielle", "ai webui", "ai"),
]

VIDES = set("""je j tu il un une des le la les l de du d a au aux en et ou pour avec sans sur dans par que qui quoi quel
quelle ca cela ce cet cette ces mon ma mes ton ta tes son sa ses veux voudrais cherche trouve trouver besoin faire fait
peut peux permet permette app apps appli application applications logiciel logiciels programme programmes outil outils
truc trucs machin github gratuit gratuite gratuitement facile simple bon bonne meilleur meilleure me moi se s n ne pas
plus tres bien comment quelque chose the a an of for to with and or tool software program my i want""".split())

def _radical(mot: str) -> str:
    return mot[:5]


# Le vocabulaire anglais de la recherche : celui des thèmes, plus les verbes et mots courants.
ANGLAIS = {_radical(m) for _, phrase, sujet in THEMES for m in re.split(r"[ -]", f"{phrase} {sujet}")} | {_radical(m) for m in """
remove add create make generate edit cut convert change swap clone merge split compress resize crop download upload watch
play listen read write learn record capture track manage clean organize sort rename find search share send sync chat talk
speak translate transcribe draw paint design build run monitor control hack scan sign picture pictures photos images videos
movie movies songs song sound voice face faces money expenses bills invoices recipes books password files folder folders
screen keyboard mouse phone website browser desktop local offline free best open source with from into""".split()} - {
    _radical(m) for m in "image video photo audio pdf notes budget format".split()}
# Mots identiques ou presque en français et en anglais : ils ne disent rien de la langue.
COMMUNS = {"image", "images", "video", "videos", "photo", "photos", "audio", "pdf", "notes", "note", "budget", "format", "ai",
           "3d", "ocr", "bot", "chat", "discord", "minecraft", "youtube", "tiktok", "spotify", "instagram", "windows", "torrent",
           "manga", "ebook", "cv", "qr", "code", "streaming", "iptv", "excel", "csv", "karaoke", "crypto", "bitcoin", "tts"}


def en_anglais(mots: list[str]) -> bool:
    """« remove photo background », « music player »… plutôt que « musique » ou « enlever le fond »."""
    parlants = [m for m in mots if m not in COMMUNS]
    return bool(parlants) and sum(_radical(m) in ANGLAIS for m in parlants) * 2 > len(parlants)


def _theme_anglais(mots: list[str]) -> tuple[str, str]:
    """Le thème qui partage le plus de mots avec une recherche en anglais."""
    voulus = {_radical(m) for m in mots}

    def commun(theme):
        propres = {_radical(m) for m in re.split(r"[ -]", f"{theme[1]} {theme[2]}")}
        return len(voulus & propres) / len(voulus) + len(voulus & propres) / len(propres) / 10
    meilleur = max(THEMES, key=commun)
    return (meilleur[1], meilleur[2]) if commun(meilleur) > 0.6 else ("", "")


PAS_UN_PROGRAMME = re.compile(
    r"\b(awesome|curated|list of|collection of|tutorials?|courses?|lessons?|learning path|roadmap|cheat ?sheets?|"
    r"interview|papers?|survey|official implementation|pytorch implementation|dataset|benchmark|boilerplate|"
    r"starter|template|examples?|demo code|snippets|handbook|guide to|book|exercises|homework|my portfolio)\b", re.I)
POUR_DEVELOPPEURS = re.compile(
    r"\b(library|librairie|framework|sdk|api (client|wrapper)|wrapper|bindings?|npm package|python package|module for|"
    r"plugin|extension|middleware|component|react hook|hooks for|gem|crate|toolkit for developers|package for|for android|"
    r"for ios|android library)\b", re.I)
PROGRAMME = re.compile(
    r"\b(gui|web ?ui|app|application|desktop|tool|studio|editor|player|manager|downloader|generator|converter|remover|"
    r"one[- ]click|self[- ]hosted|cli|launcher|viewer|client|dashboard|game|assistant|software|portable|windows|"
    r"command[- ]line|gradio|streamlit|utility|maker|recorder|cross[- ]platform)\b", re.I)
AUTOMATIQUES = {"Python", "JavaScript", "TypeScript", "HTML", "Jupyter Notebook", "Vue", "Svelte", "CSS", "Astro"}
TELEPHONE = {"Kotlin", "Swift", "Dart", "Objective-C"}


# --------------------------------------------------------------------------- comprendre


def simplifier(texte: str) -> str:
    texte = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#.\- ]", " ", texte)).strip()


def depot_direct(texte: str) -> str:
    """« auteur/projet » ou une adresse github.com collée dans la barre."""
    m = re.search(r"github\.com/([\w-]+)/([\w.-]+)", texte) or re.fullmatch(r"\s*([\w-]+)/([\w.-]+)\s*", texte)
    return f"{m[1]}/{m[2].removesuffix('.git')}" if m else ""


FRANCAIS = re.compile(r"\b(le|la|les|un|une|des|du|de|pour|avec|sans|mon|ma|mes|dans|sur|et|en|je|qui|que|est|au|aux|ou)\b")


def comprendre(texte: str, traduire=None) -> dict:
    """Traduit une idée en recherches GitHub : {mots: [...], sujet: "..."}"""
    simple = simplifier(texte)
    utiles = [m for m in simple.split() if m not in VIDES and len(m) > 1]
    if en_anglais(utiles) and not re.search(r"[àâçéèêëîïôûùœ]", texte.lower()):
        proche, sujet = _theme_anglais(utiles)
        formulations = [" ".join(utiles[:6]), *([proche] if proche else [])]
        return dict(formulations=list(dict.fromkeys(formulations)), sujet=sujet or "-".join(utiles[:3]))
    formulations, sujet = [], ""
    for motif, anglais, sujet_theme in THEMES:
        m = re.search(r"\b(?:" + motif + ")", simple)
        if m:
            formulations.append(anglais)
            sujet = sujet_theme
            break
    if formulations:
        # Ce que le thème n'a pas absorbé précise la recherche (un nom propre, une marque…).
        noms = [n for n in re.findall(r"(?<!^)\b[A-Z][\w+.-]{2,}", texte) if simplifier(n) not in f"{formulations[0]} {sujet}"]
        if noms:
            formulations.insert(0, f"{' '.join(noms[:2])} {formulations[0].split()[-1]}")
    francais = bool(FRANCAIS.search(simple)) or texte.lower() != simple and simple.isascii() and bool(re.search(r"[àâçéèêëîïôûùœ]", texte.lower()))
    if (francais or not formulations) and traduire and utiles:
        try:
            traduit = simplifier(traduire(" ".join(utiles) if len(utiles) < 2 else texte))
            mots = [m for m in traduit.split() if m not in VIDES][:5]
            if mots:
                formulations.append(" ".join(mots))
        except ErreurJuice:
            pass
    if not francais and utiles:
        formulations.append(" ".join(utiles[:6]))
    if not formulations:
        formulations = [" ".join(utiles[:6]) or simple]
    return dict(formulations=list(dict.fromkeys(formulations))[:3], sujet=sujet or "-".join(utiles[:3]))


# --------------------------------------------------------------------------- interroger GitHub


class Limite(ErreurJuice):
    def __init__(self, attente: int):
        super().__init__(f"GitHub limite le nombre de recherches. Réessaie dans {attente} s.")
        self.attente = attente


def _api(chemin: str) -> dict:
    requete = urllib.request.Request(API + chemin, headers={
        "User-Agent": "juice-maker", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(requete, timeout=20) as reponse:
            return json.loads(reponse.read())
    except urllib.error.HTTPError as erreur:
        if erreur.code in (403, 429):
            fin = int(erreur.headers.get("x-ratelimit-reset") or 0)
            attente = int(erreur.headers.get("retry-after") or max(5, min(fin - time.time() + 1, 3600) if fin else 60))
            raise Limite(attente) from erreur
        if erreur.code == 422:
            return {"items": []}
        if erreur.code == 404:
            raise ErreurJuice("Ce dépôt n'existe pas, ou il est privé.") from erreur
        raise ErreurJuice(f"GitHub ne répond pas correctement (erreur {erreur.code}).") from erreur
    except (OSError, ValueError) as erreur:
        raise ErreurJuice("Impossible de joindre GitHub. Vérifie ta connexion internet.") from erreur


def _chercher(q: str, tri: str, page: int) -> list[dict]:
    parametres = dict(q=q, per_page=40, page=page)
    if tri:
        parametres.update(sort=tri, order="desc")
    return _api("/search/repositories?" + urllib.parse.urlencode(parametres)).get("items") or []


def _brut(chemin: str) -> str:
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{BRUT}/{chemin}", headers={"User-Agent": "juice-maker"}), timeout=8) as reponse:
            return reponse.read(300_000).decode("utf-8", "replace")
    except OSError:
        return ""


def lire_readme(depot: str) -> str:
    for nom in ("README.md", "readme.md", "README.rst"):
        try:
            requete = urllib.request.Request(f"{BRUT}/{depot}/HEAD/{nom}", headers={"User-Agent": "juice-maker"})
            with urllib.request.urlopen(requete, timeout=8) as reponse:
                return reponse.read(300_000).decode("utf-8", "replace")
        except OSError:
            continue
    return ""


# --------------------------------------------------------------------------- trier


def _nu(texte: str) -> str:
    return re.sub(r"[^a-z0-9]", "", simplifier(texte))


def _note(d: dict, mots: set[str], rang: int) -> float:
    texte = " ".join([d["name"].replace("-", " ").replace("_", " "), d.get("description") or "", " ".join(d.get("topics") or [])])
    presents = {m for m in mots if re.search(rf"\b{re.escape(m[:-1] if m.endswith('s') else m)}", texte, re.I)}
    note = 34 * len(presents) / max(1, len(mots)) + 9 * math.log10(1 + d["stargazers_count"]) - rang * 0.25
    note += 10 if PROGRAMME.search(texte) else 0
    note -= 45 if PAS_UN_PROGRAMME.search(texte) else 0
    note -= 18 if POUR_DEVELOPPEURS.search(texte) else 0
    note -= 20 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff]{4}", texte) else 0  # illisible ici
    langue = d.get("language")
    note += 14 if langue in AUTOMATIQUES else -40 if langue in TELEPHONE else -30 if langue is None else -4
    try:
        age = (time.time() - time.mktime(time.strptime(d["pushed_at"][:10], "%Y-%m-%d"))) / 31_536_000
        note -= min(15, 4 * max(0, age - 1))
    except (ValueError, TypeError):
        pass
    return note


def _fiche(d: dict) -> dict:
    langue = d.get("language") or ""
    return dict(
        depot=d["full_name"], nom=d["name"], auteur=d["owner"]["login"], avatar=d["owner"].get("avatar_url", ""),
        description=d.get("description") or "", etoiles=d["stargazers_count"], langage=langue,
        maj=(d.get("pushed_at") or "")[:10], taille=d.get("size", 0), apercu="", compte="",
        installation="auto" if langue in AUTOMATIQUES else "version")


def _lire_page(fiche: dict) -> float:
    """Complète la fiche avec la page du dépôt et renvoie un bonus : est-ce un vrai programme ?"""
    texte = lire_readme(fiche["depot"])
    if not texte:
        return -8
    image = lecture.apercu_distant(texte, fiche["depot"])
    fiche["apercu"] = image
    if not fiche["description"]:
        from .analyse import description_du_readme

        fiche["description"] = description_du_readme(texte)
    fiche["compte"] = lecture.compte_exige(texte, lecture.paquets_cites(_brut(f"{fiche['depot']}/HEAD/requirements.txt")) if fiche["langage"] == "Python" else set())
    fiche["gratuit"] = lecture.equivalent_gratuit(f"{fiche['nom']} {fiche['description']} {texte[:3000]}") if fiche["compte"] else ""
    bonus = (6 if image else 0) - (45 if fiche["compte"] else 0)  # rien à configurer : les autres d'abord
    commandes = [mots for _, mots in lecture.commandes(texte)]
    lance = any(re.fullmatch(r"python[\d.]*|streamlit|npm|pnpm|yarn|node|npx|uvx?|bun", m[0]) and len(m) > 1
                and not (m[1:2] == ["install"]) and m[1:3] != ["-m", "venv"] for m in commandes)
    versions = bool(re.search(r"/releases|download (the )?latest|\.exe\b|portable", texte, re.I))
    bonus += 14 if lance else 0
    bonus += 8 if versions else 0
    if fiche["installation"] == "version" and not versions:
        bonus -= 25
    if not lance and not versions and re.search(r"^\s*(import|from) \w+", texte, re.M):
        bonus -= 12  # seulement des exemples de code : une bibliothèque
    if len(re.findall(r"^\s*[-*] \[", texte, re.M)) > 60 and not lance:
        bonus -= 40  # une liste de liens
    return bonus


class Recherche:
    def __init__(self):
        self.cache: dict[tuple, tuple[float, dict]] = {}
        self.verrou = threading.Lock()

    def chercher(self, texte: str, tri: str = "", page: int = 1, traduire=None) -> dict:
        texte = texte.strip()[:200]
        cle = (texte.lower(), tri, page)
        with self.verrou:
            if cle in self.cache and time.time() - self.cache[cle][0] < 900:
                return self.cache[cle][1]
        depot = depot_direct(texte)
        if depot:
            fiche = _fiche(_api(f"/repos/{depot}"))
            _lire_page(fiche)
            resultat = dict(resultats=[fiche], compris=depot, suite=False)
        else:
            resultat = self._par_theme(texte, tri, page, traduire)
        with self.verrou:
            self.cache[cle] = (time.time(), resultat)
            if len(self.cache) > 200:
                del self.cache[min(self.cache, key=lambda c: self.cache[c][0])]
        return resultat

    def _par_theme(self, texte: str, tri: str, page: int, traduire) -> dict:
        sens = comprendre(texte, traduire)
        filtre = " archived:false stars:>=5"
        requetes = [f"{f} in:name,description,topics{filtre}" for f in sens["formulations"]]
        if sens["sujet"] and re.fullmatch(r"[a-z0-9-]+", sens["sujet"]):
            requetes.append(f"topic:{sens['sujet']}{filtre}")
        tri_api = {"etoiles": "stars", "recents": "updated"}.get(tri, "")

        def une(requete):
            try:
                return _chercher(requete, tri_api or ("stars" if requete.startswith("topic:") else ""), page)
            except Limite as limite:
                return limite

        with ThreadPoolExecutor(4) as groupe:
            listes = list(groupe.map(une, requetes))
        if all(isinstance(liste, Limite) for liste in listes):
            raise listes[0]
        listes = [[] if isinstance(liste, Limite) else liste for liste in listes]
        if page == 1 and sum(map(len, listes)) < 5:
            # Trop précis : on élargit avec les deux mots les plus importants, README compris.
            mots = sens["formulations"][0].split()
            listes.append(_chercher(f"{' '.join(mots[:2])} in:name,description,readme{filtre}", tri_api, 1))

        mots = {m for f in sens["formulations"] for m in f.split() if len(m) > 2 and m not in ("app", "tool", "gui", "webui")}
        depots: dict[str, tuple[float, dict]] = {}
        for liste in listes:
            for rang, d in enumerate(liste):
                note = _note(d, mots, rang)
                if _nu(d["name"]) == _nu(texte):
                    note += 30  # il a tapé le nom exact du projet
                if d["full_name"] not in depots or depots[d["full_name"]][0] < note:
                    depots[d["full_name"]] = (note, d)
        tries = sorted(depots.values(), key=lambda n: -n[0])[:30]
        fiches = [(note, _fiche(d)) for note, d in tries]
        with ThreadPoolExecutor(12) as groupe:
            bonus = list(groupe.map(lambda n: _lire_page(n[1]), fiches))
        notes = [(note + b, fiche) for (note, fiche), b in zip(fiches, bonus)]
        bons = [n for n in notes if n[0] > 18] or notes[:8]
        ordre = {"etoiles": lambda n: -n[1]["etoiles"], "recents": lambda n: n[1]["maj"]}.get(tri, lambda n: -n[0])
        bons.sort(key=ordre, reverse=tri == "recents")
        return dict(resultats=[f for _, f in bons], compris=sens["formulations"][0],
                    suite=any(len(liste) >= 40 for liste in listes) and page < 5)


recherche = Recherche()
