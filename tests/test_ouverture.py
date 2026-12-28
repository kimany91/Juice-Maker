"""Juice Maker ouvert par son Setup ne doit pas hériter de RedirectionGuard (Windows, après « Setup /OUVRIR »).

Cette protection empêche uv de suivre le lien de dossier vers Python : aucun projet Python ne s'installe.
Les serveurs de test sont administrateurs, donc épargnés par le blocage : on contrôle la protection elle-même.
"""

import ctypes
import subprocess
import time
import unittest
from ctypes import wintypes

REDIRECTION = 16  # ProcessRedirectionTrustPolicy
noyau = ctypes.WinDLL("kernel32", use_last_error=True)
noyau.OpenProcess.restype = noyau.GetCurrentProcess.restype = wintypes.HANDLE
noyau.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
noyau.GetProcessMitigationPolicy.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
noyau.SetProcessMitigationPolicy.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]


def protege(processus) -> bool:
    etat = wintypes.DWORD()
    if not noyau.GetProcessMitigationPolicy(processus, REDIRECTION, ctypes.byref(etat), 4):
        raise ctypes.WinError(ctypes.get_last_error())
    return bool(etat.value & 1)


def lances() -> list[int]:
    sortie = subprocess.run(["tasklist", "/FI", "IMAGENAME eq JuiceMaker.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(l.split('","')[1]) for l in sortie.splitlines() if l.startswith('"JuiceMaker')]


class TestOuverture(unittest.TestCase):
    def test_sans_protection_heritee(self):
        limite = time.time() + 30
        while not (numeros := lances()) and time.time() < limite:
            time.sleep(1)
        self.assertTrue(numeros, "le Setup n'a pas ouvert Juice Maker")
        self.addCleanup(subprocess.run, ["taskkill", "/IM", "JuiceMaker.exe", "/T", "/F"], capture_output=True)
        for numero in numeros:
            self.assertFalse(protege(noyau.OpenProcess(0x0400, False, numero)), "protection héritée du Setup")
        # Témoin : la mesure voit bien la protection quand elle est active.
        self.assertTrue(noyau.SetProcessMitigationPolicy(REDIRECTION, ctypes.byref(wintypes.DWORD(1)), 4))
        self.assertTrue(protege(noyau.GetCurrentProcess()))


if __name__ == "__main__":
    unittest.main()
