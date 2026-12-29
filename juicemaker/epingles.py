"""Les grands projets GitHub épinglés sur l'accueil.

« Sur mesure » : Juice Maker a dessiné leur interface (dossier soignees/) et installe le projet officiel derrière.
Les autres ont déjà la leur : on prend la version prête que leurs auteurs publient.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import outils
from .installation import App, decrire, identifiant
from .outils import APPS, ErreurJuice

SOURCE, WEB = Path(__file__).with_name("soignees"), Path(__file__).with_name("web")

EPINGLES = [
    dict(cle="ytdlp", nom="yt-dlp", depot="yt-dlp/yt-dlp", couleur=1, phrase="Télécharge vidéos et musiques de YouTube, TikTok, Instagram…",
         paquets=["yt-dlp[default,curl-cffi]"], node=True),
    dict(cle="gallerydl", nom="gallery-dl", depot="mikf/gallery-dl", couleur=6, phrase="Récupère toutes les images d'un album ou d'un profil", paquets=["gallery-dl"]),
    dict(cle="whisper", nom="Whisper", depot="SYSTRAN/faster-whisper", autres=["openai/whisper"], couleur=3, phrase="Écrit et sous-titre ce qui est dit dans une vidéo",
         paquets=["faster-whisper"]),
    # numba, utilisé par rembg, appelle des fonctions retirées de numpy 2.4.
    dict(cle="rembg", nom="rembg", depot="danielgatis/rembg", couleur=5, phrase="Enlève le fond de tes photos", paquets=["rembg[cpu]", "numpy<2.4"]),
    dict(cle="demucs", nom="Demucs", depot="adefossez/demucs", autres=["facebookresearch/demucs"], couleur=0, phrase="Sépare la voix et la musique d'une chanson", paquets=["demucs>=4.1", "numpy"]),
    dict(cle="edgetts", nom="Edge TTS", depot="rany2/edge-tts", couleur=7, phrase="Lit ton texte avec une voix naturelle", paquets=["edge-tts"]),
    dict(cle="markitdown", nom="MarkItDown", depot="microsoft/markitdown", couleur=2, phrase="Sort le texte d'un PDF, d'un Word, d'un Excel…",
         paquets=["markitdown[pdf,docx,pptx,xlsx,xls,outlook]"]),
    # « etoiles » : les apps les plus étoilées de GitHub, en milliers (décembre 2026).
    dict(cle="vscode", nom="VS Code", depot="microsoft/vscode", couleur=3, etoiles=194, phrase="Écris du code et lis n'importe quel fichier",
         version="https://update.code.visualstudio.com/api/update/win32-{arch}-archive/stable/latest"),
    dict(cle="scrcpy", nom="scrcpy", depot="Genymobile/scrcpy", couleur=5, etoiles=159, phrase="Affiche et contrôle ton téléphone Android sur ton PC", programme="scrcpy"),
    dict(cle="rustdesk", nom="RustDesk", depot="rustdesk/rustdesk", couleur=0, etoiles=138, phrase="Prends la main sur un autre PC à distance"),
    dict(cle="voicestudio", nom="VoiceStudio", depot="debpalash/VoiceStudio", couleur=1, etoiles=137, phrase="Crée des voix et double des vidéos, sur ton PC"),
    dict(cle="godot", nom="Godot", depot="godotengine/godot", couleur=7, etoiles=123, phrase="Crée tes propres jeux vidéo en 2D ou en 3D"),
    dict(cle="stirlingpdf", nom="Stirling PDF", depot="Stirling-Tools/Stirling-PDF", couleur=2, etoiles=100, phrase="Modifie, fusionne et signe tes PDF"),
    dict(cle="worldmonitor", nom="World Monitor", depot="koala73/worldmonitor", couleur=4, etoiles=96, phrase="L'actualité du monde en direct sur une carte"),
    dict(cle="photocraft", nom="PhotoCraft", depot="storytold/photocraft", couleur=6, etoiles=86, phrase="Retouche tes photos comme dans Photoshop"),
    dict(cle="affine", nom="AFFiNE", depot="toeverything/AFFiNE", couleur=3, etoiles=83, phrase="Notes, tableaux blancs et projets au même endroit"),
    dict(cle="appflowy", nom="AppFlowy", depot="AppFlowy-IO/AppFlowy", couleur=5, etoiles=81, phrase="Organise tes tâches et tes pages, comme Notion"),
    # « page » : pas de logiciel publié, le projet s'installe et s'affiche dans Juice Maker.
    dict(cle="godseye", nom="God's Eye View", depot="bilawalsidhu/gods-eye-view", couleur=2, epatant=True, page=True, phrase="Le globe en 3D avec les vrais avions et satellites en direct",
         env=dict(PUPPETEER_SKIP_DOWNLOAD="1")),
    dict(cle="fluid", nom="Fluid Simulation", depot="PavelDoGreat/WebGL-Fluid-Simulation", couleur=6, epatant=True, page=True, phrase="Des fumées de couleur à remuer avec la souris"),
    dict(cle="arnis", nom="Arnis", depot="louis-e/arnis", couleur=4, epatant=True, phrase="Recrée ta ville dans Minecraft"),
    dict(cle="enginesim", nom="Engine Simulator", depot="ange-yaghi/engine-sim", couleur=0, epatant=True, phrase="Démarre un moteur et écoute-le monter en régime"),
    dict(cle="powdertoy", nom="The Powder Toy", depot="The-Powder-Toy/The-Powder-Toy", couleur=1, epatant=True, phrase="Mélange sable, feu et explosifs, et regarde"),
    dict(cle="rapidraw", nom="RapidRAW", depot="CyberTimon/RapidRAW", couleur=7, epatant=True, phrase="Développe tes photos comme un pro"),
    dict(cle="jan", nom="Jan", depot="janhq/jan", couleur=3, epatant=True, phrase="Discute avec une IA sur ton PC, sans internet ni clé"),
    dict(cle="freecad", nom="FreeCAD", depot="FreeCAD/FreeCAD", couleur=0, epatant=True, phrase="Dessine des objets en 3D à imprimer ou à fabriquer"),
    dict(cle="gdevelop", nom="GDevelop", depot="4ian/GDevelop", couleur=5, epatant=True, phrase="Crée un jeu sans écrire de code"),
    dict(cle="bongocat", nom="BongoCat", depot="ayangweb/BongoCat", couleur=6, epatant=True, phrase="Un chat sur ton écran qui tape en même temps que toi"),
    dict(cle="upscayl", nom="Upscayl", depot="upscayl/upscayl", couleur=3, phrase="Agrandit tes photos sans les rendre floues"),
    dict(cle="obs", nom="OBS Studio", depot="obsproject/obs-studio", couleur=6, phrase="Filme ton écran et diffuse en direct"),
    dict(cle="shotcut", nom="Shotcut", depot="mltframework/shotcut", couleur=5, phrase="Monte tes vidéos"),
    dict(cle="losslesscut", nom="LosslessCut", depot="mifi/lossless-cut", couleur=1, phrase="Coupe une vidéo en un instant, sans perte"),
    dict(cle="handbrake", nom="HandBrake", depot="HandBrake/HandBrake", couleur=0, phrase="Allège et convertit tes vidéos"),
    dict(cle="audacity", nom="Audacity", depot="audacity/audacity", couleur=4, phrase="Enregistre et retouche le son"),
    dict(cle="sharex", nom="ShareX", depot="ShareX/ShareX", couleur=2, phrase="Captures d'écran et GIF"),
    dict(cle="localsend", nom="LocalSend", depot="localsend/localsend", couleur=5, phrase="Envoie des fichiers entre ton PC et ton téléphone"),
    dict(cle="joplin", nom="Joplin", depot="laurent22/joplin", couleur=3, phrase="Range tes notes et tes listes"),
    dict(cle="drawio", nom="draw.io", depot="jgraph/drawio-desktop", couleur=0, phrase="Dessine des schémas et des plans"),
    dict(cle="keepassxc", nom="KeePassXC", depot="keepassxreboot/keepassxc", couleur=2, phrase="Garde tes mots de passe en sécurité"),
    dict(cle="openhuman", nom="OpenHuman", depot="tinyhumansai/openhuman", couleur=1, phrase="Un assistant IA qui agit sur ton PC (compte demandé)"),
    dict(cle="notepadpp", nom="Notepad++", depot="notepad-plus-plus/notepad-plus-plus", couleur=4, phrase="Un bloc-notes bien plus puissant"),
]
# Ce que Windows peut ouvrir d'un clic. Tout le reste est seulement montré dans son dossier : rien ne s'exécute par surprise.
SUFFIXES_OUVRABLES = set(".mp4 .webm .mkv .mov .m4v .avi .flv .ts .wmv .mpg .mpeg .3gp .mp3 .m4a .opus .ogg .oga .wav .flac .aac .weba .wma "
                         ".jpg .jpeg .png .webp .gif .bmp .avif .jfif .txt .md .srt .vtt .csv .log".split())


def trouver(depot: str) -> dict | None:
    depot = depot.lower()
    return next((e for e in EPINGLES if depot in [d.lower() for d in (e["depot"], *e.get("autres", []))]), None)


def recette(app: App) -> dict | None:
    return next((e for e in EPINGLES if e["cle"] == app.infos.get("sur_mesure")), None)


def liste() -> list[dict]:
    return [dict(cle=e["cle"], nom=e["nom"], depot=e["depot"], phrase=e["phrase"], couleur=e["couleur"], sur_mesure="paquets" in e, etoiles=e.get("etoiles", 0),
                 groupe="mesure" if "paquets" in e else "etoiles" if e.get("etoiles") else "epatant" if e.get("epatant") else "autres") for e in EPINGLES]


def racine_fichiers() -> Path:
    """Hors du dossier des apps : supprimer une app ne supprime pas ce qu'elle a produit."""
    return outils.RACINE / "mes-fichiers" if os.environ.get("JUICE_RACINE") or not outils.INSTALLE else Path.home() / "Juice Maker"


def bibliotheque(app: App) -> Path:
    return racine_fichiers() / re.sub(r'[<>:"/\\|?*]', " ", recette(app)["nom"])


def variables(app: App) -> dict[str, str]:
    r = recette(app)
    if not r:
        return {}
    env = dict(JUICE_BIBLIOTHEQUE=str(bibliotheque(app)), JUICE_ATELIER=str(app.dossier / "atelier"), JUICE_COULEUR=str(app.infos["couleur"]))
    if r.get("node"):
        env["JUICE_NODE"] = str(outils.node()[0])
    return env


def installer_fichiers(r: dict, projet: Path) -> bool:
    """Met à jour l'interface. Renvoie True si les dépendances ont changé."""
    projet.mkdir(parents=True, exist_ok=True)
    demandes = "\n".join(r["paquets"]) + "\n"
    ancien = projet / "requirements.txt"
    change = not ancien.exists() or ancien.read_text(encoding="utf-8") != demandes
    for nom in ("atelier.py", "page.html", "atelier.css", "atelier.js", f"outil_{r['cle']}.py"):
        shutil.copyfile(SOURCE / nom, projet / nom)
    shutil.copyfile(WEB / "polices/bricolage.woff2", projet / "bricolage.woff2")
    shutil.copyfile(WEB / f"emblemes/{r['cle']}.svg", projet / "icone.svg")
    ancien.write_text(demandes, encoding="utf-8")
    return change


def creer(r: dict, dossier: Path | None = None, couleur: int | None = None) -> App:
    dossier = dossier or APPS / identifiant(r["nom"])
    projet = dossier / "projet"
    projet.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WEB / f"emblemes/{r['cle']}.svg", projet / "icone.svg")
    if "paquets" in r:
        installer_fichiers(r, projet)
    infos = decrire(projet, r["nom"], r["depot"])
    if "paquets" in r:
        infos.update(
            sur_mesure=r["cle"],
            composants=[dict(type="python", dossier=".", python="3.12", imports=[], ffmpeg=True, fichiers=["requirements.txt"], paquets=[], installable=False)],
            entrees=[dict(id="atelier", titre=r["nom"], fichier="atelier.py", genre="web", cadre="Sur mesure", score=100, composant=0, formulaire=None,
                          commande=["{python}", "atelier.py", f"outil_{r['cle']}"])])
    else:  # « de_bureau » : l'installation ira chercher la version publiée par l'auteur
        infos.update(composants=[], entrees=[], de_bureau=True, **{k: r[k] for k in ("version", "programme") if k in r})
    app = App(dossier, dict(infos, nom=r["nom"], description=r["phrase"] + ".", depot=r["depot"], epingle=True, icone="icone.svg", avertissements=[], compte="", manque="", env=[],
                            francais=False, date="", etat="installation", erreur="", reglages={}, valeurs={}, couleur=r["couleur"] if couleur is None else couleur, creee=time.time()))
    app.enregistrer()
    return app


def habiller(r: dict, app: App) -> None:
    """Un projet « page » vient d'être déballé : son nom, son emblème et ses réglages."""
    shutil.copyfile(WEB / f"emblemes/{r['cle']}.svg", app.projet / "juice-icone.svg")
    app.infos.update(nom=r["nom"], description=r["phrase"] + ".", epingle=True, icone="juice-icone.svg", couleur=r["couleur"], auto={**app.infos.get("auto", {}), **r.get("env", {})})
    app.enregistrer()


def convertir(ancienne: App, r: dict) -> App:
    """L'app installée avant que son interface n'existe : même place, même nom. L'ancien projet et ses téléchargements restent."""
    if ancienne.projet.exists():
        garde = ancienne.dossier / "ancien-projet"
        numero = 2
        while garde.exists():
            garde, numero = ancienne.dossier / f"ancien-projet-{numero}", numero + 1
        try:
            ancienne.projet.rename(garde)
        except OSError as erreur:
            raise ErreurJuice("Un fichier de l'app est encore utilisé. Ferme-la puis réessaie.") from erreur
        app = creer(r, ancienne.dossier, ancienne.infos["couleur"])
        app.infos["creee"] = ancienne.infos.get("creee", 0)
        app.enregistrer()
        medias = [f for f in garde.iterdir() if f.is_file() and f.suffix.lower() in SUFFIXES_OUVRABLES - set(".txt .md .srt .vtt .csv .log .png .gif .jpg".split())]
        if medias:
            cible = bibliotheque(app) / "Anciens téléchargements"
            cible.mkdir(parents=True, exist_ok=True)
            for f in medias:
                if not (cible / f.name).exists():
                    shutil.move(f, cible / f.name)
        return app
    return creer(r, ancienne.dossier, ancienne.infos["couleur"])


def ouvrir(app: App, relatif: str, montrer: bool) -> None:
    """Ouvre un fichier de la bibliothèque avec Windows, ou le montre dans son dossier."""
    if not app.infos.get("sur_mesure"):
        raise ErreurJuice("Cette app n'a pas de bibliothèque.")
    racine = bibliotheque(app).resolve()
    racine.mkdir(parents=True, exist_ok=True)
    chemin = (racine / relatif.strip("/\\")).resolve()
    if chemin != racine and racine not in chemin.parents or not chemin.exists():
        raise ErreurJuice("Ce fichier n'est plus là.")
    if chemin.is_dir() and not montrer:
        outils.ouvrir_dossier(chemin)
    elif chemin.suffix.lower() in SUFFIXES_OUVRABLES and not montrer:
        outils.ouvrir_dossier(chemin)
    elif outils.WINDOWS:
        subprocess.Popen(f'explorer /select,"{chemin}"')  # explorer n'accepte pas d'autre forme de guillemets
    else:
        outils.ouvrir_dossier(chemin.parent)
