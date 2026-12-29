"""Juice Maker se met à jour tout seul. Avec JUICE_EXE et JUICE_SETUP (Windows), une vraie mise à jour est installée."""

import functools
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
DOSSIER = Path(tempfile.gettempdir()) / f"juice maj é {secrets.token_hex(4)}"
RELEASES = DOSSIER / "releases"
RELEASES.mkdir(parents=True)


class Muet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


SERVEUR = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Muet, directory=str(RELEASES)))
threading.Thread(target=SERVEUR.serve_forever, daemon=True).start()
os.environ.update(JUICE_RACINE=str(DOSSIER / "racine"), JUICE_MISES_A_JOUR=f"http://127.0.0.1:{SERVEUR.server_address[1]}")
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
from juicemaker import __version__, mise_a_jour as module, outils  # noqa: E402


def publier(version, setup: bytes, empreinte=None):
    (RELEASES / "latest/download").mkdir(parents=True, exist_ok=True)
    (RELEASES / f"download/v{version}").mkdir(parents=True, exist_ok=True)
    (RELEASES / f"download/v{version}" / module.SETUP).write_bytes(setup)
    (RELEASES / "latest/download/version.json").write_text(json.dumps(dict(version=version, sha256=empreinte or hashlib.sha256(setup).hexdigest())))


class TestMiseAJour(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(module.DOSSIER, ignore_errors=True)
        shutil.rmtree(RELEASES / "latest", ignore_errors=True)
        self.maj = module.MiseAJour()

    def test_telechargement(self):
        with self.assertRaises(outils.ErreurJuice):  # rien de publié, ou pas d'internet
            self.maj.verifier()
        for ancienne in ("0.0.0", __version__):
            publier(ancienne, b"vieux")
            self.assertFalse(self.maj.verifier())
        publier("0.0.10", b"abime", "0" * 64)
        with self.assertRaisesRegex(outils.ErreurJuice, "abîmé"):
            self.maj.verifier()
        self.assertEqual(self.maj.etat(), dict(version="", etape=""))
        for piege in ("../../1.0", "1", "", "2.0-beta"):
            (RELEASES / "latest/download/version.json").write_text(json.dumps(dict(version=piege, sha256="0" * 64)))
            with self.assertRaisesRegex(outils.ErreurJuice, "illisible"):
                self.maj.verifier()
        publier("0.0.10", b"neuf")  # 10 est après 9 et 1
        self.assertTrue(self.maj.verifier())
        self.assertEqual(self.maj.etat()["version"], "0.0.10")
        shutil.rmtree(RELEASES / "download/v0.0.10")
        self.assertTrue(self.maj.verifier())  # déjà là : pas de second téléchargement

    def test_installation(self):
        publier("9.9.9", b"neuf")
        self.maj.verifier()
        with mock.patch.object(module.subprocess, "Popen") as lancer:
            self.assertTrue(self.maj.a_l_ouverture())
            self.assertIn(f"/APRES={os.getpid()}", lancer.call_args.args[0])
            self.assertFalse(self.maj.a_l_ouverture())  # le Setup n'a pas marché : l'app s'ouvre quand même
            self.assertEqual(self.maj.etat()["version"], "9.9.9")  # et le bouton reste
            self.assertTrue(self.maj.installer())
            lancer.side_effect = OSError("bloqué")
            self.assertFalse(self.maj.installer())
            (module.DOSSIER / module.SETUP).write_bytes(b"modifie")
            self.assertFalse(self.maj.installer())
        self.assertEqual(self.maj.etat()["version"], "")
        self.maj.verifier()
        with mock.patch.object(module, "__version__", "9.9.9"):  # une fois installée, on n'en parle plus
            self.assertEqual(self.maj.fiche(), {})


@unittest.skipUnless(os.environ.get("JUICE_EXE") and os.environ.get("JUICE_SETUP"), "demande Juice Maker installé sous Windows")
class TestVraieMiseAJour(unittest.TestCase):
    """Le Setup proposé est le même, sous un autre numéro : une marque posée dans l'ancienne version doit disparaître."""

    def fenetre(self, sauf=""):
        limite = time.time() + 150
        while time.time() < limite:
            try:
                pages = json.loads(urllib.request.urlopen("http://127.0.0.1:9334/json", timeout=5).read())
                adresse = next(p["webSocketDebuggerUrl"] for p in pages if "127.0.0.1" in p["url"])
                if adresse != sauf:
                    return adresse
            except (OSError, StopIteration):
                pass
            time.sleep(1)
        journal = module.DOSSIER / "setup.log"
        self.fail("Juice Maker ne s'est pas rouvert\n" + (journal.read_text("utf-8", "replace")[-4000:] if journal.exists() else "pas de setup.log"))

    def test_parcours(self):
        from playwright.sync_api import sync_playwright

        exe = Path(os.environ["JUICE_EXE"])
        marque = exe.parent / "_internal/ancienne-version.txt"
        publier("9.9.9", Path(os.environ["JUICE_SETUP"]).read_bytes())
        self.addCleanup(subprocess.run, ["taskkill", "/IM", "JuiceMaker.exe", "/T", "/F"], capture_output=True)
        os.environ["JUICE_PORT_ESSAI"] = "9334"

        marque.write_text("x")
        ancien = subprocess.Popen([str(exe)])
        premiere = self.fenetre()
        with sync_playwright() as pilote:
            contextes, page = pilote.chromium.connect_over_cdp("http://127.0.0.1:9334").contexts, None
            limite = time.time() + 30
            while not page and time.time() < limite:  # la page peut être en train de se charger
                page = next((p for c in contextes for p in c.pages if "127.0.0.1" in p.url), None)
                contextes[0].pages[0].wait_for_timeout(300)
            self.assertTrue(page, "la page de Juice Maker n'est pas apparue")
            page.wait_for_selector("#maj:has-text('9.9.9')", timeout=90000)
            page.click("#maj")
            Path("captures").mkdir(exist_ok=True)
            page.screenshot(path="captures/10-mise-a-jour.png")
            page.click("dialog >> text=Mettre à jour")
            self.assertEqual(ancien.wait(timeout=40), 0)
        seconde = self.fenetre(sauf=premiere)
        self.assertFalse(marque.exists(), "l'ancienne version est toujours là")
        time.sleep(15)
        self.assertEqual(self.fenetre(), seconde, "Juice Maker se réinstalle en boucle")

        # À l'ouverture : la mise à jour qui attendait s'installe toute seule.
        subprocess.run(["taskkill", "/IM", "JuiceMaker.exe", "/T", "/F"], capture_output=True)
        time.sleep(3)
        fiche = json.loads((module.DOSSIER / "prete.json").read_text("utf-8"))
        self.assertTrue(fiche["essayee"])
        outils.ecrire_json(module.DOSSIER / "prete.json", dict(fiche, essayee=False))
        marque.write_text("x")
        self.assertEqual(subprocess.run([str(exe)], timeout=60).returncode, 0)
        self.fenetre(sauf=seconde)
        self.assertFalse(marque.exists(), "la mise à jour en attente n'a pas été installée")


if __name__ == "__main__":
    unittest.main()
