"""Pilote la vraie fenêtre Windows de Juice Maker installé (JUICE_EXE). Demande : pip install playwright pillow"""

import io
import json
import os
import subprocess
import tempfile
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

CAPTURES = Path(os.environ.get("JUICE_CAPTURES", "captures"))
PAGE = """<title>Recipe box</title><body style="font:18px sans-serif;padding:40px"><h1>Welcome to your recipe box</h1>
<p>Add a recipe by clicking the button below.</p><button>Add a new recipe</button></body>"""


@unittest.skipUnless(os.environ.get("JUICE_EXE") and os.name == "nt", "demande Juice Maker installé sous Windows")
class TestFenetre(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        CAPTURES.mkdir(exist_ok=True)
        self.dossier = Path(tempfile.mkdtemp(prefix="juice fenetre "))
        self.processus = subprocess.Popen([os.environ["JUICE_EXE"]], env={
            **os.environ, "JUICE_RACINE": str(self.dossier), "JUICE_PORT_ESSAI": "9333"})
        self.addCleanup(self.processus.kill)
        self.addCleanup(lambda: print((self.dossier / "data/juice-maker.log").read_text("utf-8", "replace")[-3000:]))
        self.pilote = sync_playwright().start()
        self.addCleanup(self.pilote.stop)
        limite = time.time() + 60
        while True:
            try:
                navigateur = self.pilote.chromium.connect_over_cdp("http://127.0.0.1:9333")
                self.page = next(p for c in navigateur.contexts for p in c.pages if "127.0.0.1" in p.url)
                break
            except Exception:
                if time.time() > limite:
                    self.capture("0-echec")
                    raise
                time.sleep(1)

    def capture(self, nom):
        from PIL import ImageGrab

        time.sleep(0.8)
        ImageGrab.grab().save(CAPTURES / f"{nom}.png")

    def test_parcours(self):
        page = self.page
        page.wait_for_selector("#requete", timeout=30000)
        self.capture("1-accueil")

        journal = (self.dossier / "data/juice-maker.log").read_text("utf-8")
        adresse, jeton = json.loads(next(li for li in journal.splitlines() if '"adresse"' in li))["adresse"].split("/#")
        zip_ = io.BytesIO()
        with zipfile.ZipFile(zip_, "w") as archive:
            archive.writestr("recipe-box-main/index.html", PAGE)
            archive.writestr("recipe-box-main/README.md", "# Recipe box\n\nKeep your favourite recipes in one place.\n")
        ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def api(chemin, donnees):
            requete = urllib.request.Request(f"{adresse}/api/{chemin}", data=donnees, headers={"X-Juice": jeton})
            return json.loads(ouvreur.open(requete).read())
        api("importer?nom=recipe-box-main.zip", zip_.getvalue())
        page.click(".cube:has-text('Recipe')", timeout=30000)
        cadre = page.frame_locator("iframe")
        cadre.locator("h1").wait_for(timeout=60000)
        self.capture("2-app")
        page.click("text=Traduire en français")
        cadre.locator("h1:has-text('Bienvenue')").wait_for(timeout=150000)
        self.assertIn("recette", cadre.locator("button").inner_text())
        self.capture("3-traduite")
        page.click("text=Mes apps")

        page.fill("#requete", "enlever le fond d'une photo")
        page.click("text=Chercher")
        page.wait_for_selector(".fiche, #resultats [role=alert]", timeout=60000)
        self.capture("4-recherche")

        api("quitter", b"{}")
        self.assertEqual(self.processus.wait(timeout=30), 0)
        restes = subprocess.run(["powershell", "-NoProfile", "-Command",
                                 "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*juice fenetre*' "
                                 "-and $_.Name -ne 'powershell.exe' } | ForEach-Object Name"], capture_output=True, text=True)
        self.assertEqual(restes.stdout.strip(), "", "des programmes tournent encore")


if __name__ == "__main__":
    unittest.main()
