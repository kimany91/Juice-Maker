"""Essai temporaire : pourquoi initdb se tait-il quand on est administrateur ?"""
import ctypes, os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[2]))
os.environ["JUICE_RACINE"] = tempfile.mkdtemp(prefix="juice sans accent ")
from juicemaker import bases, outils
outils.preparer_dossiers()
racine = bases.moteur()
print("admin", ctypes.windll.shell32.IsUserAnAdmin(), racine, flush=True)
def essai(nom, encodage="UTF8", dll=False, lier=False, tuyau=False, **options):
    d = Path(tempfile.mkdtemp(prefix="donnees "))
    env = outils.env_de_base(); env["LC_MESSAGES"] = "C"
    t = time.time()
    with open(d / "sortie.txt", "wb") as f:
        p = subprocess.Popen([str(racine / "bin/initdb.exe"), "-D", str(d / "base"), "-U", "postgres", "-A", "trust", "-E", encodage, "--locale=C", "--no-instructions"],
                             cwd=d, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if tuyau else f, stderr=subprocess.STDOUT, **options)
        if lier: outils._lier_a_juice_maker(p)
        sortie = p.communicate(timeout=60)[0] if tuyau else b""
        p.wait(60)
    print("==", nom, hex(p.returncode & 0xFFFFFFFF), round(time.time() - t, 1), "s", ((sortie or (d / "sortie.txt").read_bytes())[-300:]), flush=True)
N, G = subprocess.CREATE_NO_WINDOW, subprocess.CREATE_NEW_PROCESS_GROUP
cache = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
essai("rien")
essai("tuyau", tuyau=True)
essai("sans fenetre", creationflags=N)
essai("sans fenetre, tuyau", creationflags=N, tuyau=True)
essai("groupe", creationflags=G)
essai("lie", lier=True)
essai("comme juice", creationflags=N | G, lier=True)
essai("console cachee", creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=cache)
import shutil
accent = Path(tempfile.mkdtemp(prefix="moteur é "))
shutil.copytree(racine, accent / "pg")
racine = accent / "pg"
essai("accent UTF8", creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=cache)
essai("accent SQL_ASCII", "SQL_ASCII", creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=cache)
essai("accent SQL_ASCII, rien", "SQL_ASCII")
