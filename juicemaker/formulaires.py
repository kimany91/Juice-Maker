"""Transforme les options d'un script en formulaire, puis le formulaire rempli en commande.

Les options viennent de trois sources, de la plus fiable à la moins fiable :
    1. la sonde (sonde.py), qui interroge le vrai parseur du projet une fois installé ;
    2. le code source, lu sans l'exécuter ;
    3. le texte affiché par « --help ».
Toutes produisent la même description brute, convertie ici en champs.

Un formulaire : {"champs": [...], "sous": [{"nom", "aide", "champs", "sous"}], "sous_requis": bool}
"""

from __future__ import annotations

import ast
import re

IGNORES = {"help", "version", "install_completion", "show_completion"}
MOTS_SORTIE = re.compile(r"(^|_)(out|output|save|dest|destination|export|result|results|outfile|outdir)(_|$)")
MOTS_DOSSIER = re.compile(r"(dir|folder|directory|root|dossier)s?$|(^|_)(dir|folder)(_|$)")
MOTS_FICHIER = re.compile(  # « input_x » ou « x_image », mais pas « audio_format », « wait_for_video » ni « source_address »
    r"^input(_|$)|^(?!(recode|remux|wait|keep|convert|extract|write|embed|print|split|no|use|with|is|has|max|min|num|list)_)(\w+_)?"
    r"(file|files|filename|filepath|path|paths|inputs|image|images|img|video|videos|audio|source"
    r"|src|config|cfg|ckpt|checkpoint|weights|csv|json|pdf|infile|fichier|photo|mask|document)$")
MOTS_LONGS = re.compile(r"(^|_)(prompt|text|texte|message|description|question|content|sentence)s?(_|$)")
MOTS_SECRETS = re.compile(r"(api_?key|token|password|passwd|secret)$")


def libelle(nom: str) -> str:
    mots = re.sub(r"[-_.]+", " ", nom).strip()
    return mots[:1].upper() + mots[1:]


def champ(brut: dict) -> dict | None:
    """Convertit une option brute en champ d'interface (type de contrôle, libellé…)."""
    options = brut.get("options") or []
    nom = brut.get("nom") or (max(options, key=len).lstrip("-") if options else "")
    cle = nom.replace("-", "_").lower()
    if not nom or cle in IGNORES or brut.get("cachee"):
        return None
    drapeau = next((o for o in options if o.startswith("--")), options[0] if options else "")
    defaut = brut.get("defaut")
    type_, action, nargs = brut.get("type") or "", brut.get("action") or "", brut.get("nargs")
    aide = re.sub(r"\s+", " ", str(brut.get("aide") or "")).strip()
    aide = aide.replace("%(default)s", str(defaut)).replace("%%", "%")

    resultat = dict(
        cle=nom, drapeau=drapeau, drapeaux=options, libelle=libelle(drapeau.lstrip("-") or str(brut.get("metavar") or nom)),
        aide=aide, defaut=defaut, requis=bool(brut.get("requis")),
        multiple=nargs in ("*", "+") or (isinstance(nargs, int) and nargs > 1) or action == "ajout",
        repete=action == "ajout",
    )
    if isinstance(nargs, int) and nargs > 1:
        resultat["cases"] = nargs
    if brut.get("mini") is not None or brut.get("maxi") is not None:
        resultat.update(mini=brut.get("mini"), maxi=brut.get("maxi"))
    if action in ("vrai", "faux", "bascule"):
        resultat.update(genre="bascule", requis=False, multiple=False,
                        defaut=bool(defaut) if defaut is not None else action == "faux",
                        inverse=action == "faux", drapeau_non=brut.get("drapeau_non") or "")
        return resultat
    if action == "compteur":
        resultat.update(genre="entier", compteur=True, multiple=False, defaut=defaut or 0)
        return resultat

    choix = {str(c) for c in brut.get("choix") or []}
    if not action and not resultat["multiple"] and (isinstance(defaut, bool) and choix <= {"True", "False"}):
        # « --fp16 True » : un interrupteur comme un autre, mais qui s'écrit avec sa valeur.
        resultat.update(genre="bascule", requis=False, defaut=defaut, ecrit_valeur=True)
        return resultat

    if brut.get("choix"):
        genre = "choix"
        resultat["choix"] = [str(c) for c in brut["choix"]]
    elif re.search(r"(^|_)int(eger|range)?($|_)", type_, re.I) or (
            type_ not in ("str", "string") and isinstance(defaut, int) and not re.search("float", type_, re.I)):
        genre = "entier"
    elif re.search(r"(^|_)float(range)?($|_)", type_, re.I) or (type_ not in ("str", "string") and isinstance(defaut, float)):
        genre = "nombre"
    elif MOTS_SECRETS.search(cle):
        genre = "secret"
    elif brut.get("secret"):
        genre = "secret"
    elif MOTS_LONGS.search(cle) and not re.search(r"file|path|dir", cle):
        genre = "zone"
    elif MOTS_SORTIE.search(cle):
        genre = "dossier" if MOTS_DOSSIER.search(cle) else "sortie"
    elif MOTS_DOSSIER.search(cle):
        genre = "dossier"
    elif type_ in ("Path", "File", "FileType", "filename", "path", "file") or MOTS_FICHIER.search(cle) \
            or re.fullmatch(r"\W*(file|path|filename|file_?path)s?\W*", str(brut.get("metavar") or "").lower()):
        # « --source » désigne souvent un fichier, mais parfois un nom : le champ reste modifiable.
        genre = "fichier"
    else:
        genre = "texte"
    resultat["genre"] = genre
    if isinstance(defaut, (list, tuple)):
        resultat["defaut"] = "\n".join(str(d) for d in defaut)
        resultat["multiple"] = True
    return resultat


def formulaire(brut: dict) -> dict:
    """Convertit une commande brute (et ses sous-commandes) en formulaire."""
    champs, vus = [], set()
    for option in brut.get("options", []):
        c = champ(option)
        if c and c["cle"] not in vus:
            vus.add(c["cle"])
            champs.append(c)
    return dict(
        champs=champs, sous_requis=bool(brut.get("sous_requis")),
        sous=[dict(nom=s["nom"], aide=str(s.get("aide") or "").strip().split("\n")[0], **formulaire(s))
              for s in brut.get("sous", [])],
    )


# --------------------------------------------------------------------------- lecture du code


def _constante(noeud):
    try:
        return ast.literal_eval(noeud)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def _nom_type(noeud) -> str:
    if isinstance(noeud, ast.Attribute):
        return noeud.attr
    if isinstance(noeud, ast.Call):
        return _nom_type(noeud.func)
    return getattr(noeud, "id", "")


ACTIONS = {"store_true": "vrai", "store_false": "faux", "append": "ajout", "count": "compteur",
           "extend": "ajout", "BooleanOptionalAction": "bascule"}


def champs_depuis_code(arbre: ast.AST) -> dict:
    """Lit les add_argument() et les décorateurs click sans exécuter le code."""
    options, clicks = [], []
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.Call) or not isinstance(noeud.func, ast.Attribute):
            continue
        methode = noeud.func.attr
        noms = [n for n in (_constante(a) for a in noeud.args) if isinstance(n, str)]
        mots = {m.arg: m.value for m in noeud.keywords if m.arg}
        if methode == "add_argument" and noms:
            action = _constante(mots["action"]) if "action" in mots else None
            if "action" in mots and action is None:
                action = _nom_type(mots["action"])
            if action in ("help", "version"):
                continue
            drapeaux = [n for n in noms if n.startswith("-")]
            nargs = _constante(mots["nargs"]) if "nargs" in mots else None
            options.append(dict(
                options=drapeaux, nom=(_constante(mots["dest"]) if "dest" in mots else None)
                or (max(drapeaux, key=len).lstrip("-") if drapeaux else noms[0]),
                type=_nom_type(mots["type"]) if "type" in mots else "",
                choix=_constante(mots["choices"]) if "choices" in mots else None,
                defaut=_constante(mots["default"]) if "default" in mots else None,
                requis=bool(_constante(mots["required"])) if "required" in mots
                else not drapeaux and nargs not in ("?", "*"),
                aide=_constante(mots["help"]) if "help" in mots else "",
                metavar=_constante(mots["metavar"]) if "metavar" in mots else "",
                action=ACTIONS.get(action, ""), nargs=nargs, position=noeud.lineno))
        elif methode in ("option", "argument") and noms and _nom_type(noeud.func.value) == "click":
            drapeaux = [n for n in noms if n.startswith("-")]
            longs = [d for d in drapeaux if d.startswith("--")]
            principal, _, non = (longs or drapeaux or [""])[0].partition("/")
            type_ = _nom_type(mots["type"]) if "type" in mots else ""
            choix = None
            if type_ == "Choice" and isinstance(mots["type"], ast.Call) and mots["type"].args:
                choix, type_ = _constante(mots["type"].args[0]), ""
            est_bascule = "is_flag" in mots or bool(non)
            clicks.append(dict(
                options=[d.partition("/")[0] for d in drapeaux],
                nom=(principal or noms[0]).lstrip("-"), type=type_, choix=choix,
                defaut=_constante(mots["default"]) if "default" in mots else None,
                requis=bool(_constante(mots["required"])) if "required" in mots else not drapeaux,
                aide=_constante(mots["help"]) if "help" in mots else "", drapeau_non=non.strip(),
                action="bascule" if est_bascule else "ajout" if "multiple" in mots else "",
                nargs="*" if "nargs" in mots and _constante(mots["nargs"]) == -1 else None,
                position=noeud.lineno))
    toutes = sorted(options + clicks, key=lambda o: o["position"])
    return formulaire(dict(options=toutes))


# --------------------------------------------------------------------------- lecture de --help


def champs_depuis_aide(texte: str) -> dict:
    """Devine les options d'après un texte d'aide (commander, yargs, programmes divers)."""
    options, sous = [], []
    section = ""
    usage = re.search(r"usage:?\s*(.*)", texte, re.I)
    if usage:
        for m in re.finditer(r"(?<![\w=-])([<\[])([\w.-]+?)(\.\.\.)?[>\]](\.\.\.)?", usage[1]):
            if m[2].lower() not in ("options", "command", "commands", "option", "flags", "args", "arguments"):
                options.append(dict(options=[], nom=m[2], requis=m[1] == "<",
                                    nargs="*" if m[3] or m[4] else None))
    for ligne in texte.splitlines():
        titre = re.match(r"^(\S.*?):\s*$", ligne)
        if titre:
            section = titre[1].lower()
            continue
        m = re.match(r"^\s+(-\w)?(?:,?\s*)?(--[\w-]+)?(?:[ =]([<\[][^>\]]+[>\]]|[A-Z][A-Z_]+))?(?:\s{2,}(.*))?$", ligne)
        if m and (m[1] or m[2]):
            aide = re.sub(r"\[(boolean|string|number|array|count)\]", "", m[4] or "").strip()
            valeur = (m[3] or "").strip("<>[]")
            if not valeur and re.search(r"\[(string|number|array)\]", m[4] or ""):
                valeur = "valeur"
            non = m[2] and m[2].startswith("--no-")
            defaut = re.search(r"[(\[]default:?\s*\"?([^\")\]]+)\"?[)\]]", aide, re.I)
            choix = re.search(r"[(\[]choices:\s*([^)\]]+)[)\]]", aide, re.I)
            options.append(dict(
                options=[o for o in (m[1], m[2]) if o], nom=(m[2] or m[1]).lstrip("-"), aide=aide,
                metavar=valeur, action="" if valeur else "vrai",
                defaut=defaut[1] if defaut and valeur else (False if non else None),
                choix=re.findall(r"[^\s,\"']+", choix[1]) if choix else None))
        elif "command" in section:
            m = re.match(r"^\s{1,6}([a-z][\w:-]*)(?:\|\w+)?(?:\s\S+)*?(?:\s{2,}(.*))?$", ligne)
            if m and m[1] != "help":
                sous.append(dict(nom=m[1], aide=m[2] or "", options=[]))
    return formulaire(dict(options=options, sous=sous))


# --------------------------------------------------------------------------- formulaire -> commande


def arguments(formulaire_: dict, valeurs: dict) -> list[str]:
    """Construit les arguments. Seules les valeurs différentes du défaut sont transmises.

    valeurs : {"champs": {cle: valeur}, "sous": nom choisi, "sous_valeurs": {...}, "libre": texte}
    """
    saisies = valeurs.get("champs") or {}
    positions: list[str] = []
    options: list[str] = []
    for c in formulaire_.get("champs", []):
        valeur = saisies.get(c["cle"])
        if c["genre"] == "bascule":
            if valeur is None or bool(valeur) == bool(c["defaut"]):
                continue
            if c.get("ecrit_valeur"):
                options += [c["drapeau"], str(bool(valeur))]
            elif valeur and not c.get("inverse"):
                options.append(c["drapeau"])
            elif not valeur and c.get("drapeau_non"):
                options.append(c["drapeau_non"])
            elif not valeur and c.get("inverse"):
                options.append(c["drapeau"])
            continue
        if c.get("compteur"):
            options += [c["drapeau"]] * max(0, int(valeur or 0) - int(c["defaut"] or 0))
            continue
        texte = "" if valeur is None else str(valeur)
        if not c["multiple"]:
            texte = texte.strip() if c["genre"] != "zone" else texte
        if texte == "" or texte == "" + str(c["defaut"] if c["defaut"] is not None else ""):
            if texte == "" or c["drapeau"]:
                if texte == "" and c["requis"]:
                    raise ValueError(f"Il manque « {c['libelle']} ».")
                continue
        if c["genre"] in ("entier", "nombre") and not c["multiple"]:
            try:
                float(texte.replace(",", "."))
                texte = texte.replace(",", ".")
            except ValueError:
                raise ValueError(f"« {c['libelle']} » doit être un nombre.") from None
        elements = [v.strip() for v in texte.splitlines() if v.strip()] if c["multiple"] else [texte]
        if not c["drapeau"]:
            positions += elements
        elif c.get("repete"):
            for e in elements:
                options += [c["drapeau"], e]
        elif len(elements) == 1 and elements[0].startswith("-") and c["drapeau"].startswith("--"):
            options.append(f"{c['drapeau']}={elements[0]}")
        else:
            options += [c["drapeau"], *elements]
    resultat = positions + options
    libre = (valeurs.get("libre") or "").strip()
    if libre:
        resultat += decouper(libre)
    sous = {s["nom"]: s for s in formulaire_.get("sous", [])}
    choisi = valeurs.get("sous")
    if choisi in sous:
        resultat += [choisi, *arguments(sous[choisi], valeurs.get("sous_valeurs") or {})]
    elif sous and formulaire_.get("sous_requis"):
        raise ValueError("Choisis d'abord une action.")
    return resultat


def decouper(texte: str) -> list[str]:
    """Découpe une ligne d'arguments en respectant les guillemets (et les \\ de Windows)."""
    return [a or b or c for a, b, c in re.findall(r"\"([^\"]*)\"|'([^']*)'|(\S+)", texte)]
