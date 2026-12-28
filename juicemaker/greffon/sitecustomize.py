"""Chargé automatiquement par le Python de chaque projet lancé par Juice Maker.

1. Compatibilité : redonne aux vieux projets les noms retirés des bibliothèques récentes.
2. IA locale (si JUICE_IA est défini) : dirige les clients « openai » et « anthropic » vers l'IA
   installée sur l'ordinateur, même quand le projet écrit en dur l'adresse d'un service payant.

3. Pages (si JUICE_PAGE est défini) : quand le projet ouvre lui-même le navigateur sur une adresse de ce PC,
   il l'annonce à Juice Maker, qui affiche la page dans sa fenêtre.

Doit rester compatible avec Python 3.8 et ne jamais empêcher un projet de démarrer.
"""

import importlib.machinery
import importlib.util
import os
import sys

ADRESSE = os.environ.get("JUICE_IA")


def compat_python():
    import collections
    import collections.abc
    import inspect

    for nom in ("Callable", "Iterable", "Iterator", "Mapping", "MutableMapping", "Sequence",
                "MutableSequence", "Set", "MutableSet", "Hashable", "Sized", "Container", "Generator"):
        if not hasattr(collections, nom):
            setattr(collections, nom, getattr(collections.abc, nom))
    if not hasattr(inspect, "getargspec"):
        def getargspec(fonction):
            s = inspect.getfullargspec(fonction)
            return collections.namedtuple("ArgSpec", "args varargs keywords defaults")(
                s.args, s.varargs, s.varkw, s.defaults)
        inspect.getargspec = getargspec


def compat_numpy(numpy):
    for nom, valeur in dict(float=float, int=int, bool=bool, object=object, str=str, complex=complex).items():
        if nom not in vars(numpy):
            setattr(numpy, nom, valeur)
    for ancien, nouveau in (("float_", "float64"), ("Inf", "inf"), ("NaN", "nan"), ("infty", "inf"),
                            ("product", "prod"), ("cumproduct", "cumprod"), ("in1d", "isin")):
        if ancien not in vars(numpy) and hasattr(numpy, nouveau):
            setattr(numpy, ancien, getattr(numpy, nouveau))


def compat_pillow(image):
    for ancien, nouveau in (("ANTIALIAS", "LANCZOS"), ("LINEAR", "BILINEAR"), ("CUBIC", "BICUBIC")):
        if not hasattr(image, ancien) and hasattr(image, nouveau):
            setattr(image, ancien, getattr(image, nouveau))


def detourner(classes, suffixe):
    def appliquer(module):
        for nom in classes:
            classe = getattr(module, nom, None)
            if classe is None:
                continue
            original = classe.__init__

            def init(self, *args, _original=original, **kwargs):
                kwargs.update(base_url=ADRESSE + suffixe, api_key="juice-maker")
                _original(self, *args, **kwargs)

            classe.__init__ = init
    return appliquer


# Module déplacé dans une version récente : ancien nom -> nouveau nom
DEPLACES = {"torchvision.transforms.functional_tensor": "torchvision.transforms.functional"}
APRES_IMPORT = {"numpy": compat_numpy, "PIL.Image": compat_pillow}
if ADRESSE:
    APRES_IMPORT["openai"] = detourner(("OpenAI", "AsyncOpenAI"), "/v1")
    APRES_IMPORT["anthropic"] = detourner(("Anthropic", "AsyncAnthropic"), "")


def page_de_ce_pc(adresse):
    import socket
    try:
        from urllib.parse import urlsplit
        parties = urlsplit(str(adresse))
        hote = (parties.hostname or "").lower()
        if parties.scheme not in ("http", "https") or not hote:
            return False
        if hote in ("localhost", "0.0.0.0", "::1", "::", socket.gethostname().lower()) or hote.startswith("127."):
            return True
        if hote.replace(".", "").isdigit():
            prise = socket.socket()
            try:
                prise.bind((hote, 0))
                return True
            finally:
                prise.close()
    except Exception:
        pass
    return False


def annoncer(adresse):
    try:
        os.write(1, ("\nPage ouverte : " + str(adresse) + "\n").encode("utf-8", "replace"))
        return True
    except OSError:
        return False


def pages_ici(webbrowser):
    class JuiceMaker(webbrowser.BaseBrowser):
        def open(self, url, new=0, autoraise=True):
            if page_de_ce_pc(url):
                return annoncer(url)
            for nom in list(webbrowser._tryorder or []):
                if nom != "juice-maker" and webbrowser.get(nom).open(url, new, autoraise):
                    return True
            return False

    webbrowser.register("juice-maker", None, JuiceMaker("juice-maker"), preferred=True)


def demarrage_ici():
    """Windows : os.startfile("http://localhost:…") ouvre aussi le navigateur."""
    original = getattr(os, "startfile", None)
    if original:
        def startfile(chemin, *args, **kwargs):
            if page_de_ce_pc(chemin):
                annoncer(chemin)
                return None
            return original(chemin, *args, **kwargs)
        os.startfile = startfile


class Renvoi:
    """Fait passer un module pour un autre."""

    def __init__(self, nouveau):
        self.nouveau = nouveau

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        source = importlib.import_module(self.nouveau)
        module.__dict__.update({k: v for k, v in vars(source).items() if not k.startswith("__")})


class Guetteur:
    """Laisse les imports se faire normalement et applique les corrections juste après."""

    def __init__(self):
        self.occupe = set()

    def find_spec(self, nom, chemin=None, cible=None):
        if nom in self.occupe or (nom not in APRES_IMPORT and nom not in DEPLACES):
            return None
        self.occupe.add(nom)
        try:
            spec = importlib.util.find_spec(nom)
        finally:
            self.occupe.discard(nom)
        if spec is None:
            if nom in DEPLACES:
                return importlib.machinery.ModuleSpec(nom, Renvoi(DEPLACES[nom]))
            return None
        corriger = APRES_IMPORT.get(nom)
        if corriger is None or spec.loader is None:
            return spec
        executer = spec.loader.exec_module

        def exec_module(module):
            executer(module)
            try:
                corriger(module)
            except Exception as erreur:
                print("Juice Maker : correction ignorée pour", nom, ":", erreur, file=sys.stderr)

        try:
            spec.loader.exec_module = exec_module
        except AttributeError:
            pass
        return spec


try:
    compat_python()
    if os.environ.get("JUICE_PAGE"):
        APRES_IMPORT["webbrowser"] = pages_ici
        demarrage_ici()
    sys.meta_path.insert(0, Guetteur())
except Exception as erreur:
    print("Juice Maker : compatibilité désactivée :", erreur, file=sys.stderr)
