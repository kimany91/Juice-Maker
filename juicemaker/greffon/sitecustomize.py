"""Chargé automatiquement par le Python des projets d'IA (voir ia_locale.py).

Beaucoup de projets écrivent en dur l'adresse d'un service payant. Quand l'IA locale est active,
les clients « openai » et « anthropic » sont dirigés vers elle, quoi que dise le projet.
Sans la variable JUICE_IA, ce fichier ne fait rien.
"""

import os
import sys

ADRESSE = os.environ.get("JUICE_IA")


def detourner(module, classes, adresse):
    for nom in classes:
        classe = getattr(module, nom, None)
        if classe is None:
            continue
        original = classe.__init__

        def init(self, *args, _original=original, **kwargs):
            kwargs.update(base_url=adresse, api_key="juice-maker")
            _original(self, *args, **kwargs)

        classe.__init__ = init


class Guetteur:
    """Laisse l'import se faire normalement, puis applique le détournement."""

    cibles = {
        "openai": (("OpenAI", "AsyncOpenAI"), "/v1"),
        "anthropic": (("Anthropic", "AsyncAnthropic"), ""),
    }

    def find_spec(self, nom, chemin=None, cible=None):
        if nom not in self.cibles:
            return None
        from importlib.util import find_spec

        classes, suffixe = self.cibles.pop(nom)
        spec = find_spec(nom)
        if spec is None or spec.loader is None:
            return None
        executer = spec.loader.exec_module

        def exec_module(module):
            executer(module)
            try:
                detourner(module, classes, ADRESSE + suffixe)
            except Exception as erreur:  # le projet doit démarrer quoi qu'il arrive
                print("Juice Maker : IA locale non branchée :", erreur, file=sys.stderr)

        spec.loader.exec_module = exec_module
        return spec


if ADRESSE:
    sys.meta_path.insert(0, Guetteur())
