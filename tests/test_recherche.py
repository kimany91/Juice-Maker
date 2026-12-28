"""Recherche et traduction : ce qui se vérifie sans internet. Lancer : python -m unittest discover tests"""

import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
from juicemaker import recherche, traduction  # noqa: E402


def depot(nom, description="", etoiles=100, langage="Python", sujets=()):
    return dict(full_name=f"auteur/{nom}", name=nom, owner=dict(login="auteur"), description=description, topics=list(sujets),
                stargazers_count=etoiles, language=langage, pushed_at=time.strftime("%Y-%m-%dT00:00:00Z"))


class TestComprendre(unittest.TestCase):
    def test_themes_en_francais(self):
        for texte, attendu in {
            "enlever le fond d'une photo": "background removal", "Télécharger des vidéos YouTube": "video downloader",
            "un truc pour ranger mes factures": "invoice manager", "jeu d'échecs": "chess game", "PDF": "pdf tools editor",
            "changer ma voix": "voice cloning", "Créer des images": "text to image webui", "Monter une vidéo": "video editor",
            "Nettoyer mon PC": "windows optimizer cleaner", "Musique": "music audio tool",
        }.items():
            with self.subTest(texte):
                self.assertEqual(recherche.comprendre(texte)["formulations"][0], attendu)

    def test_mots_cles_anglais(self):
        for texte, sujet in {
            "remove background": "background-removal", "image upscaler": "upscaling", "video downloader": "youtube-downloader",
            "music player": "music-player", "voice cloning": "voice-cloning", "password manager": "password-manager",
            "text to speech": "text-to-speech", "chess game": "chess", "screen recorder": "screen-recorder",
        }.items():
            with self.subTest(texte):
                sens = recherche.comprendre(texte)
                self.assertEqual(sens["sujet"], sujet)
                self.assertEqual(sens["formulations"][0], " ".join(m for m in texte.split() if m not in recherche.VIDES))
        for texte in ("musique", "enlever le fond", "nettoyer mon pc", "monter une video", "jeux de voiture", "retoucher des photos"):
            self.assertFalse(recherche.en_anglais([m for m in texte.split() if m not in recherche.VIDES]), texte)

    def test_sans_theme_connu(self):
        self.assertEqual(recherche.comprendre("knitting pattern")["formulations"], ["knitting pattern"])
        sens = recherche.comprendre("compter les oiseaux", lambda t: "count the birds")
        self.assertEqual(sens["formulations"], ["count birds"])

    def test_adresse_collee(self):
        for texte in ("https://github.com/danielgatis/rembg", "danielgatis/rembg", "github.com/danielgatis/rembg.git"):
            self.assertEqual(recherche.depot_direct(texte), "danielgatis/rembg")
        self.assertEqual(recherche.depot_direct("enlever le fond"), "")


class TestClassement(unittest.TestCase):
    def chercher(self, texte, depots, pages):
        with mock.patch.object(recherche, "_chercher", lambda q, tri, page: depots), \
                mock.patch.object(recherche, "lire_readme", lambda d: pages.get(d.split("/")[1], "")):
            return [f["nom"] for f in recherche.Recherche().chercher(texte)["resultats"]]

    def test_les_vrais_programmes_d_abord(self):
        noms = self.chercher("enlever le fond d'une photo", [
            depot("awesome-background-removal", "A curated list of background removal papers", 9000),
            depot("bg-lib", "Background removal library for android", 5000, "Kotlin"),
            depot("remover", "Background removal tool with a web ui", 800),
        ], {"remover": "# Remover\n```\npython app.py\n```\n", "awesome-background-removal": "- [a](b)\n" * 80})
        self.assertEqual(noms[0], "remover")

    def test_nom_exact(self):
        noms = self.chercher("super outil", [depot("autre", "super outil app"), depot("Super-Outil")], {})
        self.assertEqual(noms[0], "Super-Outil")

    def test_limite_de_github(self):
        with mock.patch.object(recherche, "_chercher", side_effect=recherche.Limite(12)):
            with self.assertRaisesRegex(recherche.Limite, "dans 12 s"):
                recherche.Recherche().chercher("musique")


class TestTraduction(unittest.TestCase):
    def test_le_code_ne_bouge_pas(self):
        texte = "Run `python app.py --port 80` then open https://x.y/z with --fast and model_name"
        masque, gardes = traduction.masquer(texte)
        self.assertNotRegex(masque, "python|https|--fast|model_name")
        self.assertEqual(traduction.demasquer(masque, gardes, texte), texte)

    def test_quoi_traduire(self):
        for texte in ("Upload your photo", "Generate"):
            self.assertTrue(traduction.a_traduire(texte), texte)
        for texte in ("", "42", "--model_name", "Choisis une photo pour la retoucher", "使用方法"):
            self.assertFalse(traduction.a_traduire(texte), texte)


if __name__ == "__main__":
    unittest.main()
