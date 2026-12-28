"""Python démarre toujours, même quand un antivirus ou Windows a abîmé ou bloqué une de ses pièces. Demande internet."""

import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
DOSSIER = Path(tempfile.gettempdir()) / f"juice é {secrets.token_hex(4)}"
DOSSIER.mkdir()
os.environ["JUICE_RACINE"] = str(DOSSIER)
from juicemaker import outils  # noqa: E402


class TestPython(unittest.TestCase):
    def setUp(self):
        outils.preparer_dossiers()
        self.commandes = []

    def executer(self, *commande, tolerer=False):
        self.commandes.append([str(c) for c in commande])
        fini = subprocess.run(self.commandes[-1], env=outils.env_de_base(), capture_output=True)
        self.assertTrue(tolerer or not fini.returncode, fini.stderr)

    def creer(self, nom):
        self.commandes.clear()
        env = DOSSIER / "apps" / nom / "env"
        env.parent.mkdir(parents=True)
        outils.creer_env_python(env, "3.12", self.executer)
        python = env / ("Scripts/python.exe" if outils.WINDOWS else "bin/python")
        pip = subprocess.run([outils.uv(), "pip", "install", "--no-config", "--python", str(python), "six"], env=outils.env_de_base(), capture_output=True, text=True)
        self.assertEqual(pip.returncode, 0, pip.stderr)
        ou = subprocess.run([str(python), "-c", "import six, ssl, sqlite3; print(six.__file__)"], capture_output=True, text=True, encoding="utf-8",
                            env={**os.environ, "PYTHONUTF8": "1"})
        self.assertIn(nom, ou.stdout, ou.stderr)  # bien isolé dans l'app
        return python

    def test_parcours(self):
        self.creer("normal")
        self.assertEqual(sum("venv" in c for c in self.commandes), 1)
        base = outils.python_uv("3.12", self.executer)
        if outils.WINDOWS:
            lanceurs = list((base.parent / "Lib/venv/scripts/nt").glob("*.exe"))
            self.assertTrue(lanceurs)
            for lanceur in lanceurs:
                lanceur.write_bytes(b"bloque")
            self.creer("sans-lanceur")
            with mock.patch.object(outils, "python_uv", side_effect=outils.ErreurJuice("bloqué")):
                self.creer("officiel")
            shutil.rmtree(base.parent / "Lib/encodings")
        else:
            shutil.rmtree(base.parent.parent / "lib/python3.12/encodings")
        self.assertTrue(outils.panne_python(base))
        self.creer("repare")
        self.assertTrue(any("--reinstall" in c for c in self.commandes))

    def test_impossible(self):
        with mock.patch.object(outils, "panne_python", return_value="bloqué par Windows"), self.assertRaisesRegex(outils.ErreurJuice, "3.12.*bloqué par Windows"):
            outils.creer_env_python(DOSSIER / "impossible", "3.12", self.executer)


if __name__ == "__main__":
    unittest.main()
