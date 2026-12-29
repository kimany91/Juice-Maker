"""Serveur local de l'interface : fichiers statiques et API JSON.

Il n'écoute que sur 127.0.0.1. Les projets installés tournent eux aussi sur cette adresse et
n'importe quel site ouvert dans un navigateur peut tenter de l'appeler : chaque requête doit donc
porter un jeton secret, et l'en-tête Host est vérifié contre le DNS rebinding.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import re
import secrets
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, epingles, installation, lecture, outils, services
from .analyse import lire_texte
from .execution import Execution
from .ia_locale import ia
from .interface import habiller
from .mise_a_jour import mise_a_jour
from .installation import App
from .recherche import lire_readme, recherche
from .traduction import traducteur
from .outils import APPS, ErreurJuice

WEB = Path(__file__).with_name("web")
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2",
         ".svg": "image/svg+xml"}


class Atelier:
    """L'état de Juice Maker : les apps installées et celles qui tournent."""

    def __init__(self):
        self.jeton = secrets.token_urlsafe(24)
        self.apps: dict[str, App] = {}
        self.executions: dict[tuple[str, str], Execution] = {}
        self.verrou = threading.RLock()
        self.choisir = None  # fourni par la fenêtre native : boîte de dialogue « ouvrir »
        self.page = None  # fournie par la fenêtre native : affiche une page d'internet sous la barre
        self.quitter = lambda: None
        outils.preparer_dossiers()
        self.choisis: set[str] = set()  # fichiers désignés dans la fenêtre : on peut en montrer l'aperçu
        self.preferences = dict(francais=True)
        try:
            self.preferences |= json.loads((outils.DONNEES / "preferences.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        for fiche in sorted(APPS.glob("*/juice.json")):
            try:
                app = App(fiche.parent, json.loads(fiche.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                continue
            if app.infos["etat"] == "installation":
                app.infos.update(etat="echec", erreur="L'installation a été interrompue.")
            elif app.infos.get("emplacement", str(app.dossier)) != str(app.dossier):
                app.infos.update(etat="echec", erreur="Le dossier a été déplacé : il faut réinstaller l'app.")
            self.apps[app.id] = app
        self.preparer_integrees()
        threading.Thread(target=ia.surveiller, args=(self.ia_utilisee,), daemon=True).start()
        threading.Thread(target=traducteur.surveiller, daemon=True).start()

    def preparer_integrees(self) -> None:
        """Les apps fournies avec Juice Maker : installées d'office, mises à jour avec lui, et jamais remises si on les supprime."""
        for nom in installation.INTEGREES:
            app = self.apps.get(nom)
            try:
                if app and not app.infos.get("integree") or nom in self.preferences.get("retirees", []):
                    continue
                if not app:
                    if (APPS / nom).exists():
                        outils.supprimer_dossier(APPS / nom)  # reste d'une installation coupée net
                    app = self.apps[nom] = installation.creer_integree(nom)
                    self.installer(app)
                elif installation.installer_fichiers_integres(nom, app.projet) or app.infos["etat"] != "prete":
                    self.installer(app)
            except OSError:  # Juice Maker doit s'ouvrir quoi qu'il arrive
                with open(outils.DONNEES / "erreurs.log", "a", encoding="utf-8") as f:
                    traceback.print_exc(file=f)

        for app in list(self.apps.values()):
            try:
                if (r := epingles.recette(app)) and epingles.installer_fichiers(r, app.projet) and app.infos["etat"] == "prete":
                    self.installer(app)
            except OSError:
                with open(outils.DONNEES / "erreurs.log", "a", encoding="utf-8") as f:
                    traceback.print_exc(file=f)

    def ia_utilisee(self) -> bool:
        return any(x.en_cours and x.app.utilise_ia for x in list(self.executions.values()))

    # ---------------------------------------------------------------- lecture

    def app(self, id_: str) -> App:
        if id_ not in self.apps:
            raise ErreurJuice("Cette app n'existe plus.")
        return self.apps[id_]

    def entree(self, app: App, id_: str) -> dict:
        for entree in app.infos["entrees"]:
            if entree["id"] == id_:
                return entree
        raise ErreurJuice("Ce programme n'existe plus dans l'app.")

    def en_cours(self, app: App) -> list[str]:
        return [e for (a, e), x in list(self.executions.items()) if a == app.id and x.en_cours]

    def resume(self, app: App) -> dict:
        i = app.infos
        return dict(
            id=app.id, nom=i["nom"], description=i["description"], couleur=i["couleur"], etat=i["etat"],
            erreur=i.get("erreur", ""), icone=bool(i.get("icone")), etape=app.etape,
            progression=round(app.progression, 1), cadre="JuiceMaker" if i.get("integree") else "Interface sur mesure" if i.get("sur_mesure") else dict(web="App web", bureau="Logiciel").get(i["entrees"][0]["genre"], "Outil") if i["entrees"] else "",
            integree=bool(i.get("integree")), sur_mesure=bool(i.get("sur_mesure")), depot=i.get("depot", ""), actives=self.en_cours(app), creee=i.get("creee", 0))

    def detail(self, app: App) -> dict:
        i = app.infos
        if "compte" not in i and i["etat"] == "prete":  # app installée avec une version plus ancienne
            installation.chercher_cle(i, app.projet, lecture.page_github(app.projet))
            app.enregistrer()
        if "manque" not in i and i["etat"] == "prete":
            i["manque"] = lecture.serveurs_exiges(app.projet)
            app.enregistrer()
        entrees = [habiller(e, i) for e in i["entrees"]]
        titres = [e["titre"] for e in entrees]
        for rang, e in enumerate(entrees):  # deux façons d'ouvrir le même programme
            if e["genre"] == "web" and e["titre"] in titres[:rang]:
                e["titre"] = titres[rang] = "Version web"
        reglages, fournis = i.get("reglages", {}), services.fournis(i)
        return dict(
            self.resume(app), avertissements=i["avertissements"], readme=bool(i.get("readme")),
            entrees=[{k: e.get(k) for k in ("id", "titre", "genre", "cadre", "formulaire", "compagnon", "exemples", "verbe")}
                     for rang, e in enumerate(entrees) if e["titre"] not in titres[:rang]],
            valeurs=i.get("valeurs", {}), env=[dict(c, valeur=reglages.get(c["cle"], c["defaut"])) for c in i["env"] if c["cle"] not in fournis],
            compte=i.get("compte", ""), manque=i.get("manque", ""), gratuit=i.get("gratuit", ""), ia=app.utilise_ia, francais=bool(i.get("francais")), bibliotheque=str(epingles.bibliotheque(app)) if i.get("sur_mesure") else "", apercu=i.get("apercu", ""), dossier=str(app.dossier))

    # ---------------------------------------------------------------- actions

    def installer(self, app: App) -> None:
        self.arreter(app)
        app.journal.clear()
        app.progression, app.etape = 5, "Préparation"
        app.infos["etat"] = "installation"
        threading.Thread(target=installation.installer, args=(app,), daemon=True).start()

    def installer_depot(self, depot: str) -> App:
        """Télécharge un dépôt trouvé par la recherche et l'installe, sans quitter l'app."""
        if not re.fullmatch(r"[\w-]+/[\w.-]+", depot):
            raise ErreurJuice("Adresse de dépôt invalide.")
        epingle = epingles.trouver(depot)
        depots = [d.lower() for d in ([epingle["depot"], *epingle.get("autres", [])] if epingle else [depot])]
        with self.verrou:
            existante = next((a for a in self.apps.values() if a.infos.get("depot", "").lower() in depots), None)
            if existante and (not epingle or "paquets" not in epingle or existante.infos.get("sur_mesure") or existante.infos["etat"] == "installation"):
                return existante
            if epingle and not epingle.get("page"):
                if existante:
                    self.arreter(existante)
                app = epingles.convertir(existante, epingle) if existante else epingles.creer(epingle)
                self.apps[app.id] = app
                self.installer(app)
                return app
        archive = outils.CACHE / f"import-{secrets.token_hex(6)}.zip"
        try:
            outils.telecharger_fichier(f"https://codeload.github.com/{depot}/zip/HEAD", archive)
            return self.importer(archive, depot.split("/")[1] + ".zip", depot, epingle)
        finally:
            archive.unlink(missing_ok=True)

    def importer(self, archive: Path, nom: str, depot: str = "", epingle: dict | None = None) -> App:
        with self.verrou:
            app = installation.importer(
                archive, nom, [a.infos["couleur"] for a in self.apps.values()], depot)
            app.infos["francais"] = self.preferences["francais"]
            if epingle:
                epingles.habiller(epingle, app)
            self.apps[app.id] = app
        self.installer(app)
        return app

    def lancer(self, app: App, entree: dict, valeurs: dict) -> Execution:
        if app.infos["etat"] != "prete":
            raise ErreurJuice("Cette app n'est pas encore prête.")
        adresse_ia = ""
        if app.utilise_ia and ia.installee():
            adresse_ia = ia.demarrer()
        with self.verrou:
            cle = (app.id, entree["id"])
            ancienne = self.executions.get(cle)
            if ancienne and ancienne.en_cours and not ancienne.arret_demande:
                return ancienne
            if entree.get("compagnon"):
                compagnon = self.entree(app, entree["compagnon"])
                self.lancer(app, compagnon, app.infos["valeurs"].get(compagnon["id"], {}))
            self.executions[cle] = execution = Execution(app, entree, valeurs, adresse_ia)
        # On retient les saisies, sauf les secrets : inutile de les écrire sur le disque.
        app.infos["valeurs"][entree["id"]] = sans_secrets(entree.get("formulaire") or {}, valeurs)
        app.enregistrer()
        return execution

    def arreter(self, app: App | None = None, entree: str | None = None) -> None:
        for (a, e), execution in list(self.executions.items()):
            if (app is None or a == app.id) and (entree is None or e == entree):
                execution.arreter()
        if app is None:  # Juice Maker se ferme
            services.fermer()

    def supprimer(self, app: App) -> None:
        app.annulee = True
        self.arreter(app)
        if app.processus:
            outils.tuer(app.processus)
        services.fermer(app.dossier)
        for cle in [c for c in self.executions if c[0] == app.id]:
            del self.executions[cle]
        outils.supprimer_dossier(app.dossier)
        if (app.dossier / "juice.json").exists():
            raise ErreurJuice("Un fichier de l'app est encore utilisé. Ferme-la puis réessaie.")
        self.apps.pop(app.id, None)
        if app.infos.get("integree"):
            self.preferences["retirees"] = [*self.preferences.get("retirees", []), app.id]
            outils.ecrire_json(outils.DONNEES / "preferences.json", self.preferences)

    def regler(self, app: App, corps: dict) -> None:
        connus = {c["cle"]: c for c in app.infos["env"] if c["cle"] not in services.fournis(app.infos)}
        if "nom" in corps and str(corps["nom"]).strip():
            app.infos["nom"] = str(corps["nom"]).strip()[:60]
        if "couleur" in corps:
            app.infos["couleur"] = int(corps["couleur"]) % installation.NOMBRE_COULEURS
        if "env" in corps:
            reglages = {c: str(v).replace("\n", " ").strip() for c, v in corps["env"].items() if c in connus}
            app.infos["reglages"] = reglages
            ecrire_env(app, reglages, connus)
        app.enregistrer()


def ecrire_env(app: App, reglages: dict, connus: dict) -> None:
    """Met à jour le fichier .env que beaucoup de projets lisent, sans toucher au reste."""
    dossiers = {c["dossier"] for c in connus.values()}
    chemin = app.projet / (dossiers.pop() if dossiers else "") / ".env"
    restantes = {k: v for k, v in reglages.items() if v}
    lignes = []
    for ligne in lire_texte(chemin).splitlines():
        cle = ligne.split("=")[0].strip()
        if cle in connus:
            continue
        lignes.append(ligne)
    for cle, valeur in restantes.items():
        echappee = valeur.replace("\\", "\\\\").replace('"', '\\"')
        lignes.append(f'{cle}="{echappee}"' if re.search(r"[\s#\"'\\]", valeur) else f"{cle}={valeur}")
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def sans_secrets(formulaire: dict, valeurs: dict) -> dict:
    secrets_ = {c["cle"] for c in formulaire.get("champs", []) if c["genre"] == "secret"}
    resultat = dict(valeurs, champs={k: v for k, v in (valeurs.get("champs") or {}).items() if k not in secrets_})
    sous = next((s for s in formulaire.get("sous", []) if s["nom"] == valeurs.get("sous")), None)
    if sous:
        resultat["sous_valeurs"] = sans_secrets(sous, valeurs.get("sous_valeurs") or {})
    return resultat


class Requete(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    atelier: Atelier

    def log_message(self, *_):
        pass

    # ---------------------------------------------------------------- réponses

    def _envoyer(self, statut: int, contenu: bytes, type_: str, **entetes) -> None:
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for nom, valeur in entetes.items():
            self.send_header(nom.replace("_", "-"), valeur)
        self.end_headers()
        self.wfile.write(contenu)

    def _json(self, donnees, statut: int = 200) -> None:
        self._envoyer(statut, json.dumps(donnees, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _fichier(self, chemin: Path) -> None:
        """Sert un fichier d'un projet. Le bac à sable empêche un HTML piégé d'agir sur Juice Maker."""
        if not chemin.is_file():
            return self._json({"erreur": "Fichier introuvable."}, 404)
        type_ = mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"
        if type_ in ("text/html", "application/xhtml+xml") or type_.startswith("text/") or type_ == "application/json":
            type_ = "text/plain; charset=utf-8"
        taille = chemin.stat().st_size
        debut, fin, statut = 0, taille - 1, 200
        plage = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if plage and taille and (plage[1] or plage[2]):  # nécessaire pour avancer dans une vidéo
            debut = int(plage[1]) if plage[1] else max(0, taille - int(plage[2]))
            fin = min(int(plage[2]), taille - 1) if plage[1] and plage[2] else taille - 1
            statut = 206
            if debut > fin:
                return self._envoyer(416, b"", "text/plain", Content_Range=f"bytes */{taille}")
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(fin - debut + 1))
        self.send_header("Accept-Ranges", "bytes")
        if statut == 206:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:")
        self.end_headers()
        with open(chemin, "rb") as f:
            f.seek(debut)
            reste = fin - debut + 1
            while reste > 0:
                bloc = f.read(min(1 << 18, reste))
                if not bloc:
                    break
                self.wfile.write(bloc)
                reste -= len(bloc)

    # ---------------------------------------------------------------- aiguillage

    def do_GET(self):
        self._traiter("GET")

    def do_POST(self):
        self._traiter("POST")

    def _traiter(self, methode: str) -> None:
        try:
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self.close_connection = True
                return self._json({"erreur": "Hôte refusé."}, 403)
            url = urllib.parse.urlsplit(self.path)
            chemin = urllib.parse.unquote(url.path)
            parametres = dict(urllib.parse.parse_qsl(url.query))
            if methode == "GET" and not chemin.startswith("/api/"):
                return self._statique(chemin, parametres)
            jeton = self.headers.get("X-Juice") or (parametres.get("jeton", "") if methode == "GET" else "")
            if not hmac.compare_digest(jeton.encode(), self.atelier.jeton.encode()):
                self.close_connection = True
                return self._json({"erreur": "Accès refusé."}, 403)
            parties = chemin.strip("/").split("/")[1:]
            # Lu d'avance : un corps laissé dans la connexion se collerait au début de la demande suivante.
            self.corps = {} if parties[-1:] in (["importer"], ["deposer"]) else self._lire_corps()
            reponse = self._api(methode, parties, parametres)
            if reponse is not NotImplemented:
                self._json(reponse if reponse is not None else {"ok": True})
        except ErreurJuice as erreur:
            self._apres_erreur(str(erreur), 400)
        except (BrokenPipeError, ConnectionError):
            self.close_connection = True
        except Exception as erreur:  # noqa: BLE001
            with open(outils.DONNEES / "erreurs.log", "a", encoding="utf-8") as f:
                traceback.print_exc(file=f)
            self._apres_erreur(f"Erreur inattendue : {erreur}", 500)

    def _apres_erreur(self, message: str, statut: int) -> None:
        self.close_connection = True
        try:
            self._json({"erreur": message}, statut)
        except OSError:
            pass

    def _statique(self, chemin: str, parametres: dict) -> None:
        if chemin == "/":
            # Le jeton arrive dans l'adresse ouverte par la fenêtre : la page seule ne le donne pas.
            page = (WEB / "index.html").read_text(encoding="utf-8").replace("%VERSION%", __version__)
            return self._envoyer(200, page.encode(), "text/html; charset=utf-8", X_Frame_Options="DENY",
                                 Referrer_Policy="no-referrer")
        fichier = (WEB / chemin.lstrip("/")).resolve()
        if WEB.resolve() not in fichier.parents or not fichier.is_file():
            return self._envoyer(404, b"", "text/plain")
        self._envoyer(200, fichier.read_bytes(), TYPES.get(fichier.suffix, "application/octet-stream"))

    def _corps(self) -> dict:
        return self.corps

    def _lire_corps(self) -> dict:
        taille = int(self.headers.get("Content-Length") or 0)
        if taille > 5_000_000:
            raise ErreurJuice("Requête trop grosse.")
        donnees = json.loads(self.rfile.read(taille) or b"{}")
        return donnees if isinstance(donnees, dict) else {}

    def _recevoir(self, destination: Path) -> None:
        reste = int(self.headers.get("Content-Length") or 0)
        with open(destination, "wb") as f:
            while reste > 0:
                bloc = self.rfile.read(min(1 << 20, reste))
                if not bloc:
                    raise ErreurJuice("L'envoi du fichier a été interrompu.")
                f.write(bloc)
                reste -= len(bloc)

    def _api(self, methode: str, parties: list[str], parametres: dict):
        atelier = self.atelier
        match (methode, parties):
            case ("GET", ["apps"]):
                return dict(version=__version__, native=atelier.choisir is not None, preferences=atelier.preferences, mise_a_jour=mise_a_jour.etat(), apps=sorted(
                    (atelier.resume(a) for a in list(atelier.apps.values())), key=lambda a: a["creee"]))
            case ("POST", ["importer"]):
                archive = outils.CACHE / f"import-{secrets.token_hex(6)}.zip"
                try:
                    self._recevoir(archive)
                    return atelier.resume(atelier.importer(archive, parametres.get("nom", "projet.zip")))
                finally:
                    archive.unlink(missing_ok=True)
            case ("GET", ["epingles"]):
                return epingles.liste()
            case ("GET", ["chercher"]):
                resultat = recherche.chercher(
                    parametres.get("q", ""), parametres.get("tri", ""), int(parametres.get("page", 1)),
                    traducteur.en_anglais if traducteur.installe() else None)
                installes = {a.infos.get("depot", "").lower(): a.id for a in list(atelier.apps.values())}
                return dict(resultat, resultats=[
                    dict(f, app=installes.get(f["depot"].lower(), ""), sur_mesure="paquets" in (epingles.trouver(f["depot"]) or {})) for f in resultat["resultats"]])
            case ("GET", ["page"]) if "depot" in parametres:
                depot = parametres.get("depot", "")
                if not re.fullmatch(r"[\w-]+/[\w.-]+", depot):
                    raise ErreurJuice("Adresse de dépôt invalide.")
                return dict(texte=lire_readme(depot))
            case ("POST", ["installer"]):
                return atelier.resume(atelier.installer_depot(str(self._corps().get("depot", ""))))
            case ("POST", ["traduire"]):
                textes = [str(t) for t in self._corps().get("textes", [])][:3000]
                return dict(textes=traducteur.en_francais(textes))
            case ("POST", ["preferences"]):
                atelier.preferences.update({k: v for k, v in self._corps().items() if k in ("francais",)})
                return outils.ecrire_json(outils.DONNEES / "preferences.json", atelier.preferences)
            case ("GET", ["page"]):
                return dict(adresse=atelier.page.adresse if atelier.page else "")
            case ("POST", ["page"]):
                corps = self._corps()
                adresse = str(corps.get("adresse", ""))
                if not atelier.page or not re.match(r"https?://(?:[^\s/]+\.[^\s/]|localhost[:/])", adresse):
                    raise ErreurJuice("Cette page ne peut pas s'afficher ici.")
                return atelier.page.ouvrir(adresse, max(0, min(int(corps.get("haut", 0)), 600)))
            case ("POST", ["page", "reculer" | "fermer" as geste]):
                return getattr(atelier.page, geste)() if atelier.page else None
            case ("GET", ["traducteur"]):
                return dict(installe=traducteur.installe(), etape=traducteur.etape)
            case ("POST", ["choisir"]):
                corps = self._corps()
                if not atelier.choisir:
                    raise ErreurJuice("Le sélecteur de fichiers n'est disponible que dans la fenêtre de l'app.")
                choix = atelier.choisir(str(corps.get("genre")), bool(corps.get("multiple")))
                atelier.choisis.update(str(Path(c).resolve()) for c in choix)
                return dict(chemins=choix)
            case ("POST", ["quitter"]):
                threading.Timer(0.3, atelier.quitter).start()
                return None
            case ("POST", ["mettre-a-jour"]):
                if not mise_a_jour.fiche():
                    raise ErreurJuice("Juice Maker est déjà à jour.")
                mise_a_jour.demandee = True
                threading.Timer(0.3, atelier.quitter).start()
                return None
            case ("GET", ["apps", id_]):
                return atelier.detail(atelier.app(id_))
            case (_, ["apps", id_, action]):
                return self._api_app(methode, atelier.app(id_), action, parametres)
        raise ErreurJuice("Demande inconnue.")

    def _api_app(self, methode: str, app: App, action: str, parametres: dict):
        atelier = self.atelier
        match (methode, action):
            case ("GET", "icone"):
                chemin = (app.projet / (app.infos.get("icone") or "?")).resolve()
                if app.projet.resolve() not in chemin.parents:
                    raise ErreurJuice("Icône introuvable.")
                self._fichier(chemin)
                return NotImplemented
            case ("GET", "installation"):
                depuis = int(parametres.get("depuis", 0))
                return dict(lignes=app.journal[depuis:], total=len(app.journal), **atelier.resume(app))
            case ("GET", "readme"):
                return dict(texte=lire_texte(app.projet / app.infos["readme"]) if app.infos.get("readme") else "")
            case ("GET", "journal"):
                execution = atelier.executions.get((app.id, parametres.get("entree", "")))
                return execution.resume(int(parametres.get("depuis", 0))) if execution else dict(etat="")
            case ("GET", "fichier"):
                # Seuls les fichiers produits par un lancement, ou situés dans le projet, sont lisibles.
                chemin = (app.projet / parametres.get("chemin", "")).resolve()
                produits = {Path(f["chemin"]).resolve() for (a, _), x in list(atelier.executions.items())
                            if a == app.id for f in x.fichiers}
                if chemin not in produits and str(chemin) not in atelier.choisis and app.dossier.resolve() / "entrees" != chemin.parent and app.projet.resolve() not in chemin.parents:
                    raise ErreurJuice("Ce fichier n'appartient pas à l'app.")
                self._fichier(chemin)
                return NotImplemented
            case ("POST", "deposer"):
                nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", parametres.get("nom", "fichier")).strip(". ") or "fichier"
                dossier = app.dossier / "entrees"
                dossier.mkdir(exist_ok=True)
                self._recevoir(dossier / nom[-120:])
                return dict(chemin=str(dossier / nom[-120:]))
            case ("POST", "lancer"):
                corps = self._corps()
                atelier.lancer(app, atelier.entree(app, corps.get("entree")), corps.get("valeurs") or {})
                return None
            case ("POST", "arreter"):
                return atelier.arreter(app, self._corps().get("entree"))
            case ("POST", "saisie"):
                corps = self._corps()
                execution = atelier.executions.get((app.id, corps.get("entree")))
                return execution.envoyer(str(corps.get("texte", ""))) if execution else None
            case ("POST", "reparer"):
                if not installation.installer_paquet(app, str(self._corps().get("paquet", ""))):
                    raise ErreurJuice("Cette dépendance n'a pas pu être installée automatiquement.")
                return None
            case ("POST", "reglages"):
                return atelier.regler(app, self._corps())
            case ("POST", "langue"):
                app.infos["francais"] = bool(self._corps().get("actif"))
                return app.enregistrer()
            case ("POST", "reinstaller"):
                atelier.arreter(app)
                installation.relire(app)
                return atelier.installer(app)
            case ("POST", "supprimer"):
                return atelier.supprimer(app)
            case ("POST", "fichier-externe"):
                corps = self._corps()
                return epingles.ouvrir(app, str(corps.get("chemin", "")), bool(corps.get("montrer")))
            case ("POST", "ouvrir") if app.infos.get("sur_mesure"):
                return epingles.ouvrir(app, "", False)
            case ("POST", "ouvrir"):
                chemin = Path(str(self._corps().get("chemin") or app.projet))
                return outils.ouvrir_dossier(chemin if chemin.is_dir() else chemin.parent)
        raise ErreurJuice("Demande inconnue.")


def demarrer(atelier: Atelier) -> tuple[ThreadingHTTPServer, str]:
    """Démarre le serveur et renvoie l'adresse à ouvrir (elle contient le jeton)."""
    classe = type("RequeteAtelier", (Requete,), {"atelier": atelier})
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), classe)
    serveur.daemon_threads = True
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur, f"http://127.0.0.1:{serveur.server_address[1]}/#{atelier.jeton}"
