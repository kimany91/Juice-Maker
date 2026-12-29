"""WhereMe, l'app fournie avec Juice Maker : les comptes publics d'un pseudo et les copies d'une photo.

Pas de reconnaissance de visage, volontairement : elle marcherait sur la photo de n'importe qui.
Rien n'est écrit sur le disque ; tout s'oublie à la fermeture.
"""

import asyncio
import json
import logging
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import photos
from variantes import variantes

ICI = Path(__file__).resolve().parent
GRANDS = ("Instagram", "TikTok", "Snapchat", "Facebook", "Twitter", "YouTube", "Threads", "Discord", "Twitch", "Reddit",
          "Pinterest", "Telegram", "LinkedIn", "Spotify", "SoundCloud", "Steam", "Roblox", "Xbox Gamertag", "BeReal", "Kick",
          "Bluesky", "VK", "Tumblr", "GitHub")
NOMS = {"Twitter": "X (Twitter)", "Xbox Gamertag": "Xbox"}
SANS_CERTITUDE = {"Facebook"}  # répond « personne » même quand le compte existe
FICHIERS = {"/": ("page.html", "text/html; charset=utf-8"), "/bricolage.woff2": ("bricolage.woff2", "font/woff2")}
POIDS_MAX = 12_000_000
PROCHES_MAX = 24


class Muet:
    """Maigret raconte son travail au clavier : ici, c'est la page qui le montre."""

    def __getattr__(self, _):
        return lambda *a, **k: None


def profil(vu):
    infos = getattr(vu["status"], "ids_data", None) or {}
    texte = {k: " ".join(str(infos.get(v) or "").split()) for k, v in (("nom", "fullname"), ("bio", "bio"), ("image", "image"))}
    return dict(texte, nom=texte["nom"][:80], bio=texte["bio"][:160])


def est_trouve(vu):
    return str(vu["status"].status) == "Claimed"


class Recherche:
    def __init__(self, pseudos, nombre, proches=()):
        self.pseudos, self.nombre = pseudos, nombre
        self.proches = [p for p in proches if p not in pseudos]
        self.etat, self.erreur, self.total = "en cours", "", 0
        self.vus = {p: {} for p in [*pseudos, *self.proches]}
        self.menteurs = set()  # sites qui répondent « trouvé » pour n'importe quel pseudo
        self.controle = False
        self.images = {}  # adresse -> None tant qu'elle arrive, puis (miniature, empreinte) ou False
        self.boucle = self.tache = None
        threading.Thread(target=self._travailler, daemon=True).start()

    def _travailler(self):
        try:
            threading.Thread(target=self._images, daemon=True).start()
            asyncio.run(self._chercher())
            limite = time.time() + 15
            while time.time() < limite and self._images_attendues():
                time.sleep(0.2)
            self.etat = "fini"
        except asyncio.CancelledError:
            self.etat = "arrete"
        except Exception as erreur:  # noqa: BLE001 - la page doit toujours recevoir une réponse
            logging.exception("recherche")
            self.erreur, self.etat = f"{type(erreur).__name__} : {erreur}", "erreur"

    def _adresses(self):
        for vus in list(self.vus.values()):
            for nom, vu in list(vus.items()):
                if est_trouve(vu) and nom not in self.menteurs and (adresse := profil(vu).get("image")):
                    yield adresse

    def _images_attendues(self):
        return any(self.images.get(a) is None for a in self._adresses())

    def _images(self):
        """Va chercher les photos de profil au fur et à mesure que les comptes arrivent."""
        def chercher(adresse):
            self.images[adresse] = photos.telecharger(adresse) or False
        with ThreadPoolExecutor(8) as equipe:
            while self.etat == "en cours":
                for adresse in list(self._adresses()):
                    if adresse not in self.images:
                        self.images[adresse] = None
                        equipe.submit(chercher, adresse)
                time.sleep(0.3)

    def _fiche(self, vu, **base):
        """Ce que le compte montre à tout le monde : son nom, sa phrase, sa photo."""
        infos = profil(vu)
        image = self.images.get(infos.get("image")) or None
        return dict(base, affiche=infos.get("nom", ""), bio=infos.get("bio", ""), photo=photos.nom_de(infos["image"]) if image else "",
                    identique=bool(image) and photos.meme_photo(image[1], Requete.ma_photo))

    def miniature(self, nom):
        return next((image[0] for adresse, image in list(self.images.items()) if image and photos.nom_de(adresse) == nom), None)

    async def _chercher(self):
        self.boucle, self.tache = asyncio.get_running_loop(), asyncio.current_task()
        from maigret.checking import maigret

        sites = sites_a_voir(self.nombre)
        # Les variantes sont nombreuses : on les cherche là où les gens sont vraiment.
        connus = dict(list(sites.items())[:sum(n in GRANDS for n in sites) + (100 if self.nombre > 1000 else 0)])
        self.total = len(sites) * len(self.pseudos) + len(connus) * len(self.proches)
        journal = logging.getLogger("maigret-muet")
        journal.setLevel(logging.CRITICAL + 1)

        async def voir(pseudo, ou, ensemble):
            await maigret(pseudo, ou, journal, query_notify=Muet(), timeout=12, no_progressbar=True, is_parsing_enabled=True,
                          max_connections=ensemble, output_container=self.vus[pseudo])
        # Les grands réseaux d'abord, sans se presser : noyés parmi 500 sites, ils n'ont pas le temps de répondre.
        grands = {nom: site for nom, site in sites.items() if nom in GRANDS}
        reste = {nom: site for nom, site in sites.items() if nom not in GRANDS}
        for pseudo in self.pseudos:
            await voir(pseudo, grands, 12)
        for pseudo in self.pseudos:
            await voir(pseudo, reste, 60)
        for rang in range(0, len(self.proches), 3):  # trois à la fois : plus, les réseaux se fâchent
            await asyncio.gather(*(voir(p, connus, 25) for p in self.proches[rang:rang + 3]))
        self.controle = True
        suspects = {nom for vus in self.vus.values() for nom, vu in vus.items() if est_trouve(vu)}
        temoin = {}
        await maigret("zq" + secrets.token_hex(6), {n: sites[n] for n in suspects}, journal, query_notify=Muet(), timeout=12,
                      no_progressbar=True, max_connections=60, output_container=temoin)
        self.menteurs = {nom for nom, vu in temoin.items() if est_trouve(vu)}

    def arreter(self):
        if self.boucle and self.tache and self.etat == "en cours":
            try:
                self.boucle.call_soon_threadsafe(self.tache.cancel)
            except RuntimeError:
                pass  # elle vient de finir

    def bilan(self):
        reponse = dict(etat=self.etat, controle=self.controle, erreur=self.erreur, total=self.total, fait=0, pseudos=[], proches=[])
        for pseudo in self.vus:
            vus = dict(self.vus[pseudo])
            reponse["fait"] += len(vus)
            grands, autres = [], []
            for nom, vu in vus.items():
                trouve = "Unknown" if nom in self.menteurs else str(vu["status"].status)
                lien = vu.get("url_user") or ""
                if not re.match(r"https?://", lien) or pseudo.lower() not in lien.lower():
                    lien = ""  # pas de page publique à montrer
                if nom in GRANDS:
                    etat = {"Claimed": "trouve", "Available": "rien", "Illegal": "rien"}.get(trouve, "verifier")
                    if nom in SANS_CERTITUDE and etat == "rien":
                        etat = "verifier"
                    grands.append(self._fiche(vu, nom=NOMS.get(nom, nom), etat=etat, lien=lien, rang=GRANDS.index(nom)) if etat == "trouve"
                                  else dict(nom=NOMS.get(nom, nom), etat=etat, lien=lien, rang=GRANDS.index(nom)))
                elif trouve == "Claimed" and lien:
                    autres.append(self._fiche(vu, nom=nom.replace("{username}.", ""), etat="trouve", lien=lien))
            ordre = ("trouve", "verifier", "rien")
            grands.sort(key=lambda g: (ordre.index(g["etat"]), g["rang"]))
            if pseudo in self.proches:
                surs = [r for r in [*grands, *autres] if r["etat"] == "trouve" and r["lien"]]
                if surs:
                    reponse["proches"].append(dict(pseudo=pseudo, comptes=surs))
                continue
            reponse["pseudos"].append(dict(pseudo=pseudo, grands=grands, autres=sorted(autres, key=lambda a: a["nom"].lower())))
        return reponse


BASE = None
VERROU = threading.Lock()


def sites_a_voir(nombre):
    """Les grands réseaux, puis les sites les plus fréquentés. Un seul par famille (OP.GG a une adresse par région)."""
    global BASE
    import maigret
    from maigret.sites import MaigretDatabase

    with VERROU:
        if BASE is None:
            BASE = MaigretDatabase().load_from_path(str(Path(maigret.__file__).parent / "resources" / "data.json"))
    tous = {s.name: s for s in BASE.sites if not s.disabled}
    choisis = {nom: tous[nom] for nom in GRANDS if nom in tous}
    familles = set()
    for nom, site in BASE.ranked_sites_dict(top=nombre, disabled=False, excluded_tags=["porn", "erotic"]).items():
        hote = re.sub(r"^https?://|/.*$", "", site.url_main or "").split(".")
        famille = (nom.split()[0].lower(), hote[-2] if len(hote) > 1 else nom)
        if nom not in choisis and famille not in familles:
            choisis[nom] = site
            familles.add(famille)
    return choisis


# Les moteurs qui cherchent une image dans tout le web : adresse d'envoi, et nom du champ qui porte la photo.
MOTEURS = {
    "google": ("Google Lens", "https://lens.google.com/v3/upload?hl=fr", "encoded_image"),
    "bing": ("Bing", "https://www.bing.com/images/search?view=detailv2&iss=sbiupload&FORM=SBIIDP&sbisrc=ImgDropper&idpbck=1&setlang=fr", "imageBin"),
    "tineye": ("TinEye", "https://tineye.com/search", "image"),
}
# La photo part de la page affichée, comme si on la déposait soi-même chez le moteur : envoyée par le programme
# puis ouverte dans la fenêtre, Google voyait deux visiteurs différents et refusait de montrer les résultats.
ENVOI = """<!doctype html><html lang="fr"><meta charset="utf-8"><title>MOTEUR</title>
<style>:root{color-scheme:light dark}body{font:17px/1.5 "Segoe UI",system-ui,sans-serif;display:grid;place-items:center;height:90vh;margin:0;text-align:center}</style>
<p id="etat">J'envoie la photo à MOTEUR…</p>
<form id="envoi" method="post" enctype="multipart/form-data" action="ADRESSE" hidden></form>
<script>
(async () => {
  const etat = document.getElementById("etat"), envoi = document.getElementById("envoi");
  if (sessionStorage.getItem(location.href)) { etat.textContent = "La photo est déjà partie. Reviens à WhereMe pour relancer la recherche."; return; }
  try {
    const photo = await (await fetch("/envoi/photo.jpg" + location.search)).blob();
    if (photo.type !== "image/jpeg") throw 0;
    const champ = document.createElement("input");
    champ.name = "CHAMP";
    envoi.append(champ);
    if ("CHAMP" === "imageBin") {
      champ.type = "hidden";
      champ.value = await new Promise((fini) => { const l = new FileReader(); l.onload = () => fini(l.result.split(",")[1]); l.readAsDataURL(photo); });
    } else {
      const fichiers = new DataTransfer();
      fichiers.items.add(new File([photo], "photo.jpg", { type: "image/jpeg" }));
      champ.type = "file";
      champ.files = fichiers.files;
    }
    sessionStorage.setItem(location.href, "1");
    envoi.submit();
  } catch { etat.textContent = "La photo n'est plus là. Reviens à WhereMe et choisis-la de nouveau."; }
})();
</script></html>"""


def page_envoi(moteur):
    nom, adresse, champ = MOTEURS[moteur]
    return ENVOI.replace("MOTEUR", nom).replace("ADRESSE", adresse.replace("&", "&amp;")).replace("CHAMP", champ).encode()


class Requete(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    en_cours = None
    ma_photo = ()  # empreintes de la photo choisie
    a_envoyer = ("", b"")  # clé, photo : gardée en mémoire seulement après l'accord donné dans la page

    def log_message(self, *_):
        pass

    def repondre(self, statut, contenu, type_="application/json; charset=utf-8"):
        if not isinstance(contenu, bytes):
            contenu = json.dumps(contenu, ensure_ascii=False).encode()
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")  # Google refuse une photo qui dit venir de 127.0.0.1
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(contenu)

    def permis(self):
        port = self.server.server_address[1]
        if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return True
        self.close_connection = True
        self.repondre(403, {"erreur": "Hôte refusé."})
        return False

    def do_GET(self):
        if not self.permis():
            return
        chemin = self.path.split("?")[0]
        if chemin == "/api/bilan":
            recherche = Requete.en_cours
            return self.repondre(200, recherche.bilan() if recherche else {"etat": ""})
        if chemin.startswith("/photo/"):
            image = Requete.en_cours and Requete.en_cours.miniature(chemin[7:])
            return self.repondre(200, image, "image/jpeg") if image else self.repondre(404, {})
        if chemin.startswith("/envoi/"):
            cle, photo = Requete.a_envoyer
            if not cle or parse_qs(urlsplit(self.path).query).get("cle") != [cle]:
                return self.repondre(404, {"erreur": "Cette photo n'est plus là."})
            if chemin == "/envoi/photo.jpg":
                return self.repondre(200, photo, "image/jpeg")
            if chemin[7:] in MOTEURS:
                return self.repondre(200, page_envoi(chemin[7:]), "text/html; charset=utf-8")
        if chemin == "/api/variantes":
            saisie = parse_qs(urlsplit(self.path).query).get("pseudos", [""])[0]
            return self.repondre(200, {"variantes": proches(pseudos_lisibles(saisie))})
        if chemin in FICHIERS and (ICI / FICHIERS[chemin][0]).is_file():
            nom, type_ = FICHIERS[chemin]
            return self.repondre(200, (ICI / nom).read_bytes(), type_)
        self.repondre(404, {"erreur": "Introuvable."})

    def do_POST(self):
        if not self.permis():
            return
        taille = int(self.headers.get("Content-Length") or 0)
        # Un autre site ne peut pas ajouter cet en-tête : lui seul prouve que la demande vient de notre page.
        if self.headers.get("X-WhereMe") != "1" or taille > POIDS_MAX:
            self.close_connection = True
            return self.repondre(400, {"erreur": "Demande refusée."})
        corps = self.rfile.read(taille)
        if self.path == "/api/photo":
            if not corps.startswith(b"\xff\xd8"):
                return self.repondre(400, {"erreur": "Ce n'est pas une photo."})
            Requete.a_envoyer = (secrets.token_urlsafe(16), corps)
            return self.repondre(200, {"cle": Requete.a_envoyer[0], "moteurs": [[m, nom] for m, (nom, *_) in MOTEURS.items()]})
        if self.path == "/api/lire":  # une photo que le navigateur ne sait pas ouvrir (HEIC des téléphones)
            try:
                return self.repondre(200, photos.en_jpeg(corps), "image/jpeg")
            except Exception:  # noqa: BLE001 - ce n'est pas une image
                return self.repondre(400, {"erreur": "Je n'arrive pas à lire cette image. Essaie avec une photo JPG ou PNG."})
        if self.path == "/api/ma-photo":
            try:
                Requete.ma_photo = photos.decoupes(corps) if corps else ()
            except Exception:  # noqa: BLE001 - image illisible
                return self.repondre(400, {"erreur": "Je n'arrive pas à lire cette photo."})
            return self.repondre(200, {"comparable": bool(Requete.ma_photo)})
        if self.path == "/api/arreter":
            if Requete.en_cours:
                Requete.en_cours.arreter()
            return self.repondre(200, {})
        if self.path == "/api/pseudos":
            demande = json.loads(corps or b"{}")
            pseudos = pseudos_lisibles(str(demande.get("pseudos", "")))
            if not pseudos:
                return self.repondre(400, {"erreur": "Écris au moins un pseudo, sans espace dedans."})
            if Requete.en_cours:
                Requete.en_cours.arreter()
            Requete.en_cours = Recherche(pseudos, max(1, min(int(demande.get("nombre", 500)), 3000)),
                                           pseudos_lisibles(" ".join(map(str, demande.get("variantes", []))), PROCHES_MAX))
            return self.repondre(200, {"pseudos": pseudos})
        self.repondre(404, {"erreur": "Introuvable."})


def proches(pseudos):
    """Les variantes de tous les pseudos, chacun son tour pour que le premier ne prenne pas toute la place."""
    listes = [variantes(p, PROCHES_MAX) for p in pseudos]
    melange = [v for rang in range(PROCHES_MAX) for liste in listes for v in liste[rang:rang + 1]]
    return [v for v in dict.fromkeys(melange) if v not in {p.lower() for p in pseudos}][:PROCHES_MAX]


def pseudos_lisibles(texte, maximum=5):
    mots = (m.strip("@.") for m in re.split(r"[\s,;]+", texte))
    return list(dict.fromkeys(m for m in mots if re.fullmatch(r"[\w.\-]{2,40}", m)))[:maximum]


if __name__ == "__main__":
    serveur = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "0"))), Requete)
    serveur.daemon_threads = True
    print(f"WhereMe : http://127.0.0.1:{serveur.server_address[1]}/", flush=True)
    serveur.serve_forever()
