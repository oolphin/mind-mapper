"""OpenID Connect : flux « authorization code » avec PKCE, jeton d'identité vérifié.

Ce qui est vérifié sur le jeton d'identité (id_token) :

- signature, avec une clé publiée par le fournisseur (jwks_uri) et un algorithme asymétrique
  (RS*, PS*, ES*, EdDSA) : « none » et les algorithmes à secret partagé sont refusés ;
- émetteur (iss) égal à celui configuré, audience (aud) contenant le client_id, et azp quand
  plusieurs audiences sont présentes ;
- dates exp, iat (et nbf), avec deux minutes de tolérance d'horloge ;
- nonce égal à celui envoyé au départ de cette connexion.

PKCE (S256) est toujours utilisé, même avec un secret client.
"""

import base64
import hashlib
import secrets
import time
from urllib.parse import quote, urlencode

import jwt

from . import http
from .settings import Identity, Provider, as_list, claim, client_secret, normalize_groups, secure_url

ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
LEEWAY = 120
DISCOVERY_TTL = 3600
JWKS_TTL = 600

_discovery: dict[str, tuple[float, dict]] = {}
_jwks: dict[str, tuple[float, list[dict]]] = {}


class OidcError(Exception):
    """Refus expliqué (affiché à l'administrateur pendant un essai, journalisé sinon)."""


def clear_cache() -> None:
    _discovery.clear()
    _jwks.clear()


def _issuer(p: Provider) -> str:
    return p.issuer.strip().rstrip("/")


async def discover(p: Provider, *, fresh: bool = False) -> dict:
    issuer = _issuer(p)
    if not issuer or not secure_url(issuer):
        raise OidcError("Émetteur (issuer) absent ou non HTTPS")
    cached = _discovery.get(issuer)
    if cached and not fresh and time.monotonic() - cached[0] < DISCOVERY_TTL:
        return cached[1]
    try:
        status, meta = await http.get_json(f"{issuer}/.well-known/openid-configuration", p.ca_pem)
    except http.FetchError as exc:
        raise OidcError(str(exc)) from exc
    if status != 200:
        raise OidcError(f"Découverte refusée par le fournisseur (HTTP {status})")
    if str(meta.get("issuer", "")).rstrip("/") != issuer:
        raise OidcError(f"Le fournisseur se présente comme « {meta.get('issuer')} », pas comme l'émetteur configuré")
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not isinstance(meta.get(key), str) or not secure_url(meta[key]):
            raise OidcError(f"Adresse {key} absente ou non HTTPS dans la découverte")
    _discovery[issuer] = (time.monotonic(), meta)
    return meta


async def keys(p: Provider, meta: dict, *, fresh: bool = False) -> list[dict]:
    uri = meta["jwks_uri"]
    cached = _jwks.get(uri)
    if cached and not fresh and time.monotonic() - cached[0] < JWKS_TTL:
        return cached[1]
    try:
        status, data = await http.get_json(uri, p.ca_pem)
    except http.FetchError as exc:
        raise OidcError(str(exc)) from exc
    found = data.get("keys") if status == 200 else None
    if not isinstance(found, list) or not found:
        raise OidcError("Aucune clé publique publiée par le fournisseur (jwks_uri)")
    usable = [k for k in found if isinstance(k, dict) and k.get("use", "sig") == "sig" and k.get("kty") != "oct"]
    _jwks[uri] = (time.monotonic(), usable)
    return usable


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(p: Provider, meta: dict, redirect: str, state: str, nonce: str, challenge: str) -> str:
    scopes = p.scopes.split() or ["openid"]
    if "openid" not in scopes:
        scopes.insert(0, "openid")
    query = {
        "response_type": "code",
        "client_id": p.client_id,
        "redirect_uri": redirect,
        "scope": " ".join(scopes),
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    return f"{meta['authorization_endpoint']}{sep}{urlencode(query)}"


async def exchange(p: Provider, meta: dict, code: str, redirect: str, verifier: str) -> dict:
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect, "code_verifier": verifier}
    headers: dict[str, str] = {}
    secret = client_secret(p) or ""
    if p.client_auth == "basic" and secret:
        raw = f"{quote(p.client_id, safe='')}:{quote(secret, safe='')}".encode()
        headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
    else:
        form["client_id"] = p.client_id
        if p.client_auth == "post" and secret:
            form["client_secret"] = secret
    try:
        status, data = await http.post_form(meta["token_endpoint"], form, p.ca_pem, headers)
    except http.FetchError as exc:
        raise OidcError(str(exc)) from exc
    if status != 200 or not isinstance(data.get("id_token"), str):
        reason = data.get("error_description") or data.get("error") or f"HTTP {status}"
        raise OidcError(f"Échange du code refusé par le fournisseur : {str(reason)[:200]}")
    return data


async def verify_id_token(p: Provider, meta: dict, token: str, nonce: str) -> dict:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise OidcError("Jeton d'identité illisible") from exc
    alg = header.get("alg")
    if alg not in ALGORITHMS:
        raise OidcError(f"Algorithme de signature refusé : {alg}")
    kid = header.get("kid")

    def pick(found: list[dict]) -> dict | None:
        if kid:
            match = [k for k in found if k.get("kid") == kid]
            return match[0] if match else None
        # Sans kid, on n'accepte qu'une clé unique : pas d'essai de toutes les clés.
        return found[0] if len(found) == 1 else None

    jwk = pick(await keys(p, meta))
    if jwk is None:
        # Rotation de clés chez le fournisseur : on relit la liste une fois
        jwk = pick(await keys(p, meta, fresh=True))
    if jwk is None:
        raise OidcError("Clé de signature inconnue (kid) : le fournisseur a peut-être changé de clé")
    try:
        key = jwt.PyJWK(jwk, algorithm=alg)
        claims = jwt.decode(
            token,
            key=key,
            algorithms=[alg],
            audience=p.client_id,
            issuer=meta["issuer"],
            leeway=LEEWAY,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise OidcError("Jeton d'identité expiré (vérifiez l'heure du serveur)") from exc
    except jwt.InvalidAudienceError as exc:
        raise OidcError("Jeton d'identité destiné à une autre application (aud)") from exc
    except jwt.InvalidIssuerError as exc:
        raise OidcError("Jeton d'identité d'un autre émetteur (iss)") from exc
    except jwt.PyJWTError as exc:
        raise OidcError(f"Jeton d'identité refusé : {exc}") from exc
    aud = claims.get("aud")
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != p.client_id:
        raise OidcError("Jeton d'identité à plusieurs audiences sans azp correspondant")
    if not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OidcError("Nonce différent : réponse rejouée ou d'une autre connexion")
    return claims


async def userinfo(p: Provider, meta: dict, access_token: str) -> dict:
    url = meta.get("userinfo_endpoint")
    if not url or not access_token:
        return {}
    try:
        status, data = await http.get_json(url, p.ca_pem, {"Authorization": f"Bearer {access_token}"})
    except http.FetchError as exc:
        raise OidcError(str(exc)) from exc
    return data if status == 200 else {}


def identity(p: Provider, claims: dict, extra: dict | None = None) -> Identity:
    data = dict(claims)
    if extra:
        # userinfo complète le jeton, mais son sub doit être le même (OIDC Core 5.3.2)
        if extra.get("sub") and extra.get("sub") != claims.get("sub"):
            raise OidcError("userinfo renvoie une autre personne que le jeton d'identité")
        for k, v in extra.items():
            data.setdefault(k, v)
    subject = claim(data, p.subject_claim or "sub")
    if not subject:
        raise OidcError(f"Revendication « {p.subject_claim} » absente : impossible de reconnaître la personne")
    email = claim(data, p.email_claim) if p.email_claim else None
    verified = data.get("email_verified")
    name = claim(data, p.name_claim) if p.name_claim else None
    return Identity(
        subject=str(subject)[:255],
        email=str(email).strip().lower()[:254] if isinstance(email, str) and "@" in email else None,
        email_verified=verified is True or str(verified).lower() == "true",
        name=str(name)[:120] if name else None,
        groups=normalize_groups(as_list(claim(data, p.groups_claim))),
        claims={k: v for k, v in data.items() if k not in ("nonce", "at_hash", "c_hash")},
    )
