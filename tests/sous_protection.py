"""Lance une commande dans les conditions où Windows refuse les liens de dossier (erreur 448).

    python tests/sous_protection.py resultat.txt commande…

RedirectionGuard ne bloque que les liens créés sans droits d'administrateur : ce script se relance donc
sans ces droits, active la protection sur lui-même, puis lance la commande, qui en hérite.
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path


def dedans(resultat: Path, commande: list[str]) -> None:
    noyau = ctypes.WinDLL("kernel32", use_last_error=True)
    actif = noyau.SetProcessMitigationPolicy(16, ctypes.byref(wintypes.DWORD(1)), ctypes.c_size_t(4))
    with open(resultat, "w", encoding="utf-8", errors="replace") as sortie:
        print("protection active :", bool(actif), "- administrateur :", bool(ctypes.windll.shell32.IsUserAnAdmin()), file=sortie, flush=True)
        code = subprocess.run(commande, stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
        print(f"\nCODE {code}", file=sortie, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--dedans":
        dedans(Path(sys.argv[2]), sys.argv[3:])
    else:
        resultat = Path(sys.argv[1]).resolve()
        resultat.unlink(missing_ok=True)
        interne = subprocess.list2cmdline([sys.executable, os.path.abspath(__file__), "--dedans", str(resultat), *sys.argv[2:]])
        subprocess.run(["runas", "/trustlevel:0x20000", interne], check=True)
        limite = time.time() + 400
        while time.time() < limite and not (resultat.exists() and "\nCODE " in resultat.read_text("utf-8", "replace")):
            time.sleep(1)
        texte = resultat.read_text("utf-8", "replace") if resultat.exists() else "rien n'a démarré"
        print(texte)
        sys.exit(int(texte.rsplit("CODE ", 1)[1]) if "\nCODE " in texte else 1)
