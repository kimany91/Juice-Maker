"""Chargé automatiquement par le Python de chaque projet lancé par Juice Maker.

1. Compatibilité : redonne aux vieux projets les noms retirés des bibliothèques récentes.
2. IA locale (si JUICE_IA est défini) : dirige les clients « openai » et « anthropic » vers l'IA
   installée sur l'ordinateur, même quand le projet écrit en dur l'adresse d'un service payant.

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
    sys.meta_path.insert(0, Guetteur())
except Exception as erreur:
    print("Juice Maker : compatibilité désactivée :", erreur, file=sys.stderr)
