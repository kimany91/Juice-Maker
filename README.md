# Juice Maker

Installe et utilise les projets GitHub comme de vraies apps, sans jamais ouvrir l'invite de commandes.

Tu cherches une idée, tu cliques sur **Installer**, et Juice Maker s'occupe du reste : il télécharge le projet, installe tout ce qu'il lui faut dans son propre dossier et lui fabrique une interface. Tes apps apparaissent sous forme de cubes ; un clic les lance.

## Installer Juice Maker

Lance `JuiceMaker-Setup.exe` (Windows 10 ou 11, 64 bits). Aucun droit administrateur n'est demandé, et il n'y a rien d'autre à installer.

Le Setup n'est pas signé : Windows peut afficher « Windows a protégé votre ordinateur ». Clique sur **Informations complémentaires**, puis **Exécuter quand même**.

**[Télécharger la dernière version](https://github.com/kimany91/Juice-Maker/releases/latest/download/JuiceMaker-Setup.exe)**

Ensuite, Juice Maker se met à jour tout seul : il télécharge la nouvelle version en silence et l'installe à l'ouverture suivante, ou tout de suite avec le bouton **Mettre à jour**. Tes apps restent en place.

## Ce qu'il fait

- **Chercher dans tout GitHub**, en français ou en anglais : un thème, un mot-clé, un nom ou l'adresse d'un projet. Les vrais programmes passent avant les tutoriels et les listes de liens.
- **Les grands projets sont épinglés** sous la recherche. yt-dlp, gallery-dl, Whisper, rembg, Demucs, Edge TTS et MarkItDown ont une interface sur mesure : tes vidéos, images et textes sont rangés dans de vrais dossiers (`Juice Maker` dans ton compte Windows), à ouvrir d'un double-clic. Supprimer l'app ne les supprime pas. Les apps les plus étoilées et les plus impressionnantes de GitHub s'installent d'un clic, avec leur propre fenêtre.
- **Installer tout seul** : la bonne version de Python ou de Node.js, les dépendances, les réglages. Chaque projet reste dans son dossier, sans toucher au reste de l'ordinateur.
- **Lire la page GitHub** pour comprendre comment le logiciel s'utilise : étapes d'installation, exemples et options importantes se retrouvent dans l'interface.
- **S'adapter au projet** : une app web s'ouvre directement dans la fenêtre, un programme en ligne de commande devient une vraie app (zone où déposer son image, curseurs, boutons, choix en clair, avant/après), un jeu ou un logiciel s'ouvre dans sa fenêtre. Aucune commande n'est affichée.
- **Traduire en français** les descriptions, les réglages et les apps web, d'office ou app par app. La traduction se fait sur l'ordinateur ; le traducteur est livré avec l'app, rien à télécharger.
- **Se passer de clés** : quand un projet réclame un service d'IA payant, Juice Maker lui fournit une IA gratuite qui tourne sur l'ordinateur (2,7 Go, téléchargée la première fois).

- **WhereMe est fournie d'office** : elle cherche les comptes publics ouverts à ton pseudo et les sites qui ont repris ta photo (Google Lens, Bing, TinEye). Elle ne reconnaît pas les visages, volontairement.
- **PostgreSQL et Milvus sont fournis** aux projets qui rangent leurs données dedans : téléchargés une fois, réglés tout seuls, avec des données séparées dans le dossier de chaque app.

On peut aussi glisser le zip d'un projet dans la fenêtre.

## Ses limites

- Une app installée a accès à tes fichiers, comme n'importe quel logiciel. N'installe que des projets en qui tu as confiance.
- Un projet qui doit être compilé (C++, Rust, Go…) ne marche que si son auteur publie une version prête pour Windows.
- L'IA locale est moins forte que les services payants, et lente sur un ordinateur modeste. Elle ne remplace pas un compte personnel (Discord, Google…).
- Beaucoup de projets d'IA demandent une carte graphique puissante.
- Les logiciels qui ouvrent leur propre fenêtre ne sont pas traduits.
- GitHub limite le nombre de recherches par minute ; Juice Maker relance alors la recherche tout seul.

Tes apps se trouvent dans `%LOCALAPPDATA%\JuiceMaker`. La désinstallation propose de les supprimer aussi.

## Développer

Python 3.11 ou plus récent suffit, sans dépendance :

```
python juice.py                                 # ouvre Juice Maker
python tests/test_lecture.py                    # tests rapides
python tests/test_recherche.py
python tests/test_interface.py
python tests/test_soignees.py
python tests/test_epingles.py                   # installe et utilise les projets épinglés (internet)
python tests/test_complet.py                    # installe et lance de vrais projets (internet)
```

`pywebview` donne la vraie fenêtre ; sans lui, l'interface s'ouvre dans le navigateur. Le Setup est construit et essayé sur Windows par [`setup.yml`](.github/workflows/setup.yml).

Pour publier une version : changer le numéro dans `juicemaker/__init__.py` et décrire les changements dans `NOUVEAUTES.md`. Une fois les tests réussis, elle est publiée et les Juice Maker installés la reçoivent.
