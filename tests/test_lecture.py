"""Analyse, formulaires et lecture de la page GitHub : rapide, sans réseau."""

import ast
import importlib.util
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]
os.environ.setdefault("JUICE_RACINE", tempfile.mkdtemp())

from juicemaker import analyse, formulaires, installation, lecture, version_prete  # noqa: E402
from juicemaker.outils import ErreurJuice  # noqa: E402
from projets import CLICK, IMAGE, PROJETS  # noqa: E402


class Base(unittest.TestCase):
    def projet(self, fichiers: dict, nom="projet") -> Path:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        racine = Path(dossier.name) / nom
        for chemin, contenu in fichiers.items():
            (racine / chemin).parent.mkdir(parents=True, exist_ok=True)
            (racine / chemin).write_text(contenu, encoding="utf-8")
        return racine


class TestAnalyse(Base):
    def test_reglages_selon_le_pc(self):
        from unittest import mock
        from juicemaker import installation
        projet = self.projet({"tex/raster/setup.py": "from torch.utils.cpp_extension import CUDAExtension\n"}, "trois-d")
        champ = lambda cle, genre, defaut: dict(cle=cle, genre=genre, defaut=defaut, requis=False)
        for carte, attendu in ((None, {"device": "cpu", "disable_tex": True}), ("nvidia-smi", {"disable_tex": True})):
            app = mock.Mock(projet=projet, infos=dict(avertissements=[], valeurs={}, entrees=[dict(id="a", genre="web", formulaire=dict(
                champs=[champ("device", "texte", "cuda"), champ("disable_tex", "bascule", False), champ("port", "entier", 8080)]))]))
            with mock.patch.object(installation.shutil, "which", return_value=carte):
                installation.regler_selon_le_pc(app)
            self.assertEqual(app.infos["valeurs"]["a"]["champs"], attendu)
            self.assertEqual(any("NVIDIA" in n for n in app.infos["avertissements"]), carte is None)

    def test_versions_a_la_date_du_projet(self):
        from juicemaker.installation import options_epoque
        self.assertEqual(options_epoque("2025-10-28", "3.11")[:2], ["--exclude-newer", "2025-10-29"])
        self.assertEqual(options_epoque("2019-01-05", "3.11")[1], "2023-06-01")
        self.assertIn("torch=false", options_epoque("2025-10-28", "3.11"))
        for date in ("", "n'importe quoi", "2999-01-01"):
            self.assertEqual(options_epoque(date, "3.11"), [])

    def test_site_qui_a_change(self):
        from juicemaker.execution import site_change
        projet = self.projet({"core/lit.py": "import requests\nU = 'https://www.tiktok.com/@x'  # https://github.com/a/b\n",
                              "calcul.py": "x = []\n"}, "lecteur")
        pile = 'Traceback (most recent call last):\n  File "%s", line 64, in lit\n    a[0]\n    ~^^^\n%s'
        lit = projet / "core/lit.py"
        for erreur in ("IndexError: list index out of range", "KeyError: 'props'", "json.decoder.JSONDecodeError: Expecting value",
                       "AttributeError: 'NoneType' object has no attribute 'text'"):
            message = site_change(pile % (lit, erreur), projet, "2020-05-01")
            self.assertIn("tiktok.com", message, erreur)
            self.assertIn("2020", message)
        self.assertEqual(site_change(pile % (lit, "KeyError: 'API_TOKEN'"), projet), "")
        self.assertEqual(site_change(pile % (lit, "ValueError: non"), projet), "")
        self.assertEqual(site_change(pile % (projet / "calcul.py", "IndexError: vide"), projet), "")
        self.assertEqual(site_change("IndexError: sans pile", projet), "")

    def test_etat_annonce_en_dernier(self):
        import io
        import threading
        from unittest import mock
        from juicemaker.execution import Execution
        e = Execution.__new__(Execution)
        e.__dict__.update(processus=mock.Mock(stdout=io.BytesIO(b"x\n"), wait=lambda: 1), entree=dict(genre="console"), url="", _candidats=[],
                          lignes=[""], retirees=0, _verrou=threading.Lock(), _retour_chariot=False, arret_demande=False, avant={}, etat="demarrage")
        vus = []
        e._diagnostiquer = lambda: vus.append(e.etat) or dict(message="cause")
        e._nouveaux_fichiers = lambda: vus.append(e.etat) or ["a"]
        e._lire()
        self.assertEqual((vus, e.etat, e.panne, e.fichiers), (["demarrage"] * 2, "erreur", dict(message="cause"), ["a"]))

    def test_compte_exige(self):
        from juicemaker.lecture import compte_exige
        self.assertEqual(compte_exige("# X\nCollects data with SerpAPI and Apify.\n- SerpAPI key (required)\n- Apify API token (optional)\n"), "SerpAPI")
        self.assertEqual(compte_exige("# X\nCollects data with SerpAPI and Apify.\nGet an API key from SerpAPI and Apify.\n"), "SerpAPI et Apify")
        self.assertEqual(compte_exige("# Météo\nYou need an API key to use this app.\n"), "un service en ligne")
        for libre in ("# X\nWorks with Apify.\n", "# X\nNo API key is required.\n", "# Chat\nYou need an OpenAI API key.\n",
                      "# X\nYou don't need an API key.\n", "# X\n" + "texte\n" * 2000 + "This site requires an access token. You need an API key.\n"):
            self.assertEqual(compte_exige(libre), "", libre[:60])

    def test_pages_annoncees(self):
        from unittest import mock
        from juicemaker import execution
        with mock.patch.object(execution.outils, "adresse_du_pc", lambda ip: ip in ("192.168.1.20", "172.20.0.5")):
            pages = execution.pages_annoncees
            self.assertEqual(pages("Network: http://192.168.1.20:8501"), ["http://127.0.0.1:8501/", "http://192.168.1.20:8501/"])
            self.assertEqual(pages("Listening on 172.20.0.5:3000."), ["http://127.0.0.1:3000/", "http://172.20.0.5:3000/"])
            self.assertEqual(pages("http://localhost:7860/?a=1, http://0.0.0.0:80/x"), ["http://localhost:7860/?a=1", "http://127.0.0.1:80/x"])
            self.assertEqual(pages("ouvre https://localhost/"), ["https://localhost:443/"])
            for rien in ("http://192.168.1.1:80", "localhost", "postgres://localhost:5432/db", "moi@127.0.0.1:22", "version 10.0.0.1", "https://github.com:443/a"):
                self.assertEqual(pages(rien), [], rien)

    def test_equivalent_gratuit(self):
        from juicemaker.lecture import compte_exige, equivalent_gratuit, paquets_cites
        self.assertEqual(paquets_cites("flask\nhikerapi==1.8.1  # x\n# shodan\nmy-replicate\n"), {"hikerapi"})
        page = "# Outil\n" + "texte\n" * 700 + "Paste a [HikerAPI](https://hikerapi.com) key.\n"
        self.assertEqual((compte_exige(page), compte_exige(page, {"hikerapi"})), ("", "HikerAPI"))
        for texte in ("Instagram OSINT tool", "TikTok profile scraper", "Find Twitter usernames", "Facebook accounts intelligence", "Snapchat username search"):
            self.assertEqual(equivalent_gratuit(texte), "soxoj/maigret", texte)
        self.assertEqual(equivalent_gratuit("Download YouTube videos"), "yt-dlp/yt-dlp")
        self.assertEqual(equivalent_gratuit("The text to speech API for videos, download it"), "text to speech local")

    def test_serveurs_exiges(self):
        from juicemaker.lecture import serveurs_exiges
        base = PROJETS["avec-serveur"]
        self.assertEqual(serveurs_exiges(self.projet(base, "s1")), "MongoDB")
        self.assertEqual(serveurs_exiges(self.projet({f"src/{k}": v for k, v in base.items()}, "s2")), "MongoDB")
        self.assertEqual(serveurs_exiges(self.projet({**base, "conf.py": "URL = 'sqlite:///a.db'\n"}, "s3")), "")
        self.assertEqual(serveurs_exiges(self.projet({**base, "requirements.txt": "flask\n# pymongo\n"}, "s4")), "")
        double = {"compose.yml": "services:\n  a:\n    image: timescale/timescaledb-ha:pg17\n  b:\n    image: redis:8\n", "requirements.txt": "asyncpg\nredis\n"}
        self.assertEqual(serveurs_exiges(self.projet(double, "s5")), "TimescaleDB et Redis")
        self.assertEqual(serveurs_exiges(self.projet({**double, "compose.yml": "services:\n  b:\n    image: redis:8\n"}, "s6")), "")

    def test_serveur_manquant_dit_une_fois(self):
        """« Réessayer » après une tout autre panne ne vaut pas accord : l'avertissement doit quand même être montré."""
        import types
        from unittest import mock

        app = types.SimpleNamespace(projet=self.projet({"main.py": "print(1)\n"}, "manque"), infos={"etat": "echec", "erreur": "Python", "composants": [], "entrees": []},
                                    annulee=False, enregistrer=lambda: None, noter=lambda *_: None, avancer=mock.Mock(side_effect=installation.ErreurJuice("la suite")))
        app.infos["langage"] = "C"
        app.infos["depot"] = "a/b"
        erreurs = []
        with mock.patch.object(lecture, "serveurs_exiges", return_value="MongoDB"):
            for _ in range(2):
                installation.installer(app)
                erreurs.append(app.infos["erreur"])
        self.assertIn("MongoDB", erreurs[0])
        self.assertEqual((erreurs[1], app.infos["manque"]), ("la suite", "MongoDB"))

    def test_besoin_de_milvus(self):
        from juicemaker.milvus import besoin, fichier_local
        docker = "services:\n  m:\n    image: milvusdb/milvus:v2.4.0\n"
        lire = lambda nom, **f: besoin(self.projet(f, nom))
        b = lire("m1", **{"requirements.txt": "pymilvus\n", ".env.example": "MILVUS_URI=https://x.zillizcloud.com\nMILVUS_HOST=milvus\nMILVUS_PORT=19530\nMILVUS_ADDRESS=milvus:19530\nMILVUS_TOKEN=\nMINIO_URL=a\n"})
        self.assertEqual(b, dict(port=0, variables=dict(MILVUS_URI="http://127.0.0.1:{port}", MILVUS_HOST="127.0.0.1", MILVUS_PORT="{port}", MILVUS_ADDRESS="127.0.0.1:{port}")))
        self.assertEqual(lire("m2", **{"requirements.txt": "pymilvus\n", "a.py": "c = MilvusClient('http://localhost:19530')\n"}), dict(port=19530, variables={}))
        self.assertIsNotNone(lire("m3", **{"requirements.txt": "langchain-milvus\n", "docker-compose.yml": docker}))
        self.assertIsNone(lire("m4", **{"requirements.txt": "flask\n", "docker-compose.yml": docker}))
        self.assertIsNone(lire("m5", **{"requirements.txt": "pymilvus\nqdrant-client\nweaviate-client\n", ".env.example": "VECTOR_STORE=qdrant\nMILVUS_URI=a\n"}))
        self.assertIsNotNone(lire("m6", **{"requirements.txt": "pymilvus\nqdrant-client\nweaviate-client\n", ".env.example": "VECTOR_STORE=milvus\nMILVUS_URI=http://a\n"}))
        fichier = {"requirements.txt": "pymilvus\n", "a.py": "c = MilvusClient('./demo.db')\n"}
        self.assertEqual((lire("m7", **fichier), fichier_local(self.projet(fichier, "m8"))), (None, True))

    def test_besoin_de_postgresql(self):
        from juicemaker.bases import besoin, scripts_sql
        def lire(nom, **fichiers):
            return besoin(self.projet({f.replace("__", "."): t for f, t in fichiers.items()}, nom))
        pilote = "sqlalchemy\nasyncpg\n"
        b = lire("p1", **{"requirements.txt": pilote, "app.py": "import os\nurl = os.environ['DATABASE_URL']\n",
                          ".env.example": "DATABASE_URL=postgresql+asyncpg://moi:${PASSE:-secret}@db:5432/ma-base?sslmode=require&x=1\nREDIS_URL=redis://a\n"})
        self.assertEqual(b["variables"]["DATABASE_URL"], "postgresql+asyncpg://moi:secret@127.0.0.1:{port}/ma-base?x=1")
        self.assertIn(["moi", "ma-base"], b["bases"])
        self.assertEqual((b["port"], "REDIS_URL" in b["variables"]), (0, False))
        # Rien n'est donné : on devine le bon langage, et un port écrit en dur est gardé.
        b = lire("p2", **{"requirements.txt": pilote, "app.py": "import os\nurl = os.environ['DATABASE_URL']\n"})
        self.assertEqual(b["variables"]["DATABASE_URL"], "postgresql+asyncpg://postgres:postgres@127.0.0.1:{port}/app")
        b = lire("p3", **{"requirements.txt": "psycopg2\n", "app.py": "c = connect('postgresql://jo:x@localhost:5433/jeu')\n"})
        self.assertEqual((b["port"], b["bases"][0]), (5433, ["jo", "jeu"]))
        b = lire("p4", **{"requirements.txt": "psycopg2\n", "app.py": "c = psycopg2.connect(host='localhost', database='stock', user='jo')\n"})
        self.assertIn(["jo", "stock"], b["bases"])
        b = lire("p5", **{"package.json": '{"dependencies": {"pg": "^8"}}', "compose.yml": "services:\n  db:\n    image: postgres:16\n    environment:\n"
                          "      - POSTGRES_USER=u\n      POSTGRES_DB: d\n      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}\n", "a.js": "process.env.DB_HOST; process.env.MONGO_DB_HOST"})
        self.assertEqual({k: b["variables"].get(k) for k in ("DB_HOST", "MONGO_DB_HOST", "POSTGRES_DB", "POSTGRES_PASSWORD")},
                         {"DB_HOST": "127.0.0.1", "MONGO_DB_HOST": None, "POSTGRES_DB": "d", "POSTGRES_PASSWORD": "postgres"})
        # Il sait se passer de serveur, ou n'a pas de quoi s'y connecter.
        for nom, fichiers in dict(n1={"requirements.txt": "psycopg2\n", "app.py": "connect('sqlite:///a.db')\n"}, n2={"requirements.txt": "flask\n", "app.py": "connect('postgresql://a@b/c')\n"},
                                  n3={"requirements.txt": "psycopg2\n", ".env.example": "DATABASE_URL=sqlite:///a.db\n", "app.py": "connect()\n"}).items():
            self.assertIsNone(besoin(self.projet(fichiers, nom)), nom)
        self.assertEqual([f.name for f in scripts_sql(self.projet({"db/schema.sql": "CREATE TABLE a (id int);", "mysql/init.sql": "CREATE TABLE b (id int AUTO_INCREMENT);"}, "s9"))], ["schema.sql"])

    def test_panne_de_l_app_faite_pour_linux(self):
        import types
        from juicemaker.execution import Execution
        def panne(projet, fin):
            faux = types.SimpleNamespace(lignes=[fin], serveurs=None, app=types.SimpleNamespace(projet=projet, infos={}))
            return Execution._diagnostiquer(faux)
        simple, serveur = self.projet({"a.py": "1\n"}, "l1"), self.projet(PROJETS["avec-serveur"], "l2")
        erreur = "NameError: name 'BaseApplication' is not defined"
        self.assertIn("Linux", panne(simple, erreur)["message"])
        self.assertIn("Linux", panne(simple, "ModuleNotFoundError: No module named 'fcntl'")["message"])
        self.assertIn("MongoDB", panne(serveur, erreur)["message"])
        self.assertEqual(panne(serveur, "ModuleNotFoundError: No module named 'six'")["reparation"], "paquet")

    def test_apps_fournies(self):
        import types
        from unittest import mock
        from juicemaker import installation, outils, serveur
        def ouvrir(preferences={}):
            faux = types.SimpleNamespace(apps={}, preferences=dict(preferences), installees=[])
            faux.installer = lambda app: faux.installees.append(app.id)
            return faux
        apps = Path(tempfile.mkdtemp())
        with mock.patch.object(installation, "APPS", apps), mock.patch.object(serveur, "APPS", apps):
            premier = ouvrir()
            serveur.Atelier.preparer_integrees(premier)
            self.assertEqual(premier.installees, ["whereme"])
            app = premier.apps["whereme"]
            app.infos["etat"], premier.installees = "prete", []
            (app.projet / "page.html").write_text("vieille version")
            serveur.Atelier.preparer_integrees(premier)
            self.assertEqual(premier.installees, [])  # la page change, pas les dépendances
            self.assertIn("WhereMe", (app.projet / "page.html").read_text("utf-8"))
            (app.projet / "requirements.txt").write_text("maigret==0.1")
            serveur.Atelier.preparer_integrees(premier)
            self.assertEqual(premier.installees, ["whereme"])
            supprimee = ouvrir({"retirees": ["whereme"]})
            serveur.Atelier.preparer_integrees(supprimee)
            self.assertEqual(supprimee.apps, {})
            a_moi = ouvrir()
            a_moi.apps["whereme"] = types.SimpleNamespace(infos={"etat": "prete"})
            serveur.Atelier.preparer_integrees(a_moi)
            self.assertEqual(a_moi.installees, [])

    def test_variantes_de_pseudo(self):
        sys.path.insert(0, str(Path(__file__).parent.parent / "juicemaker/integrees/whereme"))
        from variantes import morceaux, variantes
        self.assertEqual(morceaux("LeoGamer.fr"), ["leo", "gamer", "fr"])
        v = variantes("jnx_90")
        self.assertEqual(v[:3], ["jnx.90", "jnx90", "jnx-90"])
        self.assertLessEqual({"jn_90", "jnx_1990", "jnx1990", "jnx", "jnx90_", "90jnx"}, set(v))
        self.assertIn("kimany", variantes("k1many"))
        self.assertIn("leo.gamer", variantes("LeoGamer"))
        self.assertIn("max_07", variantes("max_2007"))
        for pseudo in ("jnx_90", "a", "12345", "__", "k1many", "éloïse", "x.y.z", "a_b"):
            liste = variantes(pseudo)
            self.assertEqual(len(liste), len(set(liste)))
            self.assertNotIn(pseudo, liste)
            self.assertTrue(all(3 <= len(x) <= 30 and x[0] != "." and x[-1] != "." for x in liste), liste)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "demande Pillow")
    def test_meme_photo(self):
        import io
        import random
        from PIL import Image, ImageDraw
        sys.path.insert(0, str(Path(__file__).parent.parent / "juicemaker/integrees/whereme"))
        import photos

        def scene(graine):
            hasard, image = random.Random(graine), Image.new("RGB", (640, 800), "white")
            dessin = ImageDraw.Draw(image)
            for _ in range(60):
                x, y, r = hasard.randrange(640), hasard.randrange(800), hasard.randrange(30, 150)
                dessin.ellipse((x - r, y - r, x + r, y + r), fill=tuple(hasard.randrange(256) for _ in range(3)))
            return image

        def jpeg(image, qualite=90):
            sortie = io.BytesIO()
            image.save(sortie, "JPEG", quality=qualite)
            return sortie.getvalue()
        miennes = photos.decoupes(jpeg(scene(1)))
        profil = lambda image: photos.empreinte(photos.ouvrir(jpeg(image, 60)))
        self.assertTrue(photos.meme_photo(profil(scene(1).crop((0, 80, 640, 720)).resize((150, 150))), miennes))
        self.assertTrue(photos.meme_photo(profil(scene(1).crop((100, 200, 540, 640)).resize((96, 96))), miennes))
        for autre in range(2, 12):
            self.assertFalse(photos.meme_photo(profil(scene(autre).crop((0, 80, 640, 720)).resize((150, 150))), miennes))
        self.assertEqual(photos.decoupes(jpeg(Image.new("RGB", (300, 300), "gray"))), [])
        self.assertFalse(photos.meme_photo(None, miennes))
        for interdit in ("http://example.com/a.jpg", "https://127.0.0.1/a.jpg", "https://192.168.1.1/a.jpg", "https://localhost/", "file:///etc/passwd"):
            self.assertFalse(photos.publique(interdit), interdit)

    def test_code_cache(self):
        from juicemaker.installation import code_cache
        cache = "_=lambda x:__import__('zlib').decompress(__import__('base64').b64decode(x[::-1]));\nexec((_)(b'" + "aB3/" * 300 + "'))\n"
        self.assertEqual(code_cache(self.projet({"a.py": "print(1)\n", "outil/install.py": cache}, "cache")), "outil/install.py")
        honnete = "import base64\nLOGO = base64.b64decode('" + "aB3/" * 900 + "')\n"
        self.assertEqual(code_cache(self.projet({"a.py": honnete, "setup.py": "exec(open('version.py').read())\n"}, "honnete")), "")

    def test_extension_d_un_autre_logiciel(self):
        r = analyse.analyser(self.projet({"addon.py": "import bpy\nif __name__ == '__main__':\n    bpy.x()\n",
                                          "app.py": "import gradio as gr\ngr.Interface(str, 'text', 'text').launch()\n"}, "addon"))
        self.assertEqual([e["id"] for e in r["entrees"]], ["app.py"])
        self.assertNotIn("bpy", r["composants"][0]["imports"])

    def test_genres(self):
        attendus = {"pixel-art": "formulaire", "site-flask": "web", "salutations": "formulaire", "quiz": "console",
                    "page": "web", "serveur-node": "web"}
        for nom, genre in attendus.items():
            with self.subTest(nom):
                resultat = analyse.analyser(self.projet(PROJETS[nom], nom))
                self.assertEqual(resultat["entrees"][0]["genre"], genre)

    def test_interface_web_avant_les_scripts(self):
        r = analyse.analyser(self.projet({
            "webui.py": "import gradio as gr\ngr.Interface(str, 'text', 'text').launch()",
            "train.py": "import argparse\nif __name__ == '__main__':\n    argparse.ArgumentParser().parse_args()",
            "setup.py": "from setuptools import setup\nsetup()",
        }))
        self.assertEqual([e["id"] for e in r["entrees"]], ["webui.py", "train.py"])

    def test_dependances_deduites_des_imports(self):
        r = analyse.analyser(self.projet({"main.py": "import cv2, os, aide\nprint(1)", "aide.py": "import yaml"}))
        self.assertEqual(r["composants"][0]["imports"], ["cv2", "yaml"])

    def test_backend_et_frontend(self):
        r = analyse.analyser(self.projet({
            "backend/requirements.txt": "flask", "backend/app.py": "from flask import Flask\napp = Flask(__name__)\napp.run()",
            "frontend/package.json": '{"scripts": {"dev": "vite"}, "devDependencies": {"vite": "5"}}',
        }))
        self.assertEqual(r["entrees"][0]["cadre"], "Vite")
        self.assertEqual(r["entrees"][0]["compagnon"], "app.py")

    def test_projet_compile(self):
        r = analyse.analyser(self.projet({"Cargo.toml": "", "src/main.rs": ""}))
        self.assertEqual((r["entrees"], r["langage"]), ([], "Rust"))

    def test_versions_python(self):
        for contrainte, version, attendu in [
            (">=3.9,<3.13", "3.11", True), ("^3.10", "3.9", False), (">3.10", "3.10", False), ("<3.11", "3.11", False),
            ("==3.10.*", "3.10", True), (">= 3.8", "3.12", True), ("<3.12.4", "3.12", True), ("", "3.11", True)]:
            self.assertEqual(analyse.compatible(version, contrainte), attendu, (contrainte, version))

    def test_ia_seulement_si_necessaire(self):
        principal = "from openai import OpenAI\nOpenAI()\n"
        facultatif = "try:\n    import openai\nexcept ImportError:\n    openai = None\nprint(1)\n"
        self.assertTrue(analyse.analyser(self.projet({"main.py": principal}))["ia"])
        self.assertFalse(analyse.analyser(self.projet({"main.py": facultatif}))["ia"])

    def test_secrets_internes(self):
        r = analyse.analyser(self.projet({"main.py": "print(1)", ".env.example":
                                          "SECRET_KEY=x\nJWT_SECRET=\nGOOGLE_CLIENT_SECRET=\nOPENAI_API_KEY=sk-xxx"}))
        self.assertEqual([c["cle"] for c in r["env"] if c["interne"]], ["SECRET_KEY", "JWT_SECRET"])


class TestFormulaires(Base):
    def test_argparse_vers_commande(self):
        f = formulaires.champs_depuis_code(ast.parse(IMAGE))
        self.assertEqual([c["genre"] for c in f["champs"]], ["fichier", "sortie", "entier", "choix", "bascule"])
        commande = formulaires.arguments(f, {"champs": {"input": "a b.png", "size": "16", "palette": "gray", "invert": True}})
        self.assertEqual(commande, ["a b.png", "--palette", "gray", "--invert"])
        with self.assertRaisesRegex(ValueError, "Il manque"):
            formulaires.arguments(f, {})
        with self.assertRaisesRegex(ValueError, "nombre"):
            formulaires.arguments(f, {"champs": {"input": "a", "size": "gros"}})

    def test_valeur_negative_et_arguments_libres(self):
        f = formulaires.formulaire(dict(options=[dict(options=["--x"], nom="x", type="float")]))
        self.assertEqual(formulaires.arguments(f, {"champs": {"x": "-2,5"}, "libre": '--y "un deux" C:\\a'}),
                         ["--x=-2.5", "--y", "un deux", "C:\\a"])

    def test_aide(self):
        f = formulaires.champs_depuis_aide(
            "Usage: outil [options] <fichier>\n\nOptions:\n  -p, --port <n>   port (default: 80)\n"
            "  --verbose        parle\n  -h, --help       aide\n\nCommands:\n  build [opts]  construit\n")
        self.assertEqual([(c["cle"], c["genre"]) for c in f["champs"]],
                         [("fichier", "fichier"), ("port", "texte"), ("verbose", "bascule")])
        self.assertEqual([s["nom"] for s in f["sous"]], ["build"])


class TestPageGithub(Base):
    def test_etapes(self):
        racine = self.projet({"scripts/download_models.py": "", "requirements-extra.txt": ""})
        page = """
## Install
```bash
$ pip install -U monprojet[cpu,cli]
$ pip install einops "timm>=0.9" && pip install onnxruntime-gpu
pip install torch --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements-extra.txt
pip install <something>
python scripts/download_models.py --small
python -m spacy download en_core_web_sm
wget https://exemple.org/a/modele.pth -P weights
wget https://exemple.org/x.pth -P ../../ailleurs
curl https://exemple.org/install.sh | bash
rm -rf /
```
## Development
```
pip install sphinx
```
"""
        e = lecture.etapes_installation(page, racine, "monprojet")
        self.assertEqual(e["paquets"], ["einops", "timm>=0.9"])
        self.assertEqual(e["extras"], ["cli", "cpu"])
        self.assertEqual(e["fichiers"], ["requirements-extra.txt"])
        self.assertEqual(e["telechargements"], [dict(url="https://exemple.org/a/modele.pth", chemin="weights/modele.pth")])
        self.assertEqual(e["python"], [["scripts/download_models.py", "--small"], ["-m", "spacy", "download", "en_core_web_sm"]])

    def test_exemples_remplissent_le_formulaire(self):
        entree = dict(id="pixelize.py", titre="pixelize.py", fichier="pixelize.py",
                      formulaire=formulaires.champs_depuis_code(ast.parse(IMAGE)))
        page = PROJETS["pixel-art"]["README.md"] + "\n| Option | Info |\n|---|---|\n| `--invert` | Swap dark and light |\n"
        lecture.adapter(entree, page, Path("."))
        self.assertEqual(entree["exemples"][0]["valeurs"]["champs"], {"size": "8", "palette": "gray"})
        champs = {c["cle"]: c for c in entree["formulaire"]["champs"]}
        self.assertTrue(champs["size"]["vedette"])
        self.assertEqual(champs["invert"]["aide"], "Swap dark and light")

    def test_depot_et_apercu(self):
        page = "![b](https://img.shields.io/x.png)\n![s](https://github.com/moi/outil/blob/main/shot.png)\ngit clone https://github.com/moi/outil.git"
        self.assertEqual(lecture.depot(page, "Outil"), "moi/outil")
        self.assertEqual(lecture.apercu(page, Path(".")), "https://raw.githubusercontent.com/moi/outil/main/shot.png")


class TestInstallation(Base):
    def test_zip_piege(self):
        dossier = self.projet({"x": ""})
        archive = dossier / "piege.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("a/../../evade.txt", "x")
        (dossier / "sortie").mkdir()
        with self.assertRaisesRegex(ErreurJuice, "dangereux"):
            installation.decompresser(archive, dossier / "sortie")
        archive.write_text("pas un zip")
        with self.assertRaisesRegex(ErreurJuice, "valide"):
            installation.decompresser(archive, dossier / "sortie")

    def test_requirements_sans_git(self):
        texte = "outil @ git+https://github.com/a/outil.git@v1\n-e git+https://github.com/a/b#egg=b\nnumpy @ file:///tmp/x\nflask==2 # web"
        self.assertEqual(installation.nettoyer_requirements(texte, avec_git=False).splitlines(), [
            "outil @ https://github.com/a/outil/archive/v1.zip", "b @ https://github.com/a/b/archive/HEAD.zip",
            "numpy", "flask==2 # web"])

    def test_choix_de_la_version_prete(self):
        noms = ["x-x86_64-pc-windows-msvc.zip", "x-x86_64-pc-windows-msvc.zip.sha256", "x-aarch64-pc-windows-msvc.zip",
                "x-i686-pc-windows-msvc.zip", "x-setup.exe", "x-x86_64-unknown-linux-musl.tar.gz", "x-darwin-arm64.zip"]
        fichiers = [{"name": n} for n in noms]
        self.assertEqual(version_prete.choisir(fichiers, "windows", "x64")[0]["name"], noms[0])
        self.assertEqual(version_prete.choisir(fichiers, "windows", "arm64")[0]["name"], noms[2])
        self.assertEqual(version_prete.choisir(fichiers, "linux", "x64")[0]["name"], noms[5])
        self.assertEqual(version_prete.choisir(fichiers, "windows", "x64")[-1]["name"], "x-setup.exe")
        self.assertEqual(version_prete.choisir([{"name": "x-darwin.zip"}], "windows", "x64"), [])
        for noms in (["HandBrake-1.9-x86_64-Win_GUI.zip", "HandBrakeCLI-1.9-win-x86_64.zip"], ["ShareX-22-portable-x64.zip", "ShareX-22-setup-x64.exe"]):
            self.assertEqual(version_prete.choisir([{"name": n} for n in reversed(noms)], "windows", "x64")[0]["name"], noms[0])
        premier = lambda *noms: next((f["name"] for f in version_prete.choisir([{"name": n} for n in noms], "windows", "x64")), None)
        self.assertEqual(premier("engine-sim-build_0_1_11a.zip"), "engine-sim-build_0_1_11a.zip")  # ne dit pas son système
        self.assertEqual(premier("a-0.27-windows-x64.exe", "a-0.27-windows-x64.nsis.exe", "a-0.27-macos-x64.zip"), "a-0.27-windows-x64.nsis.exe")
        self.assertIsNone(premier("outil-linux-x64.zip", "outil-macos.zip"))


class TestSonde(Base):
    def test_click(self):
        self.assertEqual([c["cle"] for c in formulaires.champs_depuis_code(ast.parse(CLICK))["champs"]], ["name", "count", "shout"])


if __name__ == "__main__":
    unittest.main()
