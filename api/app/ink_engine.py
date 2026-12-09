"""Moteur renforcé de lecture de l'écriture manuscrite (facultatif, désactivé par défaut).

L'analyse des dessins se fait dans le navigateur, sans rien envoyer. Pour une écriture difficile
(cursive liée, mots rares), l'administrateur peut brancher un modèle de vision qu'il héberge
lui-même : Ollama (llama3.2-vision, qwen2.5vl, minicpm-v…) ou tout serveur au format
OpenAI (vLLM, LocalAI, LM Studio). Seule l'image des traits d'écriture est envoyée, jamais
le reste de la carte. Un service externe peut aussi être indiqué ; l'onglet le signale
clairement, c'est le choix de l'administrateur.

Réglages dans app_setting, rubrique « ink_engine » ; la clé d'API est chiffrée (secretbox).
"""

import base64
import binascii
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from . import secretbox
from .models import AppSetting

KEY = "ink_engine"
PURPOSE = "ink-engine"
MAX_IMAGE = 3_000_000  # octets d'image PNG décodée

PROMPT = (
    "Transcris exactement le texte écrit à la main sur cette image, ligne par ligne, "
    "dans la langue où il est écrit (français ou anglais le plus souvent). "
    "Garde la casse, les chiffres, les adresses IP et la ponctuation. "
    "N'ajoute ni commentaire, ni guillemets, ni mise en forme. "
    "S'il n'y a pas de texte, réponds par une ligne vide."
)


class EngineSettings(BaseModel):
    enabled: bool = False
    kind: Literal["ollama", "openai"] = "ollama"
    url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
    timeout: int = Field(default=30, ge=3, le=180)
    key_enc: str | None = None


async def load(db: AsyncSession) -> EngineSettings:
    row = await db.get(AppSetting, KEY)
    return EngineSettings.model_validate(row.value) if row else EngineSettings()


async def save(db: AsyncSession, value: EngineSettings) -> None:
    from datetime import UTC, datetime

    row = await db.get(AppSetting, KEY)
    data = value.model_dump(mode="json")
    if row is None:
        db.add(AppSetting(key=KEY, value=data, updated_at=datetime.now(UTC)))
    else:
        row.value, row.updated_at = data, datetime.now(UTC)


def ready(s: EngineSettings) -> bool:
    return s.enabled and bool(s.url) and bool(s.model)


class EngineError(Exception):
    """Message lisible, en français (traduit par le middleware)."""


PNG = re.compile(r"^data:image/png;base64,([A-Za-z0-9+/=]+)$")


def decode_png(data_url: str) -> bytes:
    m = PNG.match(data_url)
    if not m:
        raise EngineError("Image attendue au format PNG")
    try:
        raw = base64.b64decode(m.group(1), validate=True)
    except binascii.Error as e:
        raise EngineError("Image illisible") from e
    if len(raw) > MAX_IMAGE or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise EngineError("Image illisible")
    return raw


def _endpoint(s: EngineSettings, path: str) -> str:
    base = s.url.rstrip("/")
    if s.kind == "openai":
        return base + (path if base.endswith("/v1") else "/v1" + path)
    return base + path


def _headers(s: EngineSettings) -> dict[str, str]:
    key = secretbox.decrypt(s.key_enc, PURPOSE) if s.key_enc else None
    return {"Authorization": f"Bearer {key}"} if key else {}


def clean(text: str) -> list[str]:
    """Réponse du modèle ramenée à des lignes de texte (sans guillemets ni balises)."""
    text = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text.strip()).strip()
    lines = [ln.strip().strip('"«»“”').strip() for ln in text.splitlines()]
    return [ln[:300] for ln in lines if ln][:60]


async def read(s: EngineSettings, png: bytes, transport: httpx.AsyncBaseTransport | None = None) -> list[str]:
    if not ready(s):
        raise EngineError("Le moteur renforcé n'est pas activé")
    b64 = base64.b64encode(png).decode()
    if s.kind == "ollama":
        url = _endpoint(s, "/api/generate")
        body: dict = {
            "model": s.model,
            "prompt": PROMPT,
            "images": [b64],
            "stream": False,
            "options": {"temperature": 0},
        }
    else:
        url = _endpoint(s, "/chat/completions")
        body = {
            "model": s.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
        }
    try:
        async with httpx.AsyncClient(timeout=s.timeout, transport=transport, follow_redirects=False) as client:
            r = await client.post(url, json=body, headers=_headers(s))
    except httpx.HTTPError as e:
        raise EngineError("Moteur renforcé injoignable") from e
    if r.status_code >= 400:
        raise EngineError(f"Le moteur renforcé a répondu {r.status_code}")
    try:
        data = r.json()
        text = data["response"] if s.kind == "ollama" else data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise EngineError("Réponse du moteur renforcé illisible") from e
    return clean(str(text))


async def check(s: EngineSettings, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Vérifie que le serveur répond et connaît le modèle. Renvoie un message de réussite."""
    if not s.url or not s.model:
        raise EngineError("Adresse et modèle sont obligatoires")
    url = _endpoint(s, "/api/tags" if s.kind == "ollama" else "/models")
    try:
        async with httpx.AsyncClient(timeout=min(s.timeout, 15), transport=transport, follow_redirects=False) as client:
            r = await client.get(url, headers=_headers(s))
    except httpx.HTTPError as e:
        raise EngineError("Moteur renforcé injoignable") from e
    if r.status_code >= 400:
        raise EngineError(f"Le moteur renforcé a répondu {r.status_code}")
    try:
        data = r.json()
        names = (
            [m.get("name") or m.get("model") for m in data["models"]]
            if s.kind == "ollama"
            else [m["id"] for m in data["data"]]
        )
    except (ValueError, KeyError, TypeError) as e:
        raise EngineError("Réponse du moteur renforcé illisible") from e
    wanted = s.model.split(":")[0]
    if not any(n and (n == s.model or n.split(":")[0] == wanted) for n in names):
        raise EngineError("Modèle absent du serveur")
    return "Serveur joignable, modèle disponible"
