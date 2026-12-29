"""Installe les apps épinglées dans Juice Maker et s'en sert pour de vrai. Demande internet.

JUICE_EPINGLES=ytdlp,rembg n'en essaie que certaines. Les logiciels à fenêtre ne s'essaient que sous Windows.
"""

import glob
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

RACINE = Path(__file__).parent.parent
sys.path.insert(0, str(RACINE))
from juicemaker.epingles import EPINGLES  # noqa: E402

OUVREUR = urllib.request.build_opener(urllib.request.ProxyHandler({}))
VOULUES = [c for c in os.environ.get("JUICE_EPINGLES", "").split(",") if c] or [e["cle"] for e in EPINGLES if os.name == "nt" or "paquets" in e or e.get("page")]


def demander(adresse, corps=None, brut=False, **entetes):
    donnees = corps if corps is None or isinstance(corps, bytes) else json.dumps(corps).encode()
    with OUVREUR.open(urllib.request.Request(adresse, data=donnees, headers=entetes), timeout=120) as r:
        contenu = r.read()
    return contenu if brut else json.loads(contenu)


def fenetres():
    """Les fenêtres visibles de Windows : {numéro: (titre, classe)}."""
    if os.name != "nt":
        return {}
    import ctypes
    from ctypes import wintypes
    u, vues = ctypes.windll.user32, {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def noter(h, _):
        titre, classe, zone = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(300), wintypes.RECT()
        u.GetWindowTextW(h, titre, 300)
        u.GetClassNameW(h, classe, 300)
        u.GetWindowRect(h, ctypes.byref(zone))
        if u.IsWindowVisible(h) and zone.right - zone.left > 60 and zone.bottom - zone.top > 60:
            vues[h] = (titre.value, classe.value)
        return True
    u.EnumWindows(noter, 0)
    return vues


class Epingles(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.dossier = Path(tempfile.mkdtemp(prefix="juice é ")).resolve()
        cls.processus = subprocess.Popen([sys.executable, str(RACINE / "juice.py"), "--serveur"], env={**os.environ, "JUICE_RACINE": str(cls.dossier), "QT_DEBUG_PLUGINS": "1"}, stdout=subprocess.PIPE)
        cls.adresse, cls.jeton = json.loads(cls.processus.stdout.readline())["adresse"].split("/#")
        cls.api("apps/whereme/supprimer", {})
        cls.ids = {e["cle"]: cls.api("installer", dict(depot=e["depot"]))["id"] for e in EPINGLES if e["cle"] in VOULUES}
        limite = time.time() + 420
        while time.time() < limite and any(a["etat"] == "installation" for a in cls.api("apps")["apps"]):
            time.sleep(1)
        # De quoi travailler : un film d'essai, servi comme le ferait un site.
        cls.matiere = cls.dossier / "matiere"
        cls.matiere.mkdir()
        if not any("paquets" in e for e in EPINGLES if e["cle"] in VOULUES):
            return
        ffmpeg = next((f for f in cls.dossier.glob("apps/*/env/*/ffmpeg*") if f.stat().st_size > 1e6), "ffmpeg")
        subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=6", "-f", "lavfi", "-i", "sine=440:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", str(cls.matiere / "film.mp4")], check=True)
        subprocess.run([ffmpeg, "-loglevel", "error", "-i", str(cls.matiere / "film.mp4"), "-frames:v", "1", str(cls.matiere / "photo.png")], check=True)
        (cls.matiere / "liste.csv").write_text("nom,âge\nLéa,12\n", encoding="utf-8")

        class Site(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a):
                super().__init__(*a, directory=str(cls.matiere))

            def log_message(self, *_):
                pass
        cls.site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.api("quitter", {})
        cls.processus.wait(timeout=30)
        cls.processus.stdout.close()
        if hasattr(cls, "site"):
            cls.site.shutdown()

    @classmethod
    def api(cls, chemin, corps=None):
        return demander(f"{cls.adresse}/api/{chemin}", corps, **{"X-Juice": cls.jeton})

    def ouvrir(self, cle):
        """Lance l'app et renvoie l'adresse de sa page."""
        if cle not in VOULUES:
            self.skipTest("pas demandée")
        id_ = self.ids[cle]
        detail = self.api(f"apps/{id_}")
        if detail["etat"] != "prete":
            self.fail(detail["erreur"] + "\n" + "\n".join(self.api(f"apps/{id_}/installation")["lignes"][-25:]))
        entree = detail["entrees"][0]
        self.api(f"apps/{id_}/lancer", dict(entree=entree["id"], valeurs={}))
        for _ in range(240):
            etat = self.api(f"apps/{id_}/journal?entree=" + urllib.parse.quote(entree["id"]))
            if etat["etat"] == "pret" and etat.get("url"):
                return etat["url"].rstrip("/")
            if etat["etat"] not in ("demarrage", "pret"):
                break
            time.sleep(0.25)
        self.fail(f"{cle} : {etat}")

    def travailler(self, cle, options, fichier=None, source=None, dossier="Mon dossier", delai=300):
        page = self.ouvrir(cle)
        entete = {"X-Atelier": "1"}
        if fichier:
            source = [demander(f"{page}/api/deposer?nom={urllib.parse.quote(Path(fichier).name)}", Path(fichier).read_bytes(), **entete)["cle"]]
        vu = demander(f"{page}/api/apercu", dict(source=source), **entete) if cle == "ytdlp" else {}
        demander(f"{page}/api/lancer", dict(source=source, options=options, dossier=dossier, apercu=vu), **entete)
        limite = time.time() + delai
        while time.time() < limite:
            tache = demander(f"{page}/api/etat")["taches"][0]
            if tache["etat"] in ("fini", "erreur"):
                break
            time.sleep(0.5)
        journal = "\n".join(map(str, self.api(f"apps/{self.ids[cle]}/journal?entree=atelier").get("lignes", [])[-30:]))
        self.assertEqual(tache["etat"], "fini", f"{tache}\n{journal}")
        bibliotheque = Path(self.api(f"apps/{self.ids[cle]}")["bibliotheque"])
        resultat = bibliotheque / tache["resultats"][0]
        self.assertTrue(resultat.exists(), tache)
        return page, resultat

    def test_ytdlp(self):
        if "ytdlp" not in VOULUES:
            self.skipTest("pas demandée")
        lien = f"http://127.0.0.1:{self.site.server_address[1]}/film.mp4"
        page, video = self.travailler("ytdlp", dict(format="video", qualite="1080"), source=lien)
        chemin = urllib.parse.quote(f"Mon dossier/{video.name}")
        self.assertAlmostEqual(demander(f"{page}/api/infos?chemin={chemin}")["duree"], 6, delta=0.5)
        self.assertGreater(len(demander(f"{page}/miniature?chemin={chemin}", brut=True)), 1000)
        if os.name == "nt":
            self.api(f"apps/{self.ids['ytdlp']}/fichier-externe", dict(chemin=f"Mon dossier/{video.name}", montrer=True))
        _, son = self.travailler("ytdlp", dict(format="musique", son="mp3"), source=lien)
        self.assertEqual(son.suffix, ".mp3")
        demander(f"{page}/api/supprimer", dict(chemins=[f"Mon dossier/{video.name}"]), **{"X-Atelier": "1"})
        self.assertFalse(video.exists())

    def test_gallerydl(self):
        page = self.ouvrir("gallerydl")
        self.assertEqual(demander(f"{page}/api/fiche")["nom"], "gallery-dl")
        # Un site qui limite les visites ne doit pas faire échouer les tests : seul le lancement du projet compte ici.
        demander(f"{page}/api/lancer", dict(source="https://exemple.invalid/x", options={}, dossier=""), **{"X-Atelier": "1"})
        for _ in range(120):
            tache = demander(f"{page}/api/etat")["taches"][0]
            if tache["etat"] == "erreur":
                break
            time.sleep(0.5)
        self.assertIn("ne connaît pas ce site", tache["erreur"])

    def test_rembg(self):
        _, image = self.travailler("rembg", dict(modele="isnet-general-use"), self.matiere / "photo.png" if "rembg" in VOULUES else None)
        self.assertEqual(image.read_bytes()[1:4], b"PNG")

    def test_voix_puis_transcription(self):
        page, voix = self.travailler("edgetts", dict(voix=self.premiere_voix(), vitesse=0, hauteur=0), source="Bonjour à tous. Demain, il fera beau à Paris.")
        self.assertTrue(voix.with_suffix(".srt").exists())
        _, son = self.travailler("whisper", dict(modele="base", langue="fr"), voix)
        texte = son.with_suffix(".srt").read_text(encoding="utf-8")
        self.assertRegex(texte.lower(), "bonjour")
        self.assertRegex(texte, "Paris")

    def premiere_voix(self):
        options = demander(self.ouvrir("edgetts") + "/api/fiche")["options"]
        return next(o for o in options if o["cle"] == "voix")["choix"]["fr-FR"][0][0]

    def test_demucs(self):
        _, dossier = self.travailler("demucs", dict(pistes="2"), self.matiere / "film.mp4" if "demucs" in VOULUES else None)
        self.assertEqual({f.name for f in dossier.iterdir()}, {"Voix.mp3", "Musique.mp3"})

    def test_markitdown(self):
        _, texte = self.travailler("markitdown", {}, self.matiere / "liste.csv")
        self.assertIn("| Léa | 12 |", texte.read_text(encoding="utf-8"))

    def test_logiciels(self):
        """Chaque logiciel s'installe et son programme démarre."""
        for e in EPINGLES:
            if "paquets" in e or e.get("page") or e["cle"] not in VOULUES:
                continue
            with self.subTest(e["cle"]):
                id_ = self.ids[e["cle"]]
                detail = self.api(f"apps/{id_}")
                self.assertEqual(detail["etat"], "prete", detail["erreur"] + "\n" + "\n".join(self.api(f"apps/{id_}/installation")["lignes"][-12:]))
                entree = detail["entrees"][0]
                self.assertEqual(entree["genre"], "bureau", detail["entrees"])
                avant, limite = fenetres(), time.time() + 60
                self.api(f"apps/{id_}/lancer", dict(entree=entree["id"], valeurs={}))
                while time.time() < limite and e["cle"] != "scrcpy" and not set(fenetres()) - set(avant):
                    time.sleep(1)
                time.sleep(10)
                neuves = [v for h, v in fenetres().items() if h not in avant]
                etat = self.api(f"apps/{id_}/journal?entree=" + urllib.parse.quote(entree["id"]))
                print(e["cle"], entree["titre"], etat["etat"], neuves, flush=True)
                if os.name == "nt":
                    self.photographier(e["cle"])
                    if etat["etat"] == "erreur" and e["cle"] != "scrcpy" or "#32770" in [c for _, c in neuves]:
                        self.examiner(self.dossier / "apps", entree["id"], etat)
                self.api(f"apps/{id_}/arreter", dict(entree=entree["id"]))
                if e["cle"] == "scrcpy":  # pas de téléphone ici : il doit le dire
                    self.assertIn("téléphone", (etat["panne"] or {}).get("message", ""), etat)
                    continue
                self.assertNotEqual(etat["etat"], "erreur", etat)
                self.assertTrue(neuves or os.name != "nt", f"aucune fenêtre : {etat}")
                self.assertNotIn("#32770", [classe for _, classe in neuves], "le logiciel affiche un message d'erreur")

    def test_pages(self):
        for e in EPINGLES:
            if e.get("page") and e["cle"] in VOULUES:
                with self.subTest(e["cle"]):
                    page = demander(self.ouvrir(e["cle"]) + "/", brut=True, Accept="text/html")
                    self.assertIn(b"<script", page)

    def examiner(self, apps, programme, etat):
        """Pourquoi ce logiciel ne démarre pas : ce qu'il dit et les .dll qui lui manquent."""
        import pefile
        print("\n".join(etat["lignes"][-80:]))
        exe = next(apps.glob(f"*/projet/{glob.escape(programme)}"))
        print("dossier :", exe, sorted(f.name for f in exe.parent.iterdir())[:60])
        for conf in exe.parent.glob("qt*.conf"):
            print(conf.name, repr(conf.read_text("utf-8", "replace")))
        print("qwindows :", [str(f) for f in exe.parent.parent.rglob("*qwindows*")])
        a_voir, vus = [exe], set()
        while a_voir:
            for i in getattr(pefile.PE(a_voir.pop()), "DIRECTORY_ENTRY_IMPORT", []):
                nom = i.dll.decode().lower()
                if nom not in vus:
                    vus.add(nom)
                    if (exe.parent / nom).exists():
                        a_voir.append(exe.parent / nom)
                    elif not nom.startswith(("api-ms", "ext-ms")) and not (Path(os.environ["SystemRoot"]) / "System32" / nom).exists():
                        print("MANQUE :", nom)

    def photographier(self, nom):
        try:
            from PIL import ImageGrab
            (RACINE / "captures").mkdir(exist_ok=True)
            ImageGrab.grab().save(RACINE / f"captures/{nom}.png")
        except Exception as erreur:  # noqa: BLE001 - une photo ratée n'est pas un échec
            print("photo :", erreur)


if __name__ == "__main__":
    unittest.main(verbosity=2)
