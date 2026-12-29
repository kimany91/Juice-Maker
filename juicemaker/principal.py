"""Démarre Juice Maker : le serveur local, puis la fenêtre."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import traceback
import webbrowser

from . import outils, serveur
from .ia_locale import ia
from .mise_a_jour import mise_a_jour
from .traduction import traducteur
from .outils import INSTALLE, WINDOWS

TITRE = "Juice Maker"


def main() -> None:
    if len(sys.argv) >= 4 and sys.argv[1] == "--servir":
        from .execution import servir_dossier

        return servir_dossier(int(sys.argv[2]), sys.argv[3])

    if len(sys.argv) >= 3 and sys.argv[1] == "--traducteur":
        from .traducteur_service import servir

        return servir(sys.argv[2])

    outils.preparer_dossiers()
    if INSTALLE:
        # Pas de console dans la version installée : les messages vont dans un fichier.
        sys.stdout = sys.stderr = open(outils.DONNEES / "juice-maker.log", "w", encoding="utf-8", buffering=1)
    outils.liberer_environnement()

    verrou = VerrouUnique()
    if not verrou.pris:
        mettre_au_premier_plan()
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # pour passer par le nettoyage final
    if "--serveur" not in sys.argv and mise_a_jour.a_l_ouverture():
        return
    atelier = serveur.Atelier()
    threading.Thread(target=mise_a_jour.surveiller, daemon=True).start()
    _, adresse = serveur.demarrer(atelier)
    try:
        if "--serveur" in sys.argv:  # pour les tests : pas de fenêtre
            print(json.dumps({"adresse": adresse}), flush=True)
            fin = threading.Event()
            atelier.quitter = fin.set
            fin.wait()
        elif not fenetre_native(atelier, adresse):
            fenetre_navigateur(atelier, adresse)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        atelier.arreter()
        ia.arreter()
        traducteur.arreter()
        verrou.liberer()
    # Des fils d'exécution (téléchargements…) peuvent encore tourner : on ne les attend pas.
    for app in atelier.apps.values():
        app.annulee = True
        if app.processus:
            outils.tuer(app.processus)
    if mise_a_jour.demandee and not mise_a_jour.installer() and INSTALLE:
        subprocess.Popen([sys.executable], env=outils.env_de_base())  # le Setup est bloqué : on rouvre tel quel
    os._exit(0)


# --------------------------------------------------------------------------- fenêtre


def activer_traduction_des_pages():
    """Glisse traduire-page.js dans toutes les pages, y compris celles des apps intégrées."""
    try:
        from webview.platforms.edgechromium import EdgeChrome
    except Exception:  # noqa: BLE001 - la fenêtre marchera, sans traduction des pages intégrées
        return traceback.print_exc()

    script = (serveur.WEB / "traduire-page.js").read_text(encoding="utf-8")
    original = EdgeChrome.on_webview_ready

    def pret(self, sender, args):
        if args.IsSuccess:
            sender.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(script)
        original(self, sender, args)

    EdgeChrome.on_webview_ready = pret


class PageInterne:
    """Une page d'internet affichée dans la fenêtre, sous la barre de Juice Maker.

    Google, Instagram et les autres refusent d'être mis dans un cadre : il leur faut leur propre vue. Elle est
    séparée de l'interface et n'a aucun moyen de lui parler.
    """

    def __init__(self, fenetre):
        self.fenetre, self.vue, self.adresse = fenetre, None, ""

    def _dans_la_fenetre(self, faire):
        from System import Func, Type
        from webview.platforms.winforms import BrowserView

        forme = BrowserView.instances[self.fenetre.uid]
        erreurs = []

        def proteger():
            try:
                faire(forme)
            except Exception as erreur:  # noqa: BLE001 - une exception ici fermerait la fenêtre
                traceback.print_exc()
                erreurs.append(erreur)

        forme.Invoke(Func[Type](proteger))
        if erreurs:
            raise outils.ErreurJuice("Cette page ne peut pas s'afficher ici.")

    def ouvrir(self, adresse: str, haut: int) -> None:
        from Microsoft.Web.WebView2.WinForms import WebView2
        from System.Windows.Forms import AnchorStyles

        def pret(vue, evenement):
            if not evenement.IsSuccess:
                return print("Vue interne :", evenement.InitializationException)
            reglages = vue.CoreWebView2.Settings
            reglages.AreDevToolsEnabled = reglages.IsWebMessageEnabled = reglages.AreHostObjectsAllowed = False
            vue.CoreWebView2.NewWindowRequested += nouvelle_fenetre
            vue.CoreWebView2.Navigate(self.adresse)

        def nouvelle_fenetre(vue, evenement):
            evenement.Handled = True
            if str(evenement.Uri).startswith(("https://", "http://")):
                vue.Navigate(str(evenement.Uri))

        def navigation(vue, evenement):
            # « instagram:// », « intent:// »… lanceraient un autre logiciel.
            if not str(evenement.Uri).startswith(("https://", "http://", "about:", "data:", "blob:")):
                evenement.Cancel = True

        def suivre(vue, evenement):
            self.adresse = str(vue.Source)

        def faire(forme):
            self.adresse = adresse
            neuve = self.vue is None
            if neuve:
                self.vue = WebView2()
                self.vue.CreationProperties = forme.browser.webview.CreationProperties
                self.vue.CoreWebView2InitializationCompleted += pret
                self.vue.NavigationStarting += navigation
                self.vue.SourceChanged += suivre
                forme.Controls.Add(self.vue)
            taille = forme.ClientSize
            self.vue.SetBounds(0, haut, taille.Width, taille.Height - haut)
            self.vue.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right
            self.vue.Visible = True
            self.vue.BringToFront()
            if neuve:
                self.vue.EnsureCoreWebView2Async(None)
            elif self.vue.CoreWebView2:
                self.vue.CoreWebView2.Navigate(adresse)

        self._dans_la_fenetre(faire)

    def reculer(self) -> None:
        self._dans_la_fenetre(lambda _: self.vue.GoBack() if self.vue and self.vue.CanGoBack else None)

    def fermer(self) -> None:
        def faire(forme):
            if self.vue:
                self.vue.Visible = False
                if self.vue.CoreWebView2:
                    self.vue.CoreWebView2.Navigate("about:blank")  # plus de son ni de vidéo derrière
                forme.browser.webview.Focus()

        self._dans_la_fenetre(faire)


def place_fenetre() -> dict:
    """Fenêtre centrée de 1240 x 820, ou moins sur un petit écran (hors barre des tâches, zoom de Windows compris)."""
    largeur, hauteur, place = 1240, 820, {}
    if WINDOWS:
        import ctypes
        from ctypes import wintypes

        zone = wintypes.RECT()
        utilisateur = ctypes.windll.user32  # type: ignore[attr-defined]
        if utilisateur.SystemParametersInfoW(0x30, 0, ctypes.byref(zone), 0):
            zoom = utilisateur.GetDpiForSystem() / 96
            libre_l, libre_h = int((zone.right - zone.left) / zoom), int((zone.bottom - zone.top) / zoom)
            largeur, hauteur = min(largeur, libre_l - 40), min(hauteur, libre_h - 40)
            # Position donnée ici : sans elle, Windows décale la fenêtre et elle sort des petits écrans.
            place = dict(x=int(zone.left / zoom) + (libre_l - largeur) // 2, y=int(zone.top / zoom) + (libre_h - hauteur) // 2)
    return dict(width=largeur, height=hauteur, min_size=(min(760, largeur), min(560, hauteur)), **place)


def fenetre_native(atelier: serveur.Atelier, adresse: str) -> bool:
    try:
        import webview
    except ImportError:
        return False

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    if os.environ.get("JUICE_PORT_ESSAI"):  # tests/test_fenetre.py pilote la vraie fenêtre
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(os.environ["JUICE_PORT_ESSAI"])
    fenetre = webview.create_window(TITRE, adresse, **place_fenetre(),
                                    background_color="#F3F6F0", text_select=True)

    def choisir(genre: str, multiple: bool) -> list[str]:
        modes = {"dossier": webview.FileDialog.FOLDER, "sortie": webview.FileDialog.SAVE}
        types = ("Projet GitHub (*.zip)",) if genre == "zip" else ()
        choix = fenetre.create_file_dialog(modes.get(genre, webview.FileDialog.OPEN),
                                           allow_multiple=multiple, file_types=types)
        return [choix] if isinstance(choix, str) else [str(c) for c in choix or []]

    atelier.choisir = choisir
    if WINDOWS:
        atelier.page = PageInterne(fenetre)
    atelier.quitter = fenetre.destroy
    try:
        if WINDOWS:
            activer_traduction_des_pages()
        webview.start(gui="edgechromium" if WINDOWS else None, private_mode=False,
                      storage_path=str(outils.DONNEES / "fenetre"))
    except Exception:  # noqa: BLE001 - WebView2 absent : on se rabat sur le navigateur
        traceback.print_exc()
        atelier.choisir = atelier.page = None
        return False
    return True


def fenetre_navigateur(atelier: serveur.Atelier, adresse: str) -> None:
    """Sans moteur de fenêtre : le navigateur, jusqu'à ce qu'on clique sur « Quitter »."""
    print(f"Juice Maker est ouvert dans le navigateur : {adresse}", flush=True)
    fin = threading.Event()
    atelier.quitter = fin.set
    webbrowser.open(adresse)
    while not fin.wait(1):
        pass


# --------------------------------------------------------------------------- instance unique


class VerrouUnique:
    """Empêche deux Juice Maker de travailler sur les mêmes dossiers."""

    def __init__(self):
        self.fichier = open(outils.DONNEES / "instance.verrou", "a+")
        self.pris = True
        try:
            if WINDOWS:
                import msvcrt

                self.fichier.seek(0)
                msvcrt.locking(self.fichier.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.pris = False

    def liberer(self) -> None:
        self.fichier.close()


def mettre_au_premier_plan() -> None:
    if not WINDOWS:
        print("Juice Maker est déjà ouvert.")
        return
    import ctypes

    utilisateur = ctypes.windll.user32  # type: ignore[attr-defined]
    fenetre = utilisateur.FindWindowW(None, TITRE)
    if fenetre:
        utilisateur.ShowWindow(fenetre, 9)
        utilisateur.SetForegroundWindow(fenetre)
