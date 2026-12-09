"""Mots de passe connus des attaquants : contrôle hors ligne, et en option auprès de Have I Been Pwned.

Le contrôle hors ligne s'appuie sur data/mots-de-passe-courants.gz, fabriqué par
scripts/liste_mots_de_passe.py à partir des listes publiques de SecLists (licence MIT) :

- « exact » : mots de passe de 12 caractères et plus vus dans les grandes fuites ;
- « base » : mots et prénoms qui servent de point de départ aux mots de passe les plus courants.
  « Soleil2025! », « P@ssw0rd-123 » ou « Marseille13!! » sont refusés parce qu'une fois les
  chiffres et symboles du début et de la fin retirés, et les substitutions habituelles
  (0 pour o, @ pour a, 3 pour e…) défaites, il reste un mot que les outils de cassage essaient
  en premier. Une vraie phrase de passe, elle, ne se réduit pas à un seul mot de la liste.

La liste est chargée une fois, à la première vérification (environ 190 000 entrées).

Le contrôle en ligne, désactivé par défaut, utilise l'API « range » de Have I Been Pwned :
seuls les 5 premiers caractères de l'empreinte SHA-1 du mot de passe partent sur le réseau
(k-anonymat), jamais le mot de passe ni son empreinte complète. Si le service ne répond pas,
le changement de mot de passe n'est pas bloqué : le contrôle hors ligne a déjà eu lieu.
"""

import gzip
import hashlib
import logging
import re
import ssl
from functools import lru_cache
from http.client import HTTPSConnection
from pathlib import Path

log = logging.getLogger(__name__)

DATA = Path(__file__).parent / "data" / "mots-de-passe-courants.gz"
LEET = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b"}
    | {"@": "a", "$": "s", "!": "i", "|": "l", "+": "t"}
)
_EDGES = re.compile(r"^[^a-z]+|[^a-z]+$")
# Mots propres à l'application : tout le monde les essaierait sur une installation de Mind Mapper.
CONTEXT = {"mindmapper", "mind-mapper", "mindmap", "intervention", "interventions", "administrateur", "admin"}

HIBP_HOST = "api.pwnedpasswords.com"
HIBP_TIMEOUT = 4


_TRAIL = re.compile(r"[^a-z]+$")
_LEAD = re.compile(r"^[^a-z]+")


def base(password: str) -> str:
    """Le mot qui reste quand on retire chiffres et symboles autour et qu'on défait le « leet »."""
    low = password.lower()
    return _EDGES.sub("", _EDGES.sub("", low).translate(LEET))


def candidates(password: str) -> set[str]:
    """Mots de base possibles : « 4dmin2024 » donne « admin », « P@ssw0rd-1234 » donne « password »."""
    low = password.lower()
    out = {base(password)}
    for cut in (_TRAIL.sub("", low), _LEAD.sub("", low), low):
        out.add(_EDGES.sub("", cut.translate(LEET)))
    return {c for c in out if c}


@lru_cache(maxsize=1)
def _lists() -> tuple[frozenset[str], frozenset[str]]:
    exact: set[str] = set()
    bases: set[str] = set()
    try:
        text = gzip.decompress(DATA.read_bytes()).decode("utf-8")
    except OSError:
        log.error("liste des mots de passe courants introuvable (%s) : contrôle hors ligne réduit", DATA)
        return frozenset(), frozenset(CONTEXT)
    target = exact
    for line in text.splitlines():
        if line == "#exact":
            target = exact
        elif line == "#base":
            target = bases
        elif line:
            target.add(line)
    return frozenset(exact), frozenset(bases | CONTEXT)


def common_problem(password: str, *, extra_words: tuple[str, ...] = ()) -> str | None:
    """Raison du refus si le mot de passe est connu ou bâti sur un mot très courant, sinon None."""
    exact, bases = _lists()
    low = password.lower()
    if low in exact:
        return "figure dans les listes de mots de passe divulgués"
    words = {w.lower() for w in extra_words if len(w) >= 4}
    if any(c in bases or c in words for c in candidates(password)):
        return "construit sur un mot trop courant (les chiffres et symboles autour ne suffisent pas)"
    if any(w in low for w in words):
        return "contient le nom de l'application ou de l'organisation"
    return None


def _hibp_suffixes(prefix: str) -> str:
    context = ssl.create_default_context()  # certificat et nom vérifiés
    # nosemgrep: python.lang.security.audit.httpsconnection-detected.httpsconnection-detected
    conn = HTTPSConnection(HIBP_HOST, timeout=HIBP_TIMEOUT, context=context)
    try:
        # Add-Padding : la réponse a toujours une taille voisine, quel que soit le préfixe demandé.
        conn.request("GET", f"/range/{prefix}", headers={"User-Agent": "mind-mapper", "Add-Padding": "true"})
        res = conn.getresponse()
        if res.status != 200:
            raise OSError(f"HTTP {res.status}")
        return res.read(2_000_000).decode("ascii", errors="replace")
    finally:
        conn.close()


def pwned_count(password: str) -> int | None:
    """Nombre d'apparitions dans les fuites connues de HIBP, ou None si le service n'a pas répondu.

    Appel bloquant : à lancer hors de la boucle asyncio (asyncio.to_thread)."""
    # SHA-1 imposé par l'API de HIBP : il sert d'index de recherche, pas à protéger quoi que ce soit.
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()  # noqa: S324
    prefix, suffix = digest[:5], digest[5:]
    try:
        body = _hibp_suffixes(prefix)
    except (OSError, ssl.SSLError) as e:
        log.warning("Have I Been Pwned injoignable : %s", e)
        return None
    for line in body.splitlines():
        found, _, count = line.strip().partition(":")
        if found == suffix:
            try:
                return int(count)
            except ValueError:
                return 1
    return 0
