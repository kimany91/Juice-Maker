"""Une option de programme doit devenir un réglage compréhensible."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from juicemaker import formulaires, interface, lecture  # noqa: E402


def option(nom, aide="", defaut=None, **plus):
    drapeaux = [] if nom.isupper() else ["--" + nom]
    return dict(options=drapeaux, nom=nom.lower(), aide=aide, defaut=defaut, **plus)


def app(options, description="", page="", sous=()):
    entree = dict(titre="outil.py", fichier="outil.py", genre="formulaire", exemples=[],
                  formulaire=formulaires.formulaire(dict(options=options, sous=list(sous), sous_requis=bool(sous))))
    if page:
        lecture.adapter(entree, page, Path("/inexistant"))
    return entree, interface.habiller(entree, dict(nom="Outil", description=description))


def champs(habille):
    return {c["cle"]: c for c in habille["formulaire"]["champs"]}


class TestChamps(unittest.TestCase):
    def test_curseurs(self):
        c = champs(app([
            option("denoise", "Denoise strength. 0 for weak denoise, 1 for strong", 0.5, type="float"),
            option("quality", "JPEG quality (1-95)", 80, type="int"), option("scale", "", 4, type="float"),
            option("level", "", 3, choix=[str(n) for n in range(1, 11)]), option("seed", "", None, type="int"),
            option("offset", "", None, type="int"),
        ])[1])
        self.assertEqual(c["denoise"]["bornes"], dict(min=0, max=1, pas=0.05))
        self.assertEqual((c["quality"]["bornes"]["min"], c["quality"]["bornes"]["max"]), (1, 95))
        self.assertEqual((c["scale"]["libelle"], c["scale"]["bornes"]["max"]), ("Agrandissement", 8))
        self.assertEqual((c["level"]["genre"], c["level"]["bornes"]["max"]), ("entier", 10))
        self.assertEqual(c["seed"]["style"], "hasard")
        self.assertNotIn("bornes", c["offset"])

    def test_curseur_contient_toujours_la_valeur_habituelle(self):
        for nom in ("threshold", "quality", "width", "scale", "steps", "rate", "count", "autre"):
            for defaut in (0, 1, 3, 7.5, 0.35, 64, 100, 777, 5000, -2):
                for type_ in ("int", "float"):
                    if type_ == "int" and defaut != int(defaut):
                        continue
                    c = champs(app([option(nom, "", defaut, type=type_)])[1])[nom]
                    if "bornes" in c:
                        self.assertTrue(c["bornes"]["min"] <= defaut <= c["bornes"]["max"], c)

    def test_choix_caches_dans_l_explication(self):
        c = champs(app([
            option("ext", "Image extension. Options: auto | jpg | png, auto means same as input", "auto"),
            option("method", "resize method: 'nearest' or 'bilinear'", "nearest"),
            option("fmt", 'Video format code, see "FORMAT SELECTION"', ""), option("joined", "the output of the results, separated by a comma", ""),
            option("title", "Title, author or date of the document", ""),
        ])[1])
        self.assertEqual(c["ext"]["etiquettes"], {"auto": "Automatique", "jpg": "JPG", "png": "PNG"})
        self.assertEqual(c["method"]["choix"], ["nearest", "bilinear"])
        self.assertEqual([c[n]["genre"] for n in ("title", "fmt", "joined")], ["texte"] * 3)

    def test_vrai_faux_ecrit(self):
        entree, habille = app([option("fp16", "", True, type="str2bool"), option("smooth", "", False, type="str2bool")])
        self.assertEqual([c["genre"] for c in habille["formulaire"]["champs"]], ["bascule"] * 2)
        self.assertEqual(formulaires.arguments(entree["formulaire"], {"champs": {"fp16": False, "smooth": False}}), ["--fp16", "False"])

    def test_rien_de_technique_devant(self):
        c = champs(app([option("INPUT", "image to process", requis=True), option("device", "", "cuda"), option("num-workers", "", 4, type="int"),
                        option("output", "Output file", "out.png"), option("invert", action="vrai"), option("log-level", "", "info")])[1])
        self.assertEqual({n: x["groupe"] for n, x in c.items()}, {
            "input": "principal", "device": "technique", "num-workers": "technique", "output": "cache", "invert": "principal", "log-level": "technique"})
        self.assertEqual((c["input"]["libelle"], c["input"]["media"]), ("Ton image", "image"))
        self.assertEqual(c["invert"]["libelle"], "Inverser les couleurs")

    def test_les_noms_trompeurs_ne_sont_pas_des_fichiers(self):
        c = champs(app([
            option("USERNAMES", nargs="*"), option("audio-format", "Format (currently supported: best (default), mp3, wav)", "best"),
            option("audio-quality", "insert a value between 0 (best) and 10 (worst)", "5"), option("source-address"),
            option("wait-for-video"), option("update-to"), option("json_file"), option("input_file"),
        ])[1])
        self.assertEqual({n: x["genre"] for n, x in c.items() if x["genre"] == "fichier"}, {"json_file": "fichier", "input_file": "fichier"})
        self.assertEqual(list(c)[0], "usernames")
        self.assertEqual((c["audio-format"]["genre"], c["audio-format"]["libelle"]), ("choix", "Format audio"))
        self.assertEqual(c["audio-quality"]["bornes"], dict(min=0, max=10, pas=1))
        self.assertEqual(c["audio-quality"]["reperes"], ["Meilleur", "Moins bon"])
        self.assertEqual(c["update-to"]["groupe"], "technique")

    def test_aucune_commande_dans_les_explications(self):
        for brut in ("Use fast mode (default: %(default)s)", "requires --word_timestamps True", "see https://x.y/z, --fast is better",
                     "Level (experimental), use -v for more. Default: 3"):
            self.assertNotRegex(interface.nettoyer_aide(brut), r"--?\w|https?:|%\(|[Dd]efault")


class TestApp(unittest.TestCase):
    def test_bouton_principal(self):
        for description, verbe in {
            "Remove image background": "Enlever le fond", "Robust Speech Recognition": "Transcrire", "A feature-rich video downloader": "Télécharger",
            "Practical image restoration": "Améliorer", "Turn any photo into pixel art": "Convertir", "Hello": "Lancer",
        }.items():
            self.assertEqual(app([], description)[1]["verbe"], verbe, description)

    def test_actions(self):
        fichier = [option("INPUT", "", requis=True), option("OUTPUT")]
        for o in fichier:
            o["type"] = "File"
        _, h = app([], "Remove image background", sous=[
            dict(nom="s", aide="for a http server", options=[]), dict(nom="i", aide="for a file as input", options=copy.deepcopy(fichier)),
            dict(nom="p", aide="for a folder as input", options=copy.deepcopy(fichier))])
        sous = h["formulaire"]["sous"]
        self.assertEqual([(s["titre"], s["technique"]) for s in sous][:2], [("Une image", False), ("Tout un dossier", False)])
        self.assertTrue(sous[2]["technique"])
        self.assertEqual(sous[1]["champs"][0]["genre"], "dossier")

    def test_resultat_enregistre_tout_seul(self):
        entree, _ = app([option("INPUT", requis=True), option("OUTPUT", requis=True)],
                        page="```\npython outil.py path/to/photo.jpg path/to/result.png\n```")
        source = str(Path(__file__).resolve())
        valeurs = interface.completer_sorties(entree["formulaire"], {"champs": {"input": source}}, Path("/inexistant"))
        self.assertEqual(formulaires.arguments(entree["formulaire"], valeurs), [source, "test_interface-resultat.png"])
        # Un programme qui sait déjà où écrire n'est pas contrarié.
        entree, _ = app([option("input", requis=True), option("output", "", "out.png")])
        self.assertEqual(interface.completer_sorties(entree["formulaire"], {"champs": {}}, Path(".")), {"champs": {}})


if __name__ == "__main__":
    unittest.main()
