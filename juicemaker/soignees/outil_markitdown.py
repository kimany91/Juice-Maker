"""MarkItDown : le texte d'un PDF, d'un document Word, d'un tableau, d'une présentation…"""

import threading

from atelier import Erreur, Tache, en_taches

FICHE = dict(
    jus=2, nom="MarkItDown", entree="fichiers", accepte=".pdf,.docx,.pptx,.xlsx,.xls,.csv,.html,.htm,.epub,.msg,.txt,.json,.xml", verbe="Extraire le texte", parallele=1, contenu="documents",
    invite="Dépose un PDF, un Word, un Excel, un PowerPoint…", accroche="Le texte et les tableaux de tes documents, propres et prêts à copier. Rien ne sort de ton PC.",
    vide="Le texte de tes documents arrivera ici. Ouvre-le pour le lire ou le copier.", options=[],
)
_verrou, _outil = threading.Lock(), None


def preparer(source, options, dossier, vu) -> list[Tache]:
    return en_taches(source, options, dossier)


def faire(tache: Tache) -> None:
    global _outil
    from markitdown import MarkItDown

    tache.dire("Lecture du document")
    with _verrou:
        _outil = _outil or MarkItDown(enable_plugins=False)
    try:
        texte = _outil.convert_local(str(tache.source)).text_content.strip()
    except Exception as erreur:
        raise Erreur("Je n'arrive pas à lire ce document. Il est peut-être abîmé, ou protégé par un mot de passe.") from erreur
    if not texte:
        raise Erreur("Ce document ne contient pas de texte : c'est sans doute une image scannée.")
    sortie = tache.temporaire / "texte.md"
    sortie.write_text(texte, encoding="utf-8")
    tache.ranger(sortie, tache.source.stem)
