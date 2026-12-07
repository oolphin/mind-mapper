"""Client RADIUS : envoi d'une demande d'accès, avec bascule vers le serveur de secours.

Méthodes prises en charge :

- PAP : mot de passe masqué avec le secret partagé (RFC 2865) ;
- CHAP : défi MD5 (RFC 1994), le serveur doit connaître le mot de passe en clair ;
- MS-CHAP v1 et v2 (RFC 2433, 2759, 2548) : ce que parle Windows NPS avec un annuaire AD ;
  en v2 la réponse du serveur est vérifiée, ce qui prouve qu'il connaît bien le mot de passe ;
- EAP-MD5 et EAP-MSCHAPv2 (RFC 3579, 3748) : l'échange EAP se fait en plusieurs aller-retour
  Access-Challenge, entièrement géré ici.

Un Access-Challenge qui n'est pas un échange EAP est un second facteur demandé par le serveur
(code SMS, jeton OTP, notification à valider…). Il est renvoyé à l'appelant avec son message
et l'attribut State ; la réponse de l'utilisateur part ensuite en PAP avec ce State.

Non pris en charge : PEAP et EAP-TTLS (ils demandent un tunnel TLS dans EAP, prévu pour le
802.1X des postes et du wifi, pas pour une application web), EAP-TLS (certificat client).
"""

import asyncio
import contextlib
import hashlib
import os
import secrets
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Literal

from . import crypto
from . import packet as P

Method = Literal["pap", "chap", "mschap", "mschapv2", "eap-md5", "eap-mschapv2"]
METHODS: tuple[str, ...] = ("pap", "chap", "mschap", "mschapv2", "eap-md5", "eap-mschapv2")
Outcome = Literal["accept", "reject", "challenge", "timeout", "error"]

EAP_REQUEST, EAP_RESPONSE, EAP_SUCCESS, EAP_FAILURE = 1, 2, 3, 4
EAP_IDENTITY, EAP_NAK, EAP_MD5, EAP_MSCHAPV2 = 1, 3, 4, 26
MAX_EAP_ROUNDS = 8


@dataclass
class Server:
    host: str
    port: int
    secret: bytes
    label: str = ""


@dataclass
class Options:
    timeout: float = 3.0
    retries: int = 1
    nas_identifier: str = "mind-mapper"
    nas_ip: str = ""
    require_message_authenticator: bool = True
    calling_station: str = ""


@dataclass
class Result:
    outcome: Outcome
    server: str = ""
    message: str = ""
    reply_messages: list[str] = field(default_factory=list)
    attributes: list[tuple[str, str]] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    filter_ids: list[str] = field(default_factory=list)
    state: bytes = b""
    server_index: int = 0
    message_authenticator: str = "absent"
    server_proof: bool | None = None
    elapsed_ms: int = 0
    tried: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.outcome == "accept"


class _Proto(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.queue: asyncio.Queue[bytes] = asyncio.Queue()

    def datagram_received(self, data, addr) -> None:
        self.queue.put_nowait(data)

    def error_received(self, exc) -> None:  # ICMP port injoignable, par exemple
        self.queue.put_nowait(b"")


async def _exchange(server: Server, opts: Options, attrs: list[tuple[int, bytes]]) -> tuple[P.Packet, str] | str:
    """Un aller-retour avec un serveur. Renvoie (réponse, état du Message-Authenticator) ou un
    texte d'erreur : « timeout », « injoignable », « réponse non authentifiée »…"""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(server.host, server.port, type=socket.SOCK_DGRAM)
    except OSError:
        return "nom introuvable"
    family, _, _, _, addr = infos[0]
    transport, proto = await loop.create_datagram_endpoint(_Proto, remote_addr=addr, family=family)
    try:
        ident = secrets.randbelow(256)
        auth = os.urandom(16)
        final = []
        for t, v in attrs:
            if t == P.USER_PASSWORD:
                v = crypto.pap_hide(v, server.secret, auth)
            final.append((t, v))
        raw = P.encode(P.Packet(P.ACCESS_REQUEST, ident, auth, final), server.secret)
        last_error = "timeout"
        for _ in range(opts.retries + 1):
            transport.sendto(raw)
            deadline = loop.time() + opts.timeout
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                try:
                    data = await asyncio.wait_for(proto.queue.get(), remaining)
                except TimeoutError:
                    break
                if not data:
                    last_error = "injoignable"
                    continue
                try:
                    resp = P.decode(data)
                except P.PacketError:
                    continue
                if resp.ident != ident:
                    continue
                auth_ok, ma = P.check_response(data, auth, server.secret)
                if not auth_ok or ma == "invalid":
                    # Mauvais secret partagé, ou paquet falsifié : on l'ignore comme le ferait un NAS.
                    last_error = "réponse non authentifiée (secret partagé incorrect ?)"
                    continue
                if ma == "absent" and opts.require_message_authenticator:
                    last_error = "réponse sans Message-Authenticator"
                    continue
                return resp, ma
        return last_error
    finally:
        transport.close()


def _base_attrs(user: str, opts: Options) -> list[tuple[int, bytes]]:
    attrs = [(P.USER_NAME, user.encode()[:253])]
    attrs.append((P.NAS_IDENTIFIER, (opts.nas_identifier or "mind-mapper").encode()[:253]))
    if opts.nas_ip:
        with contextlib.suppress(OSError):
            attrs.append((P.NAS_IP_ADDRESS, socket.inet_aton(opts.nas_ip)))
    attrs.append((P.SERVICE_TYPE, struct.pack("!I", 1)))  # Login-User
    attrs.append((P.NAS_PORT_TYPE, struct.pack("!I", 5)))  # Virtual
    if opts.calling_station:
        attrs.append((P.CALLING_STATION_ID, opts.calling_station.encode()[:253]))
    return attrs


def _eap_attrs(msg: bytes) -> list[tuple[int, bytes]]:
    return [(P.EAP_MESSAGE, msg[i : i + 253]) for i in range(0, len(msg), 253)] or [(P.EAP_MESSAGE, b"")]


def _eap(code: int, ident: int, typ: int | None = None, data: bytes = b"") -> bytes:
    body = (bytes([typ]) if typ is not None else b"") + data
    return struct.pack("!BBH", code, ident, 4 + len(body)) + body


class _Flow:
    """État d'une authentification, d'un serveur à l'autre."""

    def __init__(self, method: str, user: str, password: str) -> None:
        self.method, self.user, self.password = method, user, password
        self.expected_proof: str | None = None
        self.proof: bool | None = None

    def first(self) -> list[tuple[int, bytes]]:
        pw = self.password.encode()
        m = self.method
        if m == "pap":
            return [(P.USER_PASSWORD, pw)]
        if m == "chap":
            ident, challenge = secrets.randbelow(256), os.urandom(16)
            return [
                (P.CHAP_PASSWORD, bytes([ident]) + crypto.chap_response(ident, pw, challenge)),
                (P.CHAP_CHALLENGE, challenge),
            ]
        if m == "mschap":
            challenge = os.urandom(8)
            nt = crypto.challenge_response(challenge, crypto.nt_password_hash(self.password))
            return [
                P.vsa(P.MICROSOFT, P.MS_CHAP_CHALLENGE, challenge),
                P.vsa(P.MICROSOFT, P.MS_CHAP_RESPONSE, bytes([secrets.randbelow(256), 1]) + b"\x00" * 24 + nt),
            ]
        if m == "mschapv2":
            auth_challenge, peer = os.urandom(16), os.urandom(16)
            nt = crypto.mschapv2_nt_response(auth_challenge, peer, self.user, self.password)
            self.expected_proof = crypto.mschapv2_authenticator_response(
                self.password, nt, peer, auth_challenge, self.user
            )
            return [
                P.vsa(P.MICROSOFT, P.MS_CHAP_CHALLENGE, auth_challenge),
                P.vsa(P.MICROSOFT, P.MS_CHAP2_RESPONSE, bytes([secrets.randbelow(256), 0]) + peer + b"\x00" * 8 + nt),
            ]
        # EAP : on commence par l'identité
        return _eap_attrs(_eap(EAP_RESPONSE, 0, EAP_IDENTITY, self.user.encode()))

    def accept(self, resp: P.Packet) -> None:
        if self.method == "mschapv2" and self.expected_proof:
            success = resp.vsa(P.MICROSOFT, P.MS_CHAP2_SUCCESS)
            self.proof = bool(success) and crypto.mschapv2_check_success(self.expected_proof, success[1:])

    def eap_next(self, req: bytes) -> bytes | None:
        """Réponse à une requête EAP du serveur, ou None si on ne sait pas y répondre."""
        if len(req) < 4 or req[0] != EAP_REQUEST:
            return None
        ident = req[1]
        typ = req[4] if len(req) > 4 else None
        data = req[5:]
        wanted = EAP_MD5 if self.method == "eap-md5" else EAP_MSCHAPV2
        if typ == EAP_IDENTITY:
            return _eap(EAP_RESPONSE, ident, EAP_IDENTITY, self.user.encode())
        if typ != wanted:
            # Le serveur propose autre chose (PEAP, TTLS…) : on demande la méthode choisie.
            return _eap(EAP_RESPONSE, ident, EAP_NAK, bytes([wanted]))
        if typ == EAP_MD5:
            size = data[0] if data else 0
            challenge = data[1 : 1 + size]
            # CHAP et EAP-MD5 imposent MD5 (RFC 1994, 3748) : rien n'est stocké
            # nosemgrep: python.lang.security.audit.md5-used-as-password.md5-used-as-password
            digest = hashlib.md5(bytes([ident]) + self.password.encode() + challenge, usedforsecurity=False).digest()
            return _eap(EAP_RESPONSE, ident, EAP_MD5, bytes([16]) + digest)
        # EAP-MSCHAPv2 (draft-kamath-pppext-eap-mschapv2)
        opcode = data[0] if data else 0
        if opcode == 1 and len(data) >= 21:  # Challenge
            ms_id = data[1]
            auth_challenge = data[5:21]
            peer = os.urandom(16)
            nt = crypto.mschapv2_nt_response(auth_challenge, peer, self.user, self.password)
            self.expected_proof = crypto.mschapv2_authenticator_response(
                self.password, nt, peer, auth_challenge, self.user
            )
            value = peer + b"\x00" * 8 + nt + b"\x00"
            name = self.user.encode()
            body = bytes([2, ms_id]) + struct.pack("!H", 4 + 1 + len(value) + len(name)) + bytes([49]) + value + name
            return _eap(EAP_RESPONSE, ident, EAP_MSCHAPV2, body)
        if opcode == 3:  # Success : on vérifie la preuve du serveur avant de confirmer
            self.proof = bool(self.expected_proof) and crypto.mschapv2_check_success(
                self.expected_proof or "", data[4:]
            )
            if not self.proof:
                return None
            return _eap(EAP_RESPONSE, ident, EAP_MSCHAPV2, bytes([3]))
        if opcode == 4:  # Failure
            return _eap(EAP_RESPONSE, ident, EAP_MSCHAPV2, bytes([4]))
        return None


def _result(resp: P.Packet, server: Server, idx: int, ma: str, started: float, tried: list[str]) -> Result:
    outcome: Outcome = {P.ACCESS_ACCEPT: "accept", P.ACCESS_REJECT: "reject", P.ACCESS_CHALLENGE: "challenge"}.get(
        resp.code, "error"
    )
    replies = [v.decode("utf-8", "replace")[:500] for v in resp.all(P.REPLY_MESSAGE)]
    return Result(
        outcome=outcome,
        server=server.label or f"{server.host}:{server.port}",
        message=" ".join(replies),
        reply_messages=replies,
        attributes=P.describe(resp),
        classes=P.class_values(resp),
        filter_ids=P.filter_ids(resp),
        state=resp.get(P.STATE) or b"",
        server_index=idx,
        message_authenticator=ma,
        elapsed_ms=int((time.monotonic() - started) * 1000),
        tried=tried,
    )


async def authenticate(
    servers: list[Server],
    opts: Options,
    user: str,
    password: str,
    method: str = "pap",
    *,
    state: bytes = b"",
    server_index: int = 0,
) -> Result:
    """Authentifie user. Avec state, c'est la réponse à un Access-Challenge précédent : elle part
    en PAP vers le même serveur (server_index), sans bascule."""
    if method not in METHODS:
        raise ValueError(method)
    started = time.monotonic()
    tried: list[str] = []
    order = [server_index] if state else list(range(len(servers)))
    last = "aucun serveur configuré"
    for idx in order:
        if idx >= len(servers):
            continue
        server = servers[idx]
        label = server.label or f"{server.host}:{server.port}"
        tried.append(label)
        flow = _Flow("pap" if state else method, user, password)
        attrs = _base_attrs(user, opts) + flow.first()
        if state:
            attrs.append((P.STATE, state))
        for _ in range(MAX_EAP_ROUNDS):
            got = await _exchange(server, opts, attrs)
            if isinstance(got, str):
                last = got
                break
            resp, ma = got
            eap = resp.eap()
            if flow.method.startswith("eap-") and eap is not None:
                if resp.code == P.ACCESS_CHALLENGE:
                    answer = flow.eap_next(eap)
                    if answer is None:
                        res = _result(resp, server, idx, ma, started, tried)
                        res.outcome = "reject"
                        res.server_proof = flow.proof
                        res.message = res.message or "échange EAP interrompu"
                        return res
                    attrs = _base_attrs(user, opts) + _eap_attrs(answer)
                    st = resp.get(P.STATE)
                    if st:
                        attrs.append((P.STATE, st))
                    continue
            res = _result(resp, server, idx, ma, started, tried)
            if res.ok:
                flow.accept(resp)
                if flow.method == "mschapv2" and flow.proof is False:
                    # Accepté sans preuve valable : on ne fait pas confiance à ce serveur.
                    res.outcome = "reject"
                    res.message = "le serveur n'a pas prouvé qu'il connaît le mot de passe (MS-CHAP2-Success)"
            res.server_proof = flow.proof
            return res
        else:
            return Result("error", server=label, message="échange EAP trop long", tried=tried)
    return Result(
        "timeout" if last == "timeout" else "error",
        message=last,
        tried=tried,
        elapsed_ms=int((time.monotonic() - started) * 1000),
    )
