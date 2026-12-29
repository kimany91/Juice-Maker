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

from projets import zipper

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

    def tearDown(self):
        if self.processus.poll() is None:  # le test s'est arrêté en route : on montre où
            self.capture("0-arret")

    def test_parcours(self):
        page = self.page
        page.wait_for_selector("#requete", timeout=30000)
        self.capture("1-accueil")
        x, y, l, h, ecran_l, ecran_h = page.evaluate("[screenX, screenY, outerWidth, outerHeight, screen.availWidth, screen.availHeight]")
        self.assertTrue(x >= 0 and y >= 0 and x + l <= ecran_l and y + h <= ecran_h, f"fenêtre hors de l'écran : {(x, y, l, h, ecran_l, ecran_h)}")

        adresse, jeton = page.evaluate("[location.origin, sessionStorage.getItem('jeton')]")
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
        cadre.locator("h1:has-text('Bienvenue')").wait_for(timeout=150000)  # le français est activé d'office
        self.assertIn("recette", cadre.locator("button").inner_text())
        self.capture("3-traduite")
        page.click("text=Version originale")
        cadre.locator("h1:has-text('Welcome')").wait_for(timeout=5000)
        page.click("button:visible:has-text('Mes apps')")

        # Un script devient une vraie app : une zone de dépôt, des boutons, un curseur, et aucune commande.
        api("importer?nom=pixel-art-main.zip", zipper("pixel-art"))
        page.wait_for_function("() => [...document.querySelectorAll('.cube')].some(c => /Pixel/.test(c.textContent) && !/%|nstall/.test(c.textContent))",
                               timeout=120000)
        page.click(".cube:has-text('Pixel')")
        page.wait_for_selector("text=Dépose ton image ici", timeout=60000)
        self.assertEqual(page.locator("input[type=range]").count(), 1)
        self.assertNotRegex(page.inner_text("main#app"), r"--\w|python|\.py\b")
        self.capture("4-outil")
        page.click("button:visible:has-text('Mes apps')")

        # Un site a changé : l'erreur est expliquée et on peut chercher un autre programme.
        api("importer?nom=profil-lecteur-main.zip", zipper("profil-lecteur"))
        page.wait_for_function("() => [...document.querySelectorAll('.cube')].some(c => /rofil/.test(c.textContent) && !/%|nstall/.test(c.textContent))",
                               timeout=120000)
        page.click(".cube:has-text('rofil')")
        page.locator(".atelier input[type=text], .atelier input:not([type])").first.fill("bob")
        page.click(".atelier button.jus")
        page.wait_for_selector("text=Chercher une autre app", timeout=60000)
        self.capture("6-site-change")
        page.click("text=Chercher une autre app")
        self.assertRegex(page.input_value("#requete"), "(?i)profil")

        # WhereMe est là d'office ; elle s'ouvre dans la fenêtre et cherche.
        page.click("button:visible:has-text('Mes apps')")
        page.wait_for_function("() => [...document.querySelectorAll('.cube')].some(c => /WhereMe/.test(c.textContent) && /JuiceMaker/.test(c.textContent))",
                               timeout=180000)
        page.click(".cube:has-text('WhereMe')")
        cadre = page.frame_locator("#cadres iframe:not([hidden])")
        cadre.locator("#saisie").fill("nasa", timeout=60000)
        cadre.locator("#chercher").click()
        cadre.locator(".cartes a").first.wait_for(timeout=60000)
        self.capture("7-whereme")
        # Une photo choisie part vraiment chez Google, depuis la fenêtre.
        from PIL import Image

        photo = self.dossier / "moi.jpg"
        Image.effect_mandelbrot((500, 400), (-2, -1.2, 1, 1.2), 90).convert("RGB").save(photo)
        cadre.locator("#fichier").set_input_files(str(photo))
        cadre.locator("#web").click(timeout=20000)
        cadre.locator("#accepter").click()
        limite, vues = time.time() + 40, []
        # Arrivée à www.google.com : la photo est acceptée (refusée, on resterait sur lens.google.com avec une erreur 403).
        while time.time() < limite and not any("//www.google." in v.split("?")[0] for v in vues):
            time.sleep(1)
            vues = [v["url"] for v in json.loads(ouvreur.open("http://127.0.0.1:9333/json").read())]
        self.capture("11-photo")
        self.assertTrue(any("//www.google." in v.split("?")[0] for v in vues), vues)
        page.wait_for_selector(".barre-page:has-text('google')", timeout=20000)
        page.click(".barre-page .retour")
        # Une page d'internet s'affiche dans la fenêtre, et on en revient.
        cadre.locator("h1").evaluate("() => parent.postMessage({ juice: 'voir', adresse: 'https://example.com/' }, '*')")
        page.wait_for_selector(".barre-page:has-text('example.com')", timeout=20000)
        limite, vues = time.time() + 40, []
        while time.time() < limite and not any("example.com" in v for v in vues):
            time.sleep(1)
            vues = [v["url"] for v in json.loads(ouvreur.open("http://127.0.0.1:9333/json").read())]
        self.capture("8-page-interne")
        self.assertTrue(any("example.com" in v for v in vues), vues)
        page.click(".barre-page .retour")
        page.wait_for_selector(".barre-page", state="detached", timeout=20000)
        self.capture("9-retour")
        cadre.locator("#arreter").click()
        page.locator("button", has_text="← Mes apps").click()

        # Les grands projets sont épinglés avant toute recherche ; leur interface sur mesure s'ouvre dans la fenêtre.
        self.assertGreater(page.locator(".epingle:visible").count(), 10)
        page.evaluate("document.querySelector('#accueil').scrollTo(0, 0)")
        self.capture("12-epingles")
        bouton = page.locator(".epingle", has_text="yt-dlp").locator(".bouton")
        bouton.click()
        page.wait_for_function("() => [...document.querySelectorAll('.epingle')].some(c => /yt-dlp.*Ouvrir/s.test(c.textContent))", timeout=180000)
        bouton.click()
        cadre.locator("#source").wait_for(timeout=60000)
        page.wait_for_timeout(1500)
        self.capture("13-yt-dlp")
        page.click("button:visible:has-text('Mes apps')")

        page.fill("#requete", "enlever le fond d'une photo")
        page.click("text=Chercher")
        page.wait_for_selector(".fiche, #resultats [role=alert]", timeout=60000)
        self.capture("5-recherche")

        api("quitter", b"{}")
        self.assertEqual(self.processus.wait(timeout=30), 0)
        restes = subprocess.run(["powershell", "-NoProfile", "-Command",
                                 "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*juice fenetre*' "
                                 "-and $_.Name -ne 'powershell.exe' } | ForEach-Object Name"], capture_output=True, text=True)
        self.assertEqual(restes.stdout.strip(), "", "des programmes tournent encore")


if __name__ == "__main__":
    unittest.main()
