"""Interroge le parseur d'options d'un projet, depuis l'intérieur de son environnement.

Usage : python sonde.py <sortie.json> script|module|fonction <cible>

Le programme est démarré normalement, mais argparse, optparse, click/typer et fire sont remplacés par des
versions qui notent les options attendues puis arrêtent tout, avant que le vrai travail commence.
Ce fichier tourne avec le Python du projet : bibliothèque standard uniquement, compatible 3.7.
"""

import argparse
import inspect
import json
import optparse
import os
import re
import runpy
import sys


def simple(valeur):
    """Valeur par défaut représentable en JSON, sinon None."""
    if isinstance(valeur, (bool, int, float, str)) or valeur is None:
        return None if isinstance(valeur, float) and valeur != valeur else valeur
    if isinstance(valeur, (list, tuple)):
        return [simple(v) if simple(v) is not None else str(v) for v in valeur]
    if isinstance(valeur, os.PathLike):
        return os.fspath(valeur)
    if hasattr(valeur, "value"):  # Enum
        return simple(valeur.value)
    return None


def finir(description):
    if any("--require-virtualenv" in o["options"] for o in description["options"]):
        os._exit(0)  # c'est pip, lancé par le projet : ses options ne nous intéressent pas
    with open(SORTIE, "w", encoding="utf-8") as f:
        json.dump(description, f)
    os._exit(0)


# ----------------------------------------------------------------------------- argparse


def decrire_argparse(parseur):
    options, sous, sous_requis = [], [], False
    for action in parseur._actions:
        genre = type(action).__name__
        if genre == "_SubParsersAction":
            sous_requis = bool(action.required) or not options
            aides = {a.dest: a.help for a in action._choices_actions}
            vus = set()
            for nom, enfant in action.choices.items():
                if id(enfant) in vus:  # alias
                    continue
                vus.add(id(enfant))
                sous.append(dict(decrire_argparse(enfant), nom=nom,
                                 aide=aides.get(nom) or enfant.description or ""))
            continue
        if genre in ("_HelpAction", "_VersionAction"):
            continue
        nature, non = "", ""
        if genre == "_StoreTrueAction":
            nature = "vrai"
        elif genre == "_StoreFalseAction":
            nature = "faux"
        elif genre == "BooleanOptionalAction":
            nature = "bascule"
            non = next((o for o in action.option_strings if o.startswith("--no-")), "")
        elif genre in ("_AppendAction", "_ExtendAction"):
            nature = "ajout"
        elif genre == "_CountAction":
            nature = "compteur"
        elif action.nargs == 0:
            nature = "vrai"
        type_ = getattr(action.type, "__name__", type(action.type).__name__ if action.type else "")
        positionnel = not action.option_strings
        defaut = None if action.default is argparse.SUPPRESS else simple(action.default)
        options.append(dict(
            options=[o for o in action.option_strings if o != non],
            nom=action.dest, type=type_,
            choix=[str(simple(c) if simple(c) is not None else c) for c in action.choices]
            if action.choices else None,
            defaut=defaut, requis=bool(action.required) and not (positionnel and action.nargs == "*"),
            aide="" if action.help in (None, argparse.SUPPRESS) else action.help,
            cachee=action.help is argparse.SUPPRESS,
            metavar=action.metavar if isinstance(action.metavar, str) else "",
            action=nature, nargs=action.nargs, drapeau_non=non))
    return dict(options=options, sous=sous, sous_requis=sous_requis)


def bornes_click(type_):
    if not hasattr(type_, "min") or not hasattr(type_, "max"):
        return {}
    return dict(mini=type_.min, maxi=type_.max)


def installer_argparse():
    original = argparse.ArgumentParser.parse_known_args

    def remplacant(self, args=None, namespace=None):
        # Un parseur sans aide est un pré-parseur (« --config »…) : le vrai vient après.
        if not self.add_help and len(self._actions) < 3:
            return original(self, args, namespace)
        finir(decrire_argparse(self))

    argparse.ArgumentParser.parse_known_args = remplacant


# ----------------------------------------------------------------------------- optparse


def decrire_optparse(parseur):
    options = []
    listes = [parseur.option_list] + [g.option_list for g in parseur.option_groups]
    for option in [o for liste in listes for o in liste]:
        if option.action in ("help", "version") or not option.dest and option.action != "callback":
            continue
        drapeaux = list(option._short_opts) + list(option._long_opts)
        valeur = option.nargs or option.takes_value()
        defaut = parseur.defaults.get(option.dest)
        nature = {"append": "ajout", "count": "compteur", "store_false": "faux"}.get(option.action, "")
        cle = max(drapeaux, key=len).lstrip("-")
        if not valeur and nature != "compteur":
            # Plusieurs options peuvent régler la même valeur (--x / --no-x) : chacune a son bouton.
            nature, defaut = "vrai", False
        options.append(dict(
            options=drapeaux, nom=cle, type=option.type if option.type != "string" else "",
            choix=list(option.choices) if option.choices else None,
            defaut=None if defaut is optparse.NO_DEFAULT or valeur and option.action == "callback" else simple(defaut),
            requis=False, aide="" if option.help == optparse.SUPPRESS_HELP else option.help or "",
            cachee=option.help == optparse.SUPPRESS_HELP, metavar=option.metavar or "", action=nature))
    # optparse ne décrit pas les arguments libres : on les lit dans « usage ».
    usage = re.sub(r"^.*?(%prog|\[?options?\]?)", "", parseur.usage or "", flags=re.I | re.S)
    usage = re.sub(r"\[?options?\]?", "", usage, flags=re.I).strip()
    if usage:
        nom = re.search(r"[A-Za-z][\w-]*", usage)
        options.insert(0, dict(options=[], nom=nom.group(0) if nom else "arguments", nargs="*",
                               requis=not usage.startswith("["), aide=usage))
    return dict(options=options, sous=[])


def installer_optparse():
    def remplacant(self, *args, **kwargs):
        finir(decrire_optparse(self))

    optparse.OptionParser.parse_args = remplacant
    optparse.OptionParser._process_args = remplacant


# ----------------------------------------------------------------------------- click / typer


def decrire_click(commande, contexte=None):
    options = []
    for p in commande.params:
        type_ = p.type
        nom_type = type(type_).__name__
        est_option = p.param_type_name == "option"
        defaut = p.default
        if callable(defaut) or type(defaut).__name__ in ("Sentinel", "UnsetType"):
            defaut = None
        nature = ""
        if est_option and getattr(p, "is_flag", False) and isinstance(simple(defaut), (bool, type(None))):
            nature = "bascule"
        elif est_option and getattr(p, "count", False):
            nature = "compteur"
        elif est_option and p.multiple:
            nature = "ajout"
        genres = {"IntParamType": "int", "FloatParamType": "float", "Path": "path", "File": "file",
                  "TyperPath": "path"}
        aide = getattr(p, "help", "") or ""
        options.append(dict(
            options=list(p.opts) if est_option else [], nom=p.name, type=genres.get(nom_type, nom_type),
            choix=[str(simple(c)) for c in type_.choices] if hasattr(type_, "choices") else None,
            defaut=simple(defaut), requis=bool(p.required), aide=aide,
            cachee=bool(getattr(p, "hidden", False)), metavar=p.metavar or "", action=nature,
            nargs="*" if p.nargs == -1 else p.nargs, secret=bool(getattr(p, "hide_input", False)),
            drapeau_non=next(iter(getattr(p, "secondary_opts", None) or []), ""), **bornes_click(type_)))
    for o in options:
        if o["type"] in ("StringParamType", "Choice", "FuncParamType", "UnprocessedParamType"):
            o["type"] = "str"
    sous = []
    if hasattr(commande, "list_commands"):
        import click
        contexte = click.Context(commande, info_name="x", parent=contexte) \
            if type(commande).__module__.split(".")[0] != "typer" else commande.context_class(
                commande, info_name="x", parent=contexte)
        for nom in commande.list_commands(contexte):
            enfant = commande.get_command(contexte, nom)
            if enfant is not None and not getattr(enfant, "hidden", False):
                sous.append(dict(decrire_click(enfant, contexte), nom=nom, aide=enfant.help or ""))
    return dict(options=options, sous=sous,
                sous_requis=bool(sous) and not getattr(commande, "invoke_without_command", False))


def installer_click():
    def remplacant(self, *args, **kwargs):
        finir(decrire_click(self))

    try:
        import click
        base = getattr(click.core, "Command")
        for classe in {base, *base.__mro__}:
            if classe is not object and "main" in vars(classe):
                classe.main = remplacant
    except ImportError:
        pass
    try:
        import typer.core
        for nom in ("TyperCommand", "TyperGroup"):
            getattr(typer.core, nom).main = remplacant
    except (ImportError, AttributeError):
        pass


# ----------------------------------------------------------------------------- fire


def decrire_fonction(fonction):
    options = []
    try:
        parametres = inspect.signature(fonction).parameters.values()
    except (TypeError, ValueError):
        return dict(options=[], sous=[])
    for p in parametres:
        if p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL) or p.name == "self":
            continue
        sans_defaut = p.default is p.empty
        annotation = "" if p.annotation is p.empty else getattr(p.annotation, "__name__", str(p.annotation))
        est_bool = isinstance(p.default, bool) or annotation == "bool"
        options.append(dict(
            options=["--" + p.name], nom=p.name, type=annotation if annotation in ("int", "float") else "",
            defaut=None if sans_defaut else simple(p.default), requis=sans_defaut and not est_bool,
            aide="", action="bascule" if est_bool else "", drapeau_non="--no" + p.name))
    return dict(options=options, sous=[])


def installer_fire():
    try:
        import fire
    except ImportError:
        return

    def remplacant(component=None, *args, **kwargs):
        if inspect.isclass(component):
            base = decrire_fonction(component)
            base["sous"] = [
                dict(decrire_fonction(f), nom=n, aide=(f.__doc__ or "").strip())
                for n, f in inspect.getmembers(component, callable) if not n.startswith("_")]
            base["sous_requis"] = True
            finir(base)
        if callable(component):
            finir(decrire_fonction(component))
        membres = component if isinstance(component, dict) else {}
        finir(dict(options=[], sous_requis=True, sous=[
            dict(decrire_fonction(f), nom=n, aide=(f.__doc__ or "").strip())
            for n, f in membres.items() if callable(f)]))

    fire.Fire = remplacant
    if hasattr(fire, "core"):
        fire.core.Fire = remplacant


if __name__ == "__main__":
    SORTIE, MODE, CIBLE = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
    # Notre dossier ne doit pas masquer les modules du projet.
    sys.path.pop(0)
    installer_argparse()
    installer_optparse()
    installer_click()
    installer_fire()
    if MODE == "script":
        sys.argv = [CIBLE]
        sys.path.insert(0, os.path.dirname(os.path.abspath(CIBLE)))
        runpy.run_path(CIBLE, run_name="__main__")
    elif MODE == "module":
        sys.argv = [CIBLE]
        sys.path.insert(0, os.getcwd())
        runpy.run_module(CIBLE, run_name="__main__", alter_sys=True)
    else:
        import importlib

        module, _, fonction = CIBLE.partition(":")
        sys.argv = [module]
        sys.path.insert(0, os.getcwd())
        objet = importlib.import_module(module)
        for partie in fonction.split("."):
            objet = getattr(objet, partie)
        objet()
