"""Les autres façons d'écrire un pseudo, de la plus proche à la plus lointaine."""

import re

LETTRES = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"}
VALIDE = re.compile(r"(?!\.)[\w.\-]{3,30}(?<!\.)")


def morceaux(pseudo):
    """« jnx_90 » -> ["jnx", "90"] ; « LeoGamer.fr » -> ["leo", "gamer", "fr"] ; « k1many » reste entier."""
    pseudo = re.sub(r"([a-z])([A-Z])(?=[a-z])", r"\1 \2", pseudo)
    return re.findall(r"[^\W\d_]+(?:\d[^\W\d_]+)*|\d+", pseudo.lower())


def annees(nombre):
    """90 <-> 1990, 07 <-> 2007."""
    if re.fullmatch(r"(19[5-9]|20[0-3])\d", nombre):
        return [nombre[2:]]
    if len(nombre) == 2:
        return ["20" + nombre] if int(nombre) < 30 else ["19" + nombre] if int(nombre) >= 50 else []
    return []


def variantes(pseudo, maximum=20):
    bouts = morceaux(pseudo)
    if not bouts:
        return []
    signes = re.findall(r"(?<=\w)[._\-](?=\w)|(?<=[^\W_])_(?=[^\W_])", pseudo)
    signe = signes[0] if signes else ""
    mots, fin = (bouts[:-1], bouts[-1]) if len(bouts) > 1 and bouts[-1].isdigit() else (bouts, "")
    colle, nom = "".join(bouts), "".join(mots)

    def ecrire(noms, nombre=fin, avec=None):
        return (signe if avec is None else avec).join([*noms, *([nombre] if nombre else [])])

    liste = []
    # 1. La même chose, avec un autre signe entre les morceaux.
    if len(bouts) > 1:
        liste += [s.join(bouts) for s in ("_", ".", "", "-")]
    # 2. L'année en entier ou en court.
    for annee in annees(fin):
        liste += [ecrire(mots, annee), ecrire(mots, annee, ""), ecrire(mots, annee, "_"), ecrire(mots, annee, ".")]
    # 3. Un tiret bas autour, quand le pseudo était déjà pris.
    liste += [colle + "_", "_" + colle, ecrire(bouts, "") + "_"]
    # 4. Une lettre de moins ou de plus.
    dernier = mots[-1]
    if len(dernier) >= 3:
        liste.append(ecrire([*mots[:-1], dernier[:-1]]))
    liste.append(ecrire([*mots[:-1], dernier + dernier[-1]]))
    liste.append(ecrire([re.sub(r"(.)\1+", r"\1", m) for m in mots]))
    # 5. Des chiffres à la place des lettres, ou l'inverse.
    liste.append(ecrire([re.sub(r"(?<=[a-z])[013457](?=[a-z])", lambda c: LETTRES[c[0]], m) for m in mots]))
    if "o" in nom:
        liste.append(ecrire([m.replace("o", "0") for m in mots]))
    # 6. Sans le nombre, ou le nombre devant.
    if fin:
        liste += [ecrire(mots, ""), nom + "_", fin + nom, fin + "_" + nom]
    # 7. Les ajouts classiques.
    liste += [nom + "off", nom + "_off", "its" + nom, "the" + nom, "real" + nom]
    vues = {pseudo.lower()}
    gardees = []
    for v in liste:
        if VALIDE.fullmatch(v) and not v.isdigit() and v not in vues:
            vues.add(v)
            gardees.append(v)
    return gardees[:maximum]
