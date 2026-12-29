"""Essai de bout en bout : importe de vrais zips, les installe et les utilise. Demande internet.

Par défaut teste le code source ; JUICE_EXE=chemin teste l'exécutable installé.
"""

import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from projets import PROJETS, zipper

RACINE = Path(__file__).parent.parent
OUVREUR = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FINI = ("termine", "erreur", "arrete")


class TestComplet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Pas mkdtemp : sous Windows, il réserve le dossier aux administrateurs, et PostgreSQL renonce à ces droits.
        cls.dossier = Path(tempfile.gettempdir()) / f"juice é {secrets.token_hex(4)}"
        cls.dossier.mkdir()
        executable = os.environ.get("JUICE_EXE")
        commande = [executable] if executable else [sys.executable, str(RACINE / "juice.py")]
        cls.processus = subprocess.Popen([*commande, "--serveur"], env={**os.environ, "JUICE_RACINE": str(cls.dossier)},
                                         stdout=subprocess.DEVNULL if executable else subprocess.PIPE)
        if executable:  # pas de console : l'adresse est dans le journal
            journal = cls.dossier / "data/juice-maker.log"
            limite = time.time() + 40
            while time.time() < limite and not (journal.exists() and "adresse" in journal.read_text("utf-8")):
                time.sleep(0.3)
            ligne = journal.read_text("utf-8")
        else:
            ligne = cls.processus.stdout.readline().decode()
        cls.adresse, cls.jeton = json.loads(ligne.splitlines()[0])["adresse"].split("/#")
        for nom in PROJETS:
            cls.api(f"importer?nom={nom}-main.zip", zipper(nom))
        limite = time.time() + 400
        while time.time() < limite and any(a["etat"] == "installation" for a in cls.api("apps")["apps"]):
            time.sleep(1)

    @classmethod
    def tearDownClass(cls):
        cls.api("quitter", {})
        cls.processus.wait(timeout=30)
        if cls.processus.stdout:
            cls.processus.stdout.close()

    @classmethod
    def api(cls, chemin, corps=None):
        donnees = corps if corps is None or isinstance(corps, bytes) else json.dumps(corps).encode()
        requete = urllib.request.Request(f"{cls.adresse}/api/{chemin}", data=donnees, headers={"X-Juice": cls.jeton})
        try:
            return json.loads(OUVREUR.open(requete, timeout=120).read())
        except urllib.error.HTTPError as erreur:
            return json.loads(erreur.read())

    def app(self, id_):
        detail = self.api(f"apps/{id_}")
        if detail["etat"] != "prete":
            journal = self.api(f"apps/{id_}/installation")["lignes"]
            self.fail(f"{id_} : {detail['erreur']}\n" + "\n".join(journal[-40:]))
        return detail

    def lancer(self, id_, valeurs=None, jusqua=FINI):
        entree = self.app(id_)["entrees"][0]["id"]
        self.assertEqual(self.api(f"apps/{id_}/lancer", {"entree": entree, "valeurs": valeurs or {}}), {"ok": True})
        return self.attendre(id_, entree, jusqua)

    def attendre(self, id_, entree, jusqua):
        limite = time.time() + 60
        while time.time() < limite:
            etat = self.api(f"apps/{id_}/journal?entree={urllib.parse.quote(entree)}")
            if etat["etat"] in jusqua or etat["etat"] in FINI:
                break
            time.sleep(0.3)
        self.assertIn(etat["etat"], jusqua, "\n".join(etat["lignes"]))
        return etat

    def test_script_avec_formulaire(self):
        import struct
        import zlib

        detail = self.app("pixel-art")
        self.assertEqual(detail["entrees"][0]["exemples"][0]["valeurs"]["champs"], {"size": "8", "palette": "gray"})

        def bloc(type_, donnees):
            return struct.pack(">I", len(donnees)) + type_ + donnees + struct.pack(">I", zlib.crc32(type_ + donnees))
        png = (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
               + bloc(b"IDAT", zlib.compress((b"\0" + b"\xff\x80\x00" * 4) * 4)) + bloc(b"IEND", b""))
        entree = self.api("apps/pixel-art/deposer?nom=" + urllib.parse.quote("été 1.png"), png)["chemin"]
        etat = self.lancer("pixel-art", {"champs": {"input": entree, "size": "8"}}, ("termine",))
        self.assertEqual([f["nom"] for f in etat["fichiers"]], ["pixel.png"])
        self.assertIn("Enregistré : pixel.png é", etat["lignes"])

    def test_site_flask(self):
        etat = self.lancer("site-flask", jusqua=("pret",))
        self.assertEqual(OUVREUR.open(etat["url"]).read(), b"bonjour 64")  # clé secrète générée
        self.api("apps/site-flask/arreter", {})
        time.sleep(1)
        with self.assertRaises(OSError):
            OUVREUR.open(etat["url"], timeout=3)

    def test_sous_commandes(self):
        entree = self.app("salutations")["entrees"][0]
        self.assertEqual([s["nom"] for s in entree["formulaire"]["sous"]], ["hello", "bye"])  # l'action montrée sur la page d'abord
        etat = self.lancer("salutations", entree["exemples"][0]["valeurs"], ("termine",))
        self.assertEqual(etat["lignes"][1:3], ["HELLO Bob", "HELLO Bob"])

    def test_console_et_reparation(self):
        entree = self.app("quiz")["entrees"][0]["id"]
        for tour, attendu in enumerate(("erreur", "termine")):
            self.api("apps/quiz/lancer", {"entree": entree, "valeurs": {}})
            time.sleep(1)
            self.api("apps/quiz/saisie", {"entree": entree, "texte": "Kim"})
            etat = self.attendre("quiz", entree, (attendu,))
            self.assertIn("Salut Kim", etat["lignes"])
            if not tour:
                self.assertEqual((etat["panne"]["reparation"], etat["panne"]["detail"]), ("paquet", "emoji"))
                self.assertEqual(self.api("apps/quiz/reparer", {"paquet": "emoji"}), {"ok": True})

    def test_pages_ouvertes_par_le_programme(self):
        for id_, valeurs, attendu in (("page-reseau", {}, b"page du reseau"), ("page-navigateur", {"champs": {"name": "Bob"}}, b"page de Bob"),
                                      ("page-muette", {}, b"page muette"), ("option-web", {}, b"page web")):
            with self.subTest(id_):
                etat = self.lancer(id_, valeurs, ("pret",))
                self.assertEqual(OUVREUR.open(etat["url"], timeout=5).read(), attendu)
                self.assertTrue(etat["integrable"])
                self.api(f"apps/{id_}/arreter", {"entree": self.app(id_)["entrees"][0]["id"]})
        self.assertEqual(self.app("option-web")["entrees"][0]["genre"], "web")

    def test_site_qui_a_change(self):
        etat = self.lancer("profil-lecteur", {"champs": {"username": "bob"}}, ("erreur",))
        self.assertEqual(etat["panne"]["reparation"], "remplacer")
        self.assertIn("exemple.com", etat["panne"]["message"])

    def test_code_cache_refuse(self):
        detail = self.api("apps/code-cache")
        self.assertEqual(detail["etat"], "echec")
        self.assertIn("main.py", detail["erreur"])
        self.assertFalse((self.dossier / "apps/code-cache/env").exists())

    def test_serveur_exige_annonce_avant_d_installer(self):
        detail = self.api("apps/avec-serveur")
        self.assertEqual(detail["etat"], "echec")
        self.assertIn("MongoDB", detail["erreur"])
        self.assertFalse((self.dossier / "apps/avec-serveur/env").exists())

    def test_postgresql_fourni(self):
        self.assertEqual([c["cle"] for c in self.app("visites")["env"]], [])  # rien à régler
        comptes = []
        for _ in range(2):
            etat = self.lancer("visites", jusqua=("pret",))
            nom, avant = OUVREUR.open(etat["url"], timeout=30).read().decode().split()
            self.assertEqual(nom, "été")
            comptes.append(int(avant))
            self.api("apps/visites/arreter", {})
        self.assertGreater(comptes[1], comptes[0])  # les données sont restées
        self.assertEqual(self.api("apps/visites/supprimer", {}), {"ok": True})
        self.assertFalse((self.dossier / "apps/visites").exists())

    def test_milvus_fourni(self):
        for _ in range(2):  # la deuxième fois, les données sont déjà là
            etat = self.lancer("memoire")
            self.assertIn("trouvé : vélo 2", "\n".join(etat["lignes"]))

    def test_postgresql_pour_node(self):
        etat = self.lancer("carnet", jusqua=("pret",))
        self.assertEqual(OUVREUR.open(etat["url"], timeout=30).read().decode(), "carnet : prêt")
        self.api("apps/carnet/arreter", {})

    def test_postgresql_nom_impossible_a_deviner(self):
        for _ in range(4):
            etat = self.lancer("boutique")
            if etat["etat"] == "termine":
                break
            self.assertEqual((etat["panne"] or {}).get("reparation"), "relancer", etat["lignes"])
        self.assertIn("ouvert par marchand", "\n".join(etat["lignes"]))

    def test_whereme_fournie_avec_juice_maker(self):
        self.assertEqual((self.app("whereme")["nom"], self.app("whereme")["cadre"]), ("WhereMe", "JuiceMaker"))
        self.assertEqual([e["genre"] for e in self.app("whereme")["entrees"]], ["web"])
        adresse = self.lancer("whereme", jusqua=("pret",))["url"].rstrip("/")

        def demander(chemin, corps, **entetes):
            requete = urllib.request.Request(adresse + chemin, data=corps, headers=entetes)
            try:
                return json.loads(OUVREUR.open(requete, timeout=60).read())
            except urllib.error.HTTPError as erreur:
                return erreur.code
        self.assertIn("Mes photos", OUVREUR.open(adresse).read().decode())
        self.assertEqual(demander("/api/pseudos", b'{"pseudos":"nasa"}'), 400)  # un autre site n'a pas le droit
        self.assertEqual(demander("/api/pseudos", b"{}", Host="mechant.example"), 403)
        self.assertEqual(demander("/api/photo", b"pas une photo", **{"X-WhereMe": "1"}), 400)
        self.assertEqual(demander("/api/lire", b"pas une photo", **{"X-WhereMe": "1"}), 400)
        cle = demander("/api/photo", b"\xff\xd8 la photo", **{"X-WhereMe": "1"})["cle"]
        self.assertEqual(OUVREUR.open(f"{adresse}/envoi/photo.jpg?cle={cle}").read(), b"\xff\xd8 la photo")
        self.assertEqual([demander(f"/envoi/{quoi}", None) for quoi in ("photo.jpg", "google?cle=x", "bing?cle=")], [404] * 3)
        self.assertEqual(demander("/api/pseudos", b'{"pseudos":"@nasa, a/../b","nombre":5,"variantes":["nasa_"]}', **{"X-WhereMe": "1"}), {"pseudos": ["nasa"]})
        limite = time.time() + 80
        while (bilan := demander("/api/bilan", None))["etat"] == "en cours" and time.time() < limite:
            time.sleep(1)
        self.assertEqual((bilan["etat"], bilan["fait"]), ("fini", bilan["total"]), bilan["erreur"])
        reseaux = {g["nom"]: g for g in bilan["pseudos"][0]["grands"]}
        self.assertLessEqual({"Instagram", "TikTok", "Snapchat", "Facebook", "X (Twitter)"}, set(reseaux))
        self.assertNotEqual(reseaux["Facebook"]["etat"], "rien")
        self.assertTrue(any(g["etat"] == "trouve" for g in reseaux.values()), reseaux)
        self.api("apps/whereme/arreter", {})

    def test_page_statique(self):
        self.assertIn(b"coucou", OUVREUR.open(self.lancer("page", jusqua=("pret",))["url"]).read())

    def test_node(self):
        self.assertIn(b"salut de node", OUVREUR.open(self.lancer("serveur-node", jusqua=("pret",))["url"]).read())

    def test_securite(self):
        for entetes in ({}, {"X-Juice": "faux"}, {"X-Juice": self.jeton, "Host": "mechant.example"}):
            with self.assertRaises(urllib.error.HTTPError) as erreur:
                OUVREUR.open(urllib.request.Request(self.adresse + "/api/apps", headers=entetes))
            self.assertEqual(erreur.exception.code, 403)
            erreur.exception.close()
        reponse = self.api("apps/page/fichier?chemin=" + urllib.parse.quote("../juice.json"))
        self.assertIn("n'appartient pas", reponse["erreur"])
        self.assertNotIn(self.jeton.encode(), OUVREUR.open(self.adresse + "/").read())

    def test_z_suppression(self):
        self.lancer("page", jusqua=("pret",))
        self.assertEqual(self.api("apps/page/supprimer", {}), {"ok": True})
        self.assertFalse((self.dossier / "apps/page").exists())

    @unittest.skipUnless(os.environ.get("JUICE_TEST_RELEASE"), "interroge l'API GitHub")
    def test_chercher_et_installer(self):
        resultat = self.api("chercher?q=" + urllib.parse.quote("télécharger des vidéos"))
        if "GitHub limite" in resultat.get("erreur", ""):
            self.skipTest(resultat["erreur"])
        self.assertIn("yt-dlp/yt-dlp", [f["depot"] for f in resultat["resultats"]])
        app = self.api("installer", {"depot": "gabrielecirulli/2048"})
        limite = time.time() + 60
        while self.api(f"apps/{app['id']}")["etat"] == "installation" and time.time() < limite:
            time.sleep(0.5)
        self.assertEqual(self.app(app["id"])["depot"], "gabrielecirulli/2048")

    @unittest.skipUnless(os.environ.get("JUICE_TEST_RELEASE") and os.name == "nt", "ouvre un setup Windows")
    def test_logiciel_publie_en_setup(self):
        app = self.api("installer", {"depot": "pot-app/pot-desktop"})
        limite = time.time() + 120
        while self.api(f"apps/{app['id']}")["etat"] == "installation" and time.time() < limite:
            time.sleep(1)
        entree = self.app(app["id"])["entrees"][0]
        self.assertEqual((entree["titre"], entree["genre"]), ("Pot", "bureau"))
        self.api(f"apps/{app['id']}/lancer", {"entree": entree["id"], "valeurs": {}})
        time.sleep(4)
        etat = self.api(f"apps/{app['id']}/journal?entree={urllib.parse.quote(entree['id'])}")
        self.assertNotIn(etat["etat"], FINI, "\n".join(etat["lignes"]))

    def test_corps_non_lu(self):
        """Un clic sur « Réessayer » ne doit pas abîmer la demande suivante de la même connexion."""
        connexion = http.client.HTTPConnection(self.adresse.split("//")[1], timeout=20)
        for methode, chemin, corps in (("POST", "apps/page/reinstaller", "{}"), ("GET", "apps", None)):
            connexion.request(methode, "/api/" + chemin, corps, {"X-Juice": self.jeton})
            self.assertNotIn("erreur", json.loads(connexion.getresponse().read()))
        connexion.close()
        limite = time.time() + 30
        while self.api("apps/page")["etat"] == "installation" and time.time() < limite:
            time.sleep(0.3)
        self.app("page")

    @unittest.skipUnless(os.environ.get("JUICE_TEST_RELEASE") or os.environ.get("JUICE_EXE"), "télécharge le traducteur")
    def test_traduction(self):
        textes = self.api("traduire", {"textes": ["Upload your photo with `--fast`.", "Submit"]})
        self.assertRegex(textes.get("textes", [str(textes)])[0], "photo.*`--fast`")
        self.assertEqual(textes["textes"][1], "Envoyer")
        if os.environ.get("JUICE_EXE"):  # livré dans le Setup : rien n'a été téléchargé
            self.assertFalse((self.dossier / "data/traduction/env").exists())

    @unittest.skipUnless(os.environ.get("JUICE_TEST_RELEASE"), "interroge l'API GitHub")
    def test_projet_a_compiler(self):
        zip_ = urllib.request.urlopen("https://codeload.github.com/sharkdp/fd/zip/HEAD", timeout=60).read()
        self.api("importer?nom=fd-master.zip", zip_)
        limite = time.time() + 90
        while time.time() < limite and self.api("apps/fd")["etat"] == "installation":
            time.sleep(1)
        entree = self.app("fd")["entrees"][0]
        self.assertGreater(len(entree["formulaire"]["champs"]), 10)
        etat = self.lancer("fd", {"champs": {}, "libre": "--version"}, ("termine",))
        self.assertRegex("\n".join(etat["lignes"]), r"fd \d+\.\d+")


if __name__ == "__main__":
    unittest.main()
