"""Petits projets représentatifs, fabriqués en mémoire sous forme de zips GitHub."""

import io
import json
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

# Range ses données dans PostgreSQL, que son Docker aurait fourni.
VISITES = """
import os
import psycopg2
from flask import Flask
app = Flask(__name__)

@app.get("/")
def accueil():
    with psycopg2.connect(os.environ["DATABASE_URL"]) as base, base.cursor() as c:
        c.execute("INSERT INTO visites (nom) VALUES ('été') RETURNING nom, (SELECT count(*) FROM visites)")
        nom, avant = c.fetchone()
        return f"{nom} {avant}"

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
"""
VISITES_SQL = """
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS vector;
\\echo tables
CREATE TABLE visites (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), nom text NOT NULL, sens vector(3) DEFAULT '[1,2,3]');
INSERT INTO visites (nom) VALUES ('première');
"""
# Cherche le texte le plus proche dans Milvus, avec l'écriture des projets de 2023.
MEMOIRE = """
import os
from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, connections, utility
connections.connect("default", host=os.getenv("MILVUS_HOST", "milvus-standalone"), port=os.getenv("MILVUS_PORT", "19530"))
if not utility.has_collection("textes"):
    champs = [FieldSchema("id", DataType.INT64, is_primary=True, auto_id=True), FieldSchema("texte", DataType.VARCHAR, max_length=100),
              FieldSchema("sens", DataType.FLOAT_VECTOR, dim=2)]
    textes = Collection("textes", CollectionSchema(champs))
    textes.insert([["chat", "vélo"], [[1.0, 0.0], [0.0, 1.0]]])
    textes.flush()
    textes.create_index("sens", {"index_type": "IVF_FLAT", "metric_type": "L2", "params": {"nlist": 4}})
textes = Collection("textes")
textes.load()
trouve = textes.search([[0.1, 0.9]], "sens", {"metric_type": "L2", "params": {"nprobe": 4}}, limit=1, output_fields=["texte"])
print("trouvé :", trouve[0][0].entity.get("texte"), textes.num_entities)
"""

# Le nom de sa base ne se devine pas en lisant son code.
BOUTIQUE = """
import psycopg2
base = psycopg2.connect(host="localhost", dbname="-".join(["ma", "boutique"]), user="".join(["mar", "chand"]), password="x")
print("ouvert par", base.get_dsn_parameters()["user"])
"""

# Ses tables sont créées par un script à lui.
CARNET = """
const express = require("express");
const { Pool } = require("pg");
const pool = new Pool({ host: process.env.DB_HOST, port: process.env.DB_PORT, user: process.env.DB_USER,
                        password: process.env.DB_PASSWORD, database: process.env.DB_NAME });
const app = express();
app.get("/", async (q, r) => r.send("carnet : " + (await pool.query("SELECT texte FROM notes")).rows[0].texte));
app.listen(process.env.PORT || 3000);
"""
CARNET_TABLES = """
const { Client } = require("pg");
const c = new Client();
c.connect().then(() => c.query("CREATE TABLE IF NOT EXISTS notes (texte text); INSERT INTO notes VALUES ('prêt')")).then(() => c.end());
"""

# N'écoute que sur l'adresse du réseau (192.168…), pas sur 127.0.0.1.
RESEAU = """
import http.server, socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.connect(("8.8.8.8", 53))
ip = s.getsockname()[0]
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(b"page du reseau")
    def log_message(self, *a): pass
serveur = http.server.HTTPServer((ip, 0), Page)
print("Running on %s:%d" % serveur.server_address, flush=True)
serveur.serve_forever()
"""
# Un outil en ligne de commande qui ouvre lui-même le navigateur, sans rien écrire.
NAVIGATEUR = """
import argparse, http.server, webbrowser
p = argparse.ArgumentParser()
p.add_argument("--name", default="Kim")
a = p.parse_args()
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(b"page de " + a.name.encode())
    def log_message(self, *a): pass
serveur = http.server.HTTPServer(("127.0.0.1", 0), Page)
webbrowser.open("http://localhost:%d/" % serveur.server_address[1])
serveur.serve_forever()
"""
# Une app web muette, sur un port imprévisible.
MUETTE = """
import logging, socket
import flask.cli
from flask import Flask
logging.disable(logging.CRITICAL)
flask.cli.show_server_banner = lambda *a: None
app = Flask(__name__)
@app.route("/")
def accueil(): return "page muette"
if __name__ == "__main__":
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    app.run(host="0.0.0.0", port=port)
"""
# Un outil qui propose sa propre page avec --web.
OPTION_WEB = """
import argparse, http.server
p = argparse.ArgumentParser()
p.add_argument("--color", default="red", help="Colour to use")
p.add_argument("--web", metavar="PORT", type=int, nargs="?", const=5000, default=None, help="Launch the web interface on the specified port")
a = p.parse_args()
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(b"page web")
    def log_message(self, *a): pass
if a.web: http.server.HTTPServer(("127.0.0.1", a.web), Page).serve_forever()
print("sans page")
"""

PROJETS = {
    "avec-serveur": {"main.py": "print('jamais')\n", "requirements.txt": "psycopg2-binary\npymongo\n",
                     "docker-compose.yml": "services:\n  db:\n    image: pgvector/pgvector:pg16\n  v:\n    image: mongo:7\n"},
    "visites": {"app.py": VISITES, "requirements.txt": "flask\npsycopg2-binary\n", "sql/init.sql": VISITES_SQL,
                ".env.example": "# La base\nDATABASE_URL=postgresql://visiteur:${DB_PASSWORD}@db:5432/visites?sslmode=require\nDB_PASSWORD=change-me\n",
                "docker-compose.yml": "services:\n  db:\n    image: postgres:16\n    volumes:\n      - ./sql:/docker-entrypoint-initdb.d\n"},
    "carnet": {"server.js": CARNET, "tables.js": CARNET_TABLES, ".env.example": "DB_HOST=postgres\nDB_PORT=5432\nDB_USER=carnet\nDB_PASSWORD=\nDB_NAME=carnet_dev\n",
               "package.json": json.dumps(dict(name="carnet", scripts={"start": "node server.js", "db:migrate": "node tables.js"}, dependencies={"express": "^4", "pg": "^8"}))},
    "memoire": {"main.py": MEMOIRE, "requirements.txt": "pymilvus==2.4.9\nsetuptools<80\nmarshmallow<4\n",
                "docker-compose.yml": "services:\n  standalone:\n    image: milvusdb/milvus:v2.4.0\n"},
    "boutique": {"main.py": BOUTIQUE, "requirements.txt": "psycopg2-binary\n"},
    "page-reseau": {"main.py": RESEAU},
    "page-navigateur": {"main.py": NAVIGATEUR},
    "page-muette": {"app.py": MUETTE, "requirements.txt": "flask\n"},
    "option-web": {"main.py": OPTION_WEB},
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
