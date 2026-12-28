"""Essai temporaire : une base sous Windows, avec un accent et une espace dans le chemin."""
import ctypes, os, secrets, sys, tempfile, time, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[2]))
dossier = Path(tempfile.gettempdir()) / f"juice é {secrets.token_hex(4)}"
dossier.mkdir()
os.environ["JUICE_RACINE"] = str(dossier)
from juicemaker import bases, outils
outils.preparer_dossiers()
print("admin", getattr(ctypes, "windll", None) and ctypes.windll.shell32.IsUserAnAdmin(), flush=True)
app = types.SimpleNamespace(dossier=dossier / "apps/éa", infos=dict(base=dict(port=0, bases=[["moi", "ma base"]], variables={"P": "{port}"})))
app.dossier.mkdir(parents=True)
for tour in range(2):
    t = time.time()
    try:
        b = bases.prendre(app)
        bases.ajouter_vector()
        print("ouverte", round(time.time() - t, 1), "s", bases.variables(app))
        print(bases.requete(b.port, "SELECT datname, pg_encoding_to_char(encoding), datistemplate FROM pg_database"))
        print(bases.requete(b.port, "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"; CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE TABLE IF NOT EXISTS t (n text); INSERT INTO t VALUES ('ÉTÉ €'); SELECT lower(n), length(n), '[1,2]'::vector <-> '[1,4]' FROM t", "ma base", "moi"))
        t = time.time(); bases.rendre(b); print("fermée", round(time.time() - t, 1), "s", flush=True)
    except Exception as e:
        print("ECHEC", repr(e)); print((app.dossier / "base-outil.log").read_bytes()[-1500:]); print((app.dossier / "base.log").read_bytes()[-1500:] if (app.dossier / "base.log").exists() else "")
