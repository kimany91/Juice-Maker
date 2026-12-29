"""Photos de profil : téléchargement, miniature, et « est-ce la même image ? ».

On compare des images, pas des visages : seule une copie (recadrée, réduite, recompressée) de la même photo ressort.
"""

import hashlib
import io
import ipaddress
import socket
import urllib.request
from math import sqrt
from urllib.parse import urlsplit

from PIL import Image, ImageOps, ImageStat

try:  # les photos des téléphones
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

COTE = 16
PROCHE = 80  # premier tri, sur 256 : deux photos différentes sont autour de 100
PAREILLE = 0.94  # ressemblance finale, sur 1
POIDS_MAX = 5_000_000
Image.MAX_IMAGE_PIXELS = 60_000_000


def empreinte(image):
    """L'image en tout petit, et où elle s'éclaircit de gauche à droite : ne change presque pas quand on la réduit."""
    pixels = image.convert("L").resize((COTE + 1, COTE), Image.Resampling.BILINEAR).tobytes()
    bits = 0
    for ligne in range(COTE):
        for rang in range(ligne * (COTE + 1), ligne * (COTE + 1) + COTE):
            bits = bits << 1 | (pixels[rang] < pixels[rang + 1])
    return bits, pixels


def ressemblance(a, b):
    """1 : les mêmes zones claires et sombres, quelles que soient la luminosité et le contraste."""
    n, ma, mb = len(a), sum(a) / len(a), sum(b) / len(b)
    haut = sum(x * y for x, y in zip(a, b)) / n - ma * mb
    bas = sqrt(max(sum(x * x for x in a) / n - ma * ma, 0) * max(sum(y * y for y in b) / n - mb * mb, 0))
    return haut / bas if bas > 1 else 0


def ouvrir(octets):
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(octets)))
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
    return image.convert("RGB")


def en_jpeg(octets):
    sortie, image = io.BytesIO(), ouvrir(octets)
    image.thumbnail((1600, 1600))
    image.save(sortie, "JPEG", quality=90)
    return sortie.getvalue()


def lisible(image):
    """Une image presque unie (avatar par défaut) ressemblerait à n'importe quoi."""
    return ImageStat.Stat(image.convert("L").resize((32, 32))).stddev[0] > 12


def decoupes(octets):
    """Les empreintes de tous les carrés qu'on aurait pu garder de cette photo pour un profil."""
    image = ouvrir(octets).convert("L")
    image.thumbnail((256, 256))
    if not lisible(image):
        return []
    largeur, hauteur = image.size
    trouvees = {empreinte(image)}
    for part in (1, .92, .84, .76, .68, .6, .52, .45):
        cote = round(min(largeur, hauteur) * part)
        if cote < 48:
            break
        pas = max(3, cote // 20)
        for x in range(0, largeur - cote + 1, pas):
            for y in range(0, hauteur - cote + 1, pas):
                trouvees.add(empreinte(image.crop((x, y, x + cote, y + cote))))
    return list(trouvees)


def meme_photo(profil, miennes):
    if profil is None:
        return False
    proches = sorted(((profil[0] ^ bits).bit_count(), pixels) for bits, pixels in miennes)[:25]
    return any(ecart <= PROCHE and ressemblance(profil[1], pixels) >= PAREILLE for ecart, pixels in proches)


def publique(adresse):
    """Une page trouvée sur internet ne doit pas pouvoir nous envoyer fouiller le réseau de la maison."""
    parties = urlsplit(adresse)
    if parties.scheme != "https" or not parties.hostname:
        return False
    try:
        return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in socket.getaddrinfo(parties.hostname, 443, type=socket.SOCK_STREAM))
    except (OSError, ValueError):
        return False


class Prudent(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, requete, fp, code, msg, entetes, adresse):
        return super().redirect_request(requete, fp, code, msg, entetes, adresse) if publique(adresse) else None


def telecharger(adresse):
    """(miniature JPEG, empreinte) d'une photo de profil, ou None."""
    try:
        if not publique(adresse):
            return None
        requete = urllib.request.Request(adresse, headers={"User-Agent": "Mozilla/5.0 (compatible; WhereMe)"})
        with urllib.request.build_opener(Prudent).open(requete, timeout=10) as reponse:
            octets = reponse.read(POIDS_MAX)
        image = ouvrir(octets)
        marque = empreinte(image) if lisible(image) else None
        sortie = io.BytesIO()
        ImageOps.fit(image, (112, 112)).save(sortie, "JPEG", quality=85)
        return sortie.getvalue(), marque
    except Exception:  # noqa: BLE001 - pas de photo, ce n'est pas grave
        return None


def nom_de(adresse):
    return hashlib.sha256(adresse.encode()).hexdigest()[:20]
