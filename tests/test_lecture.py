"""Analyse, formulaires et lecture de la page GitHub : rapide, sans réseau."""

import ast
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
        self.assertEqual(serveurs_exiges(self.projet(base, "s1")), "PostgreSQL et Milvus")
        self.assertEqual(serveurs_exiges(self.projet({f"src/{k}": v for k, v in base.items()}, "s2")), "PostgreSQL et Milvus")
        self.assertEqual(serveurs_exiges(self.projet({**base, "conf.py": "URL = 'sqlite:///a.db'\n"}, "s3")), "")
        self.assertEqual(serveurs_exiges(self.projet({**base, "requirements.txt": "flask\n# psycopg2\n"}, "s4")), "")

    def test_panne_de_l_app_faite_pour_linux(self):
        import types
        from juicemaker.execution import Execution
        def panne(projet, fin):
            faux = types.SimpleNamespace(lignes=[fin], app=types.SimpleNamespace(projet=projet, infos={}))
            return Execution._diagnostiquer(faux)
        simple, serveur = self.projet({"a.py": "1\n"}, "l1"), self.projet(PROJETS["avec-serveur"], "l2")
        erreur = "NameError: name 'BaseApplication' is not defined"
        self.assertIn("Linux", panne(simple, erreur)["message"])
        self.assertIn("Linux", panne(simple, "ModuleNotFoundError: No module named 'fcntl'")["message"])
        self.assertIn("PostgreSQL et Milvus", panne(serveur, erreur)["message"])
        self.assertEqual(panne(serveur, "ModuleNotFoundError: No module named 'six'")["reparation"], "paquet")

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


class TestSonde(Base):
    def test_click(self):
        self.assertEqual([c["cle"] for c in formulaires.champs_depuis_code(ast.parse(CLICK))["champs"]], ["name", "count", "shout"])


if __name__ == "__main__":
    unittest.main()
