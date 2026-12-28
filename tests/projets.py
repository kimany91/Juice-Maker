"""Petits projets représentatifs, fabriqués en mémoire sous forme de zips GitHub."""

import io
import zipfile

IMAGE = """
import argparse
from PIL import Image

def main():
    p = argparse.ArgumentParser(description="Turn any image into pixel art")
    p.add_argument("input", help="Image to convert")
    p.add_argument("-o", "--output", default="pixel.png")
    p.add_argument("--size", type=int, default=16, help="Pixels across (default: %(default)s)")
    p.add_argument("--palette", choices=["full", "gray"], default="full")
    p.add_argument("--invert", action="store_true")
    a = p.parse_args()
    image = Image.open(a.input).convert("L" if a.palette == "gray" else "RGB")
    image.resize((a.size, a.size), Image.ANTIALIAS).save(a.output)
    print("Enregistré :", a.output, "é")

if __name__ == "__main__":
    main()
"""

FLASK = """
import os, webbrowser
from flask import Flask

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

@app.route("/")
def accueil():
    return "bonjour " + str(len(app.secret_key))

if __name__ == "__main__":
    webbrowser.open("http://127.0.0.1:5000")
    app.run(debug=True)
"""

CLICK = """
import click

@click.group()
def cli():
    pass

@cli.command()
@click.argument("name")
@click.option("--count", default=1, help="How many times")
@click.option("--shout/--no-shout", default=False)
def hello(name, count, shout):
    "Say hello"
    for _ in range(count):
        print("HELLO" if shout else "hello", name)

@cli.command()
def bye():
    "Say goodbye"
    print("bye")

if __name__ == "__main__":
    cli()
"""

NODE = """
const express = require("express");
const app = express();
app.get("/", (q, r) => r.send("salut de node"));
app.listen(process.env.PORT || 3000);
"""

PROJETS = {
    # Lit un site qui n'a plus la même forme (sans réseau : la page est écrite ici).
    "profil-lecteur": {
        "README.md": "# Profil lecteur\n\nReads a public profile.\n\n```\npython profil.py --username bob\n```\n",
        "profil.py": """import argparse, re, urllib.request
SITE = "https://www.exemple.com/@"
p = argparse.ArgumentParser()
p.add_argument("--username", required=True, help="Profile username")
a = p.parse_args()
page = "<html>nouvelle page</html>"
print(re.findall("id=__OLD_DATA__", page)[0])
"""},
    # Le vrai code est encodé : refusé avant d'installer quoi que ce soit.
    "code-cache": {
        "README.md": "# Code cache\n",
        "main.py": "import base64, zlib\nexec(zlib.decompress(base64.b64decode('" + "aB3x" * 300 + "')))\n"},
    "pixel-art": {
        "pixelize.py": IMAGE,
        "README.md": "# Pixel art\n\nTurn any photo into charming pixel art in one click.\n\n"
                     "```\npython pixelize.py photo.png --size 8 --palette gray\n```\n",
    },
    "site-flask": {
        "app.py": FLASK, "requirements.txt": "flask\n",
        ".env.example": "SECRET_KEY=change_me\nTITLE=Demo\n",
    },
    "salutations": {
        "main.py": CLICK, "requirements.txt": "click\n",
        "README.md": "# Salutations\n\n```bash\npython main.py hello Bob --count 2 --shout\n```\n",
    },
    "quiz": {"quiz.py": "nom = input('Ton nom ? ')\nprint('Salut', nom)\nimport importlib\nimportlib.import_module('emoji')\n"},
    "page": {"index.html": "<h1>coucou</h1>", "style.css": "h1 { color: red }"},
    "serveur-node": {
        "package.json": '{"name": "serveur-node", "scripts": {"start": "node server.js"}, "dependencies": {"express": "^4"}}',
        "server.js": NODE,
    },
}


def zipper(nom: str, fichiers: dict | None = None) -> bytes:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        for chemin, contenu in (fichiers or PROJETS[nom]).items():
            z.writestr(f"{nom}-main/{chemin}", contenu)
    return tampon.getvalue()
