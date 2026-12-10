"""Aide extérieure pour lire les dessins (facultative, coupée par défaut).

L'analyse des dessins se fait dans le navigateur, sans rien envoyer. Deux aides peuvent s'y
ajouter, chacune à la demande de l'utilisateur dans l'aperçu :

- le moteur de l'installation, réglé par l'administrateur : de préférence un modèle de vision
  hébergé chez soi (Ollama, vLLM, LM Studio…), ou un service en ligne ;
- le service personnel de chaque utilisateur, avec son propre compte (OpenAI, Anthropic,
  Google Gemini, Mistral, OpenRouter), si l'administrateur l'autorise. Une adresse libre
  (Ollama ou serveur compatible OpenAI) n'est permise que si l'administrateur l'ouvre aussi :
  sinon un utilisateur pourrait faire appeler par le serveur une adresse du réseau interne.

Deux lectures : « text » (l'écriture, ligne par ligne) et « drawing » (tout le dessin, rendu
en éléments et liens au format JSON). Seule l'image des traits est envoyée, jamais le reste de
l'intervention. Les clés d'API sont chiffrées (secretbox) et ne sont jamais relues.
"""

import asyncio
import base64
import binascii
import json
import re
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from . import notify, secretbox
from .models import AppSetting

KEY = "ink_engine"
PURPOSE = "ink-engine"
PERSONAL_PURPOSE = "ink-engine-perso"
MAX_IMAGE = 3_000_000  # octets d'image PNG décodée

Kind = Literal["ollama", "openai", "anthropic", "gemini", "mistral", "openrouter"]
Mode = Literal["text", "drawing"]

# Adresse fixe des services en ligne : un utilisateur ne peut pas la changer.
FIXED_URL: dict[str, str] = {
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "mistral": "https://api.mistral.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
OPENAI_URL = "https://api.openai.com/v1"
# Formats compatibles OpenAI (même requête, autre adresse).
OPENAI_LIKE = {"openai", "mistral", "openrouter"}

PROMPT = (
    "Transcris exactement le texte écrit à la main sur cette image, ligne par ligne, "
    "dans la langue où il est écrit (français ou anglais le plus souvent). "
    "Garde la casse, les chiffres, les adresses IP et la ponctuation. "
    "N'ajoute ni commentaire, ni guillemets, ni mise en forme. "
    "Si tu ne lis pas de texte, ou si ce sont des dessins et non des lettres, réponds par une ligne vide."
)

DRAW_PROMPT = (
    "Cette image est un plan dessiné à main levée sur un outil de planification de projet "
    "informatique. Elle mesure {w} x {h} pixels. Décris ce qui est dessiné, sans rien inventer, "
    "et réponds uniquement par un objet JSON de cette forme :\n"
    '{{"elements": [{{"id": "e1", "type": "tache", "title": "", "checklist": [], "rows": [], '
    '"box": [x, y, largeur, hauteur]}}], "links": [{{"from": "e1", "to": "e2", "type": "dep"}}]}}\n'
    "Types d'élément : « phase » (élément principal d'où partent des branches), « tache » (cadre, "
    "étape), « jalon » (losange, point clé), « note » (bulle, idée, commentaire), « tableau » "
    "(vraie grille régulière de lignes et de colonnes ; rows = texte de chaque case, ligne par "
    "ligne, première ligne = en-têtes si c'en est), « dessin » (croquis, illustration, schéma "
    "libre, personnage, objet, pyramide… à garder tel quel). title = texte écrit dans "
    "l'élément (première ligne), checklist = lignes suivantes. Laisse title vide si rien n'est "
    "écrit : ne transforme jamais un dessin en lettres. box = rectangle de l'élément en pixels "
    "de l'image. Liens : « parent » pour un trait simple qui rattache une sous-tâche à son "
    "élément principal, « dep » pour une flèche (de « avant » vers « après »). Ne relie pas un "
    "dessin."
)


class EngineSettings(BaseModel):
    enabled: bool = False
    kind: Kind = "ollama"
    url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
    timeout: int = Field(default=30, ge=3, le=180)
    key_enc: str | None = None
    # Réglages de l'installation seulement.
    allow_personal: bool = True
    allow_personal_url: bool = False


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


def load_personal(raw: dict | None) -> EngineSettings:
    try:
        return EngineSettings.model_validate(raw or {})
    except ValidationError:
        return EngineSettings()


def base_url(s: EngineSettings) -> str:
    if s.kind in FIXED_URL:
        return FIXED_URL[s.kind]
    if s.kind == "openai":
        return s.url or OPENAI_URL
    return s.url


def needs_url(kind: str) -> bool:
    return kind == "ollama"


def ready(s: EngineSettings) -> bool:
    return s.enabled and bool(base_url(s)) and bool(s.model)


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
    base = base_url(s).rstrip("/")
    if s.kind in OPENAI_LIKE:
        return base + (path if base.endswith("/v1") else "/v1" + path)
    return base + path


def _key(s: EngineSettings, purpose: str) -> str | None:
    return secretbox.decrypt(s.key_enc, purpose) if s.key_enc else None


def _headers(s: EngineSettings, purpose: str) -> dict[str, str]:
    key = _key(s, purpose)
    if s.kind == "anthropic":
        h = {"anthropic-version": "2023-06-01"}
        return {**h, "x-api-key": key} if key else h
    if s.kind == "gemini":
        return {"x-goog-api-key": key} if key else {}
    return {"Authorization": f"Bearer {key}"} if key else {}


def clean(text: str) -> list[str]:
    """Réponse du modèle ramenée à des lignes de texte (sans guillemets ni balises)."""
    text = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text.strip()).strip()
    lines = [ln.strip().strip('"«»“”').strip() for ln in text.splitlines()]
    return [ln[:300] for ln in lines if ln][:60]


# --- Dessin complet ----------------------------------------------------------------------------


class DrawnElement(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    type: Literal["phase", "tache", "jalon", "note", "tableau", "dessin"]
    title: str = Field(default="", max_length=200)
    checklist: list[str] = Field(default_factory=list, max_length=60)
    rows: list[list[str]] = Field(default_factory=list, max_length=60)
    box: list[float] = Field(min_length=4, max_length=4)


class DrawnLink(BaseModel):
    from_: str = Field(alias="from", max_length=40)
    to: str = Field(max_length=40)
    type: Literal["parent", "dep"] = "dep"

    model_config = {"populate_by_name": True}


class Drawing(BaseModel):
    elements: list[DrawnElement] = Field(default_factory=list)
    links: list[DrawnLink] = Field(default_factory=list)


def parse_drawing(text: str, w: int, h: int) -> Drawing:
    """Réponse JSON du modèle, vérifiée élément par élément (les éléments mal formés sont écartés)."""
    t = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text.strip()).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise EngineError("Réponse du moteur illisible")
    try:
        data = json.loads(t[start : end + 1])
    except ValueError as e:
        raise EngineError("Réponse du moteur illisible") from e
    if not isinstance(data, dict):
        raise EngineError("Réponse du moteur illisible")
    elements: list[DrawnElement] = []
    for raw in (data.get("elements") or [])[:80]:
        try:
            el = DrawnElement.model_validate(raw)
        except ValidationError:
            continue
        x, y, bw, bh = el.box
        x, y = max(0.0, min(x, w)), max(0.0, min(y, h))
        el.box = [x, y, max(1.0, min(bw, w - x)), max(1.0, min(bh, h - y))]
        el.title = el.title.strip()[:200]
        el.checklist = [c.strip()[:300] for c in el.checklist if isinstance(c, str) and c.strip()][:60]
        el.rows = [[str(c)[:300] for c in r[:20]] for r in el.rows[:60]]
        elements.append(el)
    ids = {e.id for e in elements}
    links: list[DrawnLink] = []
    for raw in (data.get("links") or [])[:200]:
        try:
            ln = DrawnLink.model_validate(raw)
        except ValidationError:
            continue
        if ln.from_ in ids and ln.to in ids and ln.from_ != ln.to:
            links.append(ln)
    return Drawing(elements=elements, links=links)


def png_size(png: bytes) -> tuple[int, int]:
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


# --- Appels ------------------------------------------------------------------------------------


def _request(s: EngineSettings, prompt: str, b64: str, json_out: bool) -> tuple[str, dict]:
    if s.kind == "ollama":
        body: dict = {
            "model": s.model,
            "prompt": prompt,
            "images": [b64],
            "stream": False,
            "options": {"temperature": 0},
        }
        if json_out:
            body["format"] = "json"
        return _endpoint(s, "/api/generate"), body
    if s.kind == "anthropic":
        return _endpoint(s, "/v1/messages"), {
            "model": s.model,
            "max_tokens": 4096,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
    if s.kind == "gemini":
        cfg: dict = {"temperature": 0}
        if json_out:
            cfg["responseMimeType"] = "application/json"
        return _endpoint(s, f"/v1beta/models/{s.model}:generateContent"), {
            "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/png", "data": b64}}]}],
            "generationConfig": cfg,
        }
    body = {
        "model": s.model,
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ],
            }
        ],
    }
    if json_out:
        body["response_format"] = {"type": "json_object"}
    return _endpoint(s, "/chat/completions"), body


def _answer(s: EngineSettings, data: dict) -> str:
    if s.kind == "ollama":
        return str(data["response"])
    if s.kind == "anthropic":
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    if s.kind == "gemini":
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    return str(data["choices"][0]["message"]["content"])


async def _target(url: str, purpose: str, transport: httpx.AsyncBaseTransport | None) -> tuple[str, dict, dict]:
    """Service personnel d'un utilisateur : l'adresse est contrôlée comme un webhook (ni boucle
    locale, ni lien local, ni service de métadonnées ; le réseau privé reste permis pour un
    Ollama de l'entreprise) et la requête part vers l'adresse IP vérifiée, pas vers un nom qui
    pourrait changer de réponse entre-temps. Le moteur de l'installation, réglé par
    l'administrateur, n'est pas concerné (un Ollama sur le serveur même y est normal)."""
    if purpose != PERSONAL_PURPOSE or transport is not None:
        return url, {}, {}
    try:
        ip = await asyncio.to_thread(notify.check_url, url, allow_private=True, https_only=False)
    except notify.UnsafeTarget as e:
        raise EngineError(f"Adresse du service refusée : {e}") from e
    parts = urlsplit(url)
    host = f"[{ip}]" if ":" in ip else ip
    netloc = f"{host}:{parts.port}" if parts.port else host
    pinned = urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))
    headers = {"Host": parts.netloc}
    ext = {"sni_hostname": parts.hostname} if parts.scheme == "https" else {}
    return pinned, headers, ext


async def _ask(
    s: EngineSettings, png: bytes, prompt: str, json_out: bool, purpose: str, transport: httpx.AsyncBaseTransport | None
) -> str:
    if not ready(s):
        raise EngineError("Le moteur renforcé n'est pas activé")
    url, body = _request(s, prompt, base64.b64encode(png).decode(), json_out)
    url, extra, ext = await _target(url, purpose, transport)
    try:
        async with httpx.AsyncClient(timeout=s.timeout, transport=transport, follow_redirects=False) as client:
            r = await client.post(url, json=body, headers=_headers(s, purpose) | extra, extensions=ext)
    except httpx.HTTPError as e:
        raise EngineError("Moteur renforcé injoignable") from e
    if r.status_code in (401, 403):
        raise EngineError("Clé d'API refusée par le service")
    if r.status_code >= 400:
        raise EngineError(f"Le moteur renforcé a répondu {r.status_code}")
    try:
        return _answer(s, r.json())
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise EngineError("Réponse du moteur renforcé illisible") from e


async def read(
    s: EngineSettings, png: bytes, transport: httpx.AsyncBaseTransport | None = None, purpose: str = PURPOSE
) -> list[str]:
    return clean(await _ask(s, png, PROMPT, False, purpose, transport))


async def read_drawing(
    s: EngineSettings, png: bytes, transport: httpx.AsyncBaseTransport | None = None, purpose: str = PURPOSE
) -> Drawing:
    w, h = png_size(png)
    return parse_drawing(await _ask(s, png, DRAW_PROMPT.format(w=w, h=h), True, purpose, transport), w, h)


async def check(s: EngineSettings, transport: httpx.AsyncBaseTransport | None = None, purpose: str = PURPOSE) -> str:
    """Vérifie que le service répond, accepte la clé et connaît le modèle."""
    if not base_url(s) or not s.model:
        raise EngineError("Adresse et modèle sont obligatoires")
    path = {"ollama": "/api/tags", "anthropic": "/v1/models", "gemini": "/v1beta/models"}.get(s.kind, "/models")
    url, extra, ext = await _target(_endpoint(s, path), purpose, transport)
    try:
        async with httpx.AsyncClient(timeout=min(s.timeout, 15), transport=transport, follow_redirects=False) as client:
            r = await client.get(url, headers=_headers(s, purpose) | extra, extensions=ext)
    except httpx.HTTPError as e:
        raise EngineError("Moteur renforcé injoignable") from e
    if r.status_code in (401, 403):
        raise EngineError("Clé d'API refusée par le service")
    if r.status_code >= 400:
        raise EngineError(f"Le moteur renforcé a répondu {r.status_code}")
    try:
        data = r.json()
        if s.kind == "ollama":
            names = [m.get("name") or m.get("model") for m in data["models"]]
        elif s.kind == "gemini":
            names = [str(m["name"]).removeprefix("models/") for m in data["models"]]
        else:
            names = [m["id"] for m in data["data"]]
    except (ValueError, KeyError, TypeError) as e:
        raise EngineError("Réponse du moteur renforcé illisible") from e
    wanted = s.model.split(":")[0]
    if not any(n and (n == s.model or n.split(":")[0] == wanted) for n in names):
        # Certains services ne listent qu'une partie de leurs modèles : l'essai de lecture tranchera.
        if s.kind in ("anthropic", "openrouter", "gemini"):
            return "Service joignable, clé acceptée (modèle non listé : faites un essai de lecture)"
        raise EngineError("Modèle absent du serveur")
    return "Serveur joignable, modèle disponible"
