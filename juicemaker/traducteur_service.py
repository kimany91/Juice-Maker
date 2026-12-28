"""Processus de traduction, lancé par traduction.py (« JuiceMaker.exe --traducteur dossier » une fois installé).

Lit une demande JSON par ligne sur l'entrée standard, répond une ligne JSON sur la sortie.
"""

import json
import os
import sys


def servir(dossier):
    import ctranslate2
    import sentencepiece

    modeles = {}

    def modele(sens):
        if sens not in modeles:
            # Lus ici et passés en mémoire : sous Windows, ces bibliothèques n'ouvrent pas un chemin accentué.
            contenus = {}
            for nom in os.listdir(os.path.join(dossier, sens)):
                with open(os.path.join(dossier, sens, nom), "rb") as fichier:
                    contenus[nom] = fichier.read()
            source, cible = contenus.pop("source.spm"), contenus.pop("target.spm")
            modeles[sens] = (
                ctranslate2.Translator(sens, compute_type="int8", inter_threads=1, files=contenus),
                sentencepiece.SentencePieceProcessor(model_proto=source),
                sentencepiece.SentencePieceProcessor(model_proto=cible),
            )
        return modeles[sens]

    entree = open(0, encoding="utf-8", closefd=False)
    sortie = open(1, "w", encoding="utf-8", closefd=False)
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


if __name__ == "__main__":
    servir(sys.argv[1])
