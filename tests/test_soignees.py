"""La base des interfaces sur mesure : dossiers, fichiers, file de travaux, page. Sans internet."""

import http.client
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

RACINE = Path(__file__).parent.parent
sys.path[:0] = [str(RACINE), str(RACINE / "juicemaker/soignees")]
essai = Path(tempfile.mkdtemp(prefix="juice é ")).resolve()
os.environ.update(JUICE_BIBLIOTHEQUE=str(essai / "Mes fichiers"), JUICE_ATELIER=str(essai / "atelier"), JUICE_RACINE=str(essai / "juice"))

import atelier  # noqa: E402

from juicemaker import epingles, outils  # noqa: E402


def poser(chemin: str, contenu: bytes = b"x") -> Path:
    fichier = atelier.RACINE / chemin
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_bytes(contenu)
    return fichier


class TestBibliotheque(unittest.TestCase):
    def test_noms(self):
        for avant, apres in {"Été 2026 ?": "Été 2026", "a/b\\c:d": "a b c d", "con": "_con", "CON.txt": "_CON.txt", "fin...": "fin", "../..": ""}.items():
            self.assertEqual(atelier.nom_propre(avant, " ").strip(), apres)
        with self.assertRaises(atelier.Erreur):
            atelier.nom_propre("///")

    def test_ne_sort_pas_du_dossier(self):
        (essai / "secret.txt").write_text("secret")
        (essai / "Mes fichiers bis").mkdir(exist_ok=True)
        for chemin in ("../secret.txt", "a/../../secret.txt", str(essai / "secret.txt"), "../Mes fichiers bis", "..\\secret.txt"):
            with self.assertRaises(atelier.Erreur, msg=chemin):
                atelier.trouver(chemin)

    def test_renommer_et_ranger_avec_les_sous_titres(self):
        video = poser("R/film.mp4")
        poser("R/film.fr.srt"), poser("R/film.srt"), poser("R/film 2.srt")
        atelier.FICHES.ecrire(video, source="https://exemple.fr/v")
        neuf = atelier.renommer(video, "Ma vidéo.mp4")
        self.assertEqual({p.name for p in neuf.parent.iterdir()}, {"Ma vidéo.mp4", "Ma vidéo.fr.srt", "Ma vidéo.srt", "film 2.srt"})
        self.assertEqual(atelier.FICHES.lire(neuf)["source"], "https://exemple.fr/v")
        dossier = atelier.renommer(neuf.parent, "Rangée")
        self.assertEqual(atelier.FICHES.lire(dossier / "Ma vidéo.mp4")["source"], "https://exemple.fr/v")
        cible = atelier.dossier_voulu("Vacances/Été")
        poser("Vacances/Été/Ma vidéo.mp4")
        self.assertEqual(atelier.deplacer(dossier / "Ma vidéo.mp4", cible).name, "Ma vidéo (2).mp4")
        self.assertTrue((cible / "Ma vidéo (2).fr.srt").exists())
        with self.assertRaises(atelier.Erreur):
            atelier.deplacer(atelier.RACINE / "Vacances", cible)

    def test_changer_seulement_les_majuscules(self):
        self.assertEqual(atelier.renommer(poser("M/film.mp4"), "FILM").name, "FILM.mp4")

    def test_nom_deja_pris(self):
        poser("P/un.mp4"), poser("P/deux.mp4")
        with self.assertRaisesRegex(atelier.Erreur, "existe déjà"):
            atelier.renommer(atelier.RACINE / "P/un.mp4", "deux")

    def test_supprimer_va_a_la_corbeille(self):
        video = poser("S/film.mp4")
        poser("S/film.fr.srt")
        atelier.supprimer(video)
        self.assertEqual(list(video.parent.iterdir()), [])
        if os.name != "nt":
            self.assertTrue((atelier.DONNEES / "corbeille/film.mp4").exists())
        with self.assertRaises(atelier.Erreur):
            atelier.supprimer(atelier.RACINE)

    def test_liste(self):
        poser("L/dedans/b.jpg"), poser("L/a.mp4"), poser("L/a.fr.srt"), poser("L/.cache"), poser("L/notes.txt")
        contenu = atelier.lister(atelier.RACINE / "L")
        self.assertEqual([f["nom"] for f in sorted(contenu["fichiers"], key=lambda f: f["nom"])], ["a.mp4", "notes.txt"])
        self.assertEqual(contenu["fichiers"][0]["sous_titres"] or contenu["fichiers"][1]["sous_titres"], ["L/a.fr.srt"])
        self.assertEqual([(d["nom"], d["nombre"], d["apercus"][0]["chemin"]) for d in contenu["dossiers"]], [("dedans", 1, "L/dedans/b.jpg")])
        self.assertEqual([f["chemin"] for f in atelier.lister(atelier.RACINE / "L", "B.J")["fichiers"]], ["L/dedans/b.jpg"])

    def test_sous_titres(self):
        srt = atelier.en_srt([(0, 1.5, " Bonjour "), (3661.25, 3662, "Fin")])
        self.assertIn("00:00:00,000 --> 00:00:01,500\nBonjour\n", srt)
        self.assertIn("01:01:01.250 --> 01:01:02.000", atelier.en_vtt(srt))


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def faire(tache):
            tache.dire("Je travaille", 50)
            if tache.source.read_bytes() == b"rate":
                raise RuntimeError("HTTP Error 418")
            if tache.source.read_bytes() == b"long":
                while True:
                    tache.dire("Encore")
                    time.sleep(0.02)
            fichier = tache.temporaire / "resultat.txt"
            fichier.write_bytes(tache.source.read_bytes())
            tache.ranger(fichier, tache.titre)
        outil = types.SimpleNamespace(FICHE=dict(nom="Essai", jus=1, entree="fichiers", options=[]), ERREURS=[("418", "Le site est une théière.")], faire=faire,
                                      preparer=lambda source, options, dossier, vu: atelier.en_taches(source, options, dossier))
        atelier.Requete.outil, atelier.Requete.file = outil, atelier.File(outil)
        cls.serveur = ThreadingHTTPServer(("127.0.0.1", 0), atelier.Requete)
        cls.serveur.daemon_threads = True
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()

    def demander(self, chemin, corps=None, **entetes):
        c = http.client.HTTPConnection("127.0.0.1", self.serveur.server_address[1], timeout=20)
        donnees = corps if corps is None or isinstance(corps, bytes) else json.dumps(corps).encode()
        c.request("GET" if corps is None else "POST", chemin, donnees, {"X-Atelier": "1", **{k.replace("_", "-"): v for k, v in entetes.items()}})
        r = c.getresponse()
        contenu = r.read()
        c.close()
        return r, contenu

    def lancer(self, contenu, nom, dossier=""):
        cle = json.loads(self.demander("/api/deposer?nom=" + urllib.parse.quote(nom), contenu)[1])["cle"]
        self.demander("/api/lancer", dict(source=[cle], options={}, dossier=dossier))
        return cle

    def attendre(self, titre, *etats):
        for _ in range(200):
            tache = next((t for t in json.loads(self.demander("/api/etat")[1])["taches"] if t["titre"] == titre), None)
            if tache is None and not etats or tache and tache["etat"] in etats:
                return tache
            time.sleep(0.05)
        self.fail(f"{titre} : {tache}")

    def test_refuse_les_autres_sites(self):
        self.assertEqual(self.demander("/api/dossier", Host="pirate.fr")[0].status, 403)
        self.assertEqual(self.demander("/api/supprimer", dict(chemins=[]), X_Atelier="")[0].status, 400)
        self.assertEqual(self.demander("/fichier?chemin=../secret.txt")[0].status, 400)

    def test_travail_du_depot_au_rangement(self):
        cle = self.lancer(b"contenu", "Léa?.txt", "Reçus/2026")
        tache = self.attendre("Léa", "fini")
        self.assertEqual(tache["resultats"], ["Reçus/2026/Léa.txt"])
        self.assertEqual(self.demander("/fichier?chemin=" + urllib.parse.quote(tache["resultats"][0]))[1], b"contenu")
        self.assertFalse((atelier.DONNEES / "deposes" / cle).exists())
        self.assertFalse((atelier.DONNEES / "en-cours" / tache["id"]).exists())

    def test_echec_explique_puis_reessai(self):
        self.lancer(b"rate", "casse.txt")
        tache = self.attendre("casse", "erreur")
        self.assertEqual(tache["erreur"], "Le site est une théière.")
        self.demander("/api/taches", dict(id=tache["id"], geste="relancer"))
        self.attendre("casse", "erreur")
        self.demander("/api/taches", dict(id=tache["id"]))
        self.attendre("casse")

    def test_annuler(self):
        self.lancer(b"long", "infini.txt")
        self.lancer(b"suite", "suite.txt")
        self.demander("/api/taches", dict(id=self.attendre("infini", "marche")["id"]))
        self.attendre("infini")
        self.attendre("suite", "fini")

    def test_avancer_dans_une_video(self):
        poser("V/v.mp4", bytes(range(100)))
        r, contenu = self.demander("/fichier?chemin=V/v.mp4", Range="bytes=10-19")
        self.assertEqual((r.status, r.getheader("Content-Range"), contenu), (206, "bytes 10-19/100", bytes(range(10, 20))))
        self.assertEqual(self.demander("/fichier?chemin=V/v.mp4", Range="bytes=-5")[1], bytes(range(95, 100)))
        self.assertEqual(self.demander("/fichier?chemin=V/v.mp4", Range="bytes=200-")[0].status, 416)
        poser("V/piege.html", b"<script>")
        self.assertEqual(self.demander("/fichier?chemin=V/piege.html")[0].getheader("Content-Type"), "application/octet-stream")


class TestEpingles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        outils.preparer_dossiers()

    def test_liste_complete(self):
        self.assertEqual(len({e["cle"] for e in epingles.EPINGLES}), len(epingles.EPINGLES))
        for e in epingles.EPINGLES:
            self.assertTrue((epingles.WEB / f"emblemes/{e['cle']}.svg").exists(), e["cle"])
            self.assertEqual((epingles.SOURCE / f"outil_{e['cle']}.py").exists(), "paquets" in e, e["cle"])
        self.assertEqual(epingles.trouver("OpenAI/Whisper")["cle"], "whisper")
        self.assertIsNone(epingles.trouver("autre/chose"))

    def test_creer(self):
        app = epingles.creer(epingles.trouver("yt-dlp/yt-dlp"))
        self.assertEqual(app.infos["entrees"][0]["commande"], ["{python}", "atelier.py", "outil_ytdlp"])
        self.assertFalse(epingles.installer_fichiers(epingles.recette(app), app.projet))
        logiciel = epingles.creer(epingles.trouver("obsproject/obs-studio"))
        self.assertTrue(logiciel.infos["de_bureau"])
        with self.assertRaises(outils.ErreurJuice):
            epingles.ouvrir(app, "../../secret.txt", False)

    def test_convertir_garde_les_telechargements(self):
        ancienne = epingles.creer(epingles.trouver("upscayl/upscayl"))
        ancienne.infos["couleur"] = 4
        (ancienne.projet / "Ma vidéo.mp4").write_bytes(b"film")
        (ancienne.projet / "README.md").write_text("projet")
        app = epingles.convertir(ancienne, epingles.trouver("yt-dlp/yt-dlp"))
        self.assertEqual((app.id, app.infos["couleur"], app.infos["sur_mesure"]), (ancienne.id, 4, "ytdlp"))
        self.assertTrue((epingles.bibliotheque(app) / "Anciens téléchargements/Ma vidéo.mp4").exists())
        self.assertTrue((app.dossier / "ancien-projet/README.md").exists())


if __name__ == "__main__":
    unittest.main()
