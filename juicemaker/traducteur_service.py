"""Processus de traduction, lancé par traduction.py dans son propre environnement Python.

Lit une demande JSON par ligne sur l'entrée standard, répond une ligne JSON sur la sortie.
"""

import json
import os
import sys

import ctranslate2
import sentencepiece

DOSSIER = sys.argv[1]
modeles = {}


def modele(sens):
    if sens not in modeles:
        chemin = os.path.join(DOSSIER, sens)
        modeles[sens] = (
            ctranslate2.Translator(chemin, compute_type="int8", inter_threads=1),
            sentencepiece.SentencePieceProcessor(model_file=os.path.join(chemin, "source.spm")),
            sentencepiece.SentencePieceProcessor(model_file=os.path.join(chemin, "target.spm")),
        )
    return modeles[sens]


entree = open(sys.stdin.fileno(), encoding="utf-8", closefd=False)
sortie = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False)
for ligne in entree:
    demande = json.loads(ligne)
    try:
        traducteur, source, cible = modele(demande["sens"])
        jetons = [source.encode(t, out_type=str)[:400] + ["</s>"] for t in demande["textes"]]
        resultats = traducteur.translate_batch(jetons, beam_size=2, max_batch_size=2048, batch_type="tokens",
                                               max_decoding_length=512, repetition_penalty=1.1)
        reponse = {"textes": [cible.decode(r.hypotheses[0]) for r in resultats]}
    except Exception as erreur:
        reponse = {"erreur": str(erreur)}
    sortie.write(json.dumps(reponse) + "\n")
    sortie.flush()
