"""Appels HTTPS vers le fournisseur d'identité (découverte OIDC, clés, jeton, userinfo).

urllib de la bibliothèque standard, lancé dans un thread : pas de dépendance de plus. Le
certificat du fournisseur est toujours vérifié ; une autorité interne (PEM) peut s'ajouter
aux autorités du système. Les réponses sont limitées en taille et en temps.
"""

import asyncio
import json
import ssl
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

from .settings import secure_url

MAX_BYTES = 1024 * 1024
TIMEOUT = 8.0


class FetchError(Exception):
    pass


def _context(ca_pem: str) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if ca_pem.strip():
        try:
            ctx.load_verify_locations(cadata=ca_pem)
        except (ssl.SSLError, ValueError) as exc:
            raise FetchError("Autorité de certification illisible (PEM attendu)") from exc
    return ctx


class _NoRedirect(urlrequest.HTTPRedirectHandler):
    """Pas de redirection suivie : une redirection vers http:// ou un hôte interne n'aboutit pas."""

    def redirect_request(self, *args, **kwargs):
        return None


def _call(url: str, ca_pem: str, data: bytes | None, headers: dict[str, str]) -> tuple[int, dict]:
    if not secure_url(url):
        raise FetchError("Adresse refusée : HTTPS obligatoire")
    req = urlrequest.Request(url, data=data, headers={"Accept": "application/json", **headers})  # noqa: S310
    opener = urlrequest.build_opener(urlrequest.HTTPSHandler(context=_context(ca_pem)), _NoRedirect)
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:  # nosec B310
            status, body = resp.status, resp.read(MAX_BYTES + 1)
    except HTTPError as exc:
        status, body = exc.code, exc.read(MAX_BYTES + 1)
    except (URLError, TimeoutError, OSError) as exc:
        raise FetchError(f"Fournisseur injoignable : {getattr(exc, 'reason', exc)}") from exc
    if len(body) > MAX_BYTES:
        raise FetchError("Réponse du fournisseur trop volumineuse")
    try:
        parsed = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FetchError(f"Réponse illisible du fournisseur (HTTP {status})") from exc
    if not isinstance(parsed, dict):
        raise FetchError("Réponse inattendue du fournisseur")
    return status, parsed


async def get_json(url: str, ca_pem: str = "", headers: dict[str, str] | None = None) -> tuple[int, dict]:
    return await asyncio.to_thread(_call, url, ca_pem, None, headers or {})


async def post_form(
    url: str, form: dict[str, str], ca_pem: str = "", headers: dict[str, str] | None = None
) -> tuple[int, dict]:
    data = urlencode(form).encode()
    h = {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}
    return await asyncio.to_thread(_call, url, ca_pem, data, h)
