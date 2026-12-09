"""Protections appliquées à toutes les requêtes, avant même le routage.

- Taille des requêtes : au-delà de max_body_bytes, réponse 413 sans lire la suite. Les routes
  d'import de documents ont leur propre limite, plus large (20 Mo).
- Débit : fenêtre glissante par adresse IP, en mémoire. Chaque processus de l'API tient son
  propre compteur, la limite réelle est donc multipliée par le nombre de processus. C'est
  un garde-fou contre l'abus, la vraie défense de la connexion est dans bruteforce.py.
- Origine : une requête qui modifie des données et qui vient d'un autre site est refusée,
  en plus du jeton CSRF et du cookie SameSite=Strict.
"""

import json
import re
import time
from collections import deque
from urllib.parse import urlsplit

from .config import get_settings
from .transfer import MAX_BYTES as DOCUMENT_MAX

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# Routes qui reçoivent un fichier : leur limite est vérifiée par la route elle-même.
LARGE = re.compile(
    r"^/api/(projects/(analyse|import|[0-9a-f-]{36}/addressing/import|[0-9a-f-]{36}/portal/documents|[0-9a-f-]{36}/comments/[0-9a-f-]{36}/attachments)"
    r"|admin/export-templates(/[0-9a-f-]{36}/file)?)$"
)


# Retour SAML : le fournisseur d'identité fait poster la réponse par le navigateur, depuis son
# propre site. L'origine y est donc toujours étrangère ; la route vérifie elle-même la réponse
# signée et le flux en cours de ce navigateur.
CROSS_SITE_POST = re.compile(r"^/api/auth/sso/[a-z0-9][a-z0-9-]{1,39}/acs$")


async def _send_json(send, status: int, detail: str, headers: list[tuple[bytes, bytes]] | None = None) -> None:
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
                *(headers or []),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class TooLarge(Exception):
    pass


class RateLimiter:
    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = {}
        self.last_sweep = time.monotonic()

    def reset(self) -> None:
        self.hits.clear()

    def allow(self, key: str, limit: int, window: float = 60.0) -> float:
        """0 si la requête passe, sinon le nombre de secondes à attendre."""
        now = time.monotonic()
        if now - self.last_sweep > window:
            for k in [k for k, q in self.hits.items() if not q or now - q[-1] > window]:
                del self.hits[k]
            self.last_sweep = now
        q = self.hits.setdefault(key, deque())
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return window - (now - q[0])
        q.append(now)
        return 0.0


limiter = RateLimiter()


def _same_origin(origin: str, host: str, allowed: list[str]) -> bool:
    if origin in allowed:
        return True
    parts = urlsplit(origin)
    return bool(parts.netloc) and parts.netloc.lower() == host.lower()


class Protections:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or scope["path"] == "/api/health":
            return await self.app(scope, receive, send)
        cfg = get_settings()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        method = scope["method"]

        ip = (scope.get("client") or ("?",))[0]
        wait = limiter.allow(ip, cfg.api_rate_per_minute)
        if wait:
            secs = str(int(wait) + 1).encode()
            return await _send_json(send, 429, "Trop de requêtes, ralentissez.", [(b"retry-after", secs)])

        if method in UNSAFE:
            origin = headers.get("origin")
            if (
                origin
                and not CROSS_SITE_POST.match(scope["path"])
                and not _same_origin(origin, headers.get("host", ""), cfg.allowed_origins)
            ):
                return await _send_json(send, 403, "Origine refusée")

        limit = DOCUMENT_MAX + 64 * 1024 if LARGE.match(scope["path"]) else cfg.max_body_bytes
        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > limit):
            return await _send_json(send, 413, "Requête trop volumineuse")

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise TooLarge
            return message

        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except TooLarge:
            if not started:
                await _send_json(send, 413, "Requête trop volumineuse")
