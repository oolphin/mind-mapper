"""Faux serveur RADIUS pour les tests : PAP, CHAP, MS-CHAP v1/v2, EAP-MD5, EAP-MSCHAPv2 et
second facteur par Access-Challenge.

Il réutilise les briques de app.radius.crypto, mais les vecteurs officiels des RFC sont testés
à part (test_radius_crypto.py) et la CI fait aussi tourner un vrai FreeRADIUS : un défaut
commun au client et à ce serveur ne passerait pas inaperçu.
"""

import asyncio
import hashlib
import os
import struct
from dataclasses import dataclass, field

from app.radius import crypto
from app.radius import packet as P


@dataclass
class Account:
    password: str
    classes: list[str] = field(default_factory=list)
    filter_ids: list[str] = field(default_factory=list)
    # Code à demander par Access-Challenge après le mot de passe (second facteur du serveur)
    otp: str | None = None


@dataclass
class FakeRadius:
    secret: bytes = b"secret-de-test"
    accounts: dict[str, Account] = field(default_factory=dict)
    # Comportements anormaux à simuler
    silent: bool = False
    no_message_authenticator: bool = False
    bad_mschapv2_proof: bool = False
    requests: list[P.Packet] = field(default_factory=list)
    port: int = 0
    _transport: asyncio.DatagramTransport | None = None
    _eap: dict[bytes, dict] = field(default_factory=dict)
    _pending_otp: dict[bytes, str] = field(default_factory=dict)

    async def start(self) -> "FakeRadius":
        loop = asyncio.get_running_loop()
        server = self

        class Proto(asyncio.DatagramProtocol):
            def connection_made(self, transport):
                server._transport = transport

            def datagram_received(self, data, addr):
                reply = server.handle(data)
                if reply:
                    server._transport.sendto(reply, addr)

        transport, _ = await loop.create_datagram_endpoint(Proto, local_addr=("127.0.0.1", 0))
        self.port = transport.get_extra_info("sockname")[1]
        return self

    def stop(self) -> None:
        if self._transport:
            self._transport.close()

    # --- Traitement d'une demande ------------------------------------------------------------

    def handle(self, data: bytes) -> bytes | None:
        req = P.decode(data)
        self.requests.append(req)
        if self.silent:
            return None
        if P.check_request_message_authenticator(data, self.secret) == "invalid":
            return None  # comme FreeRADIUS : une demande signée avec un autre secret est ignorée
        user = (req.get(P.USER_NAME) or b"").decode()
        account = self.accounts.get(user)
        state = req.get(P.STATE)
        if state and state in self._pending_otp:
            code = crypto.pap_reveal(req.get(P.USER_PASSWORD) or b"", self.secret, req.authenticator).decode()
            expected = self._pending_otp.pop(state)
            return self._reply(req, P.ACCESS_ACCEPT if code == expected else P.ACCESS_REJECT, account)
        if req.eap() is not None:
            return self._eap_step(req, user, account)
        ok, extra = self._check(req, user, account)
        if ok and account and account.otp:
            st = os.urandom(12)
            self._pending_otp[st] = account.otp
            return self._reply(
                req, P.ACCESS_CHALLENGE, None, [(P.STATE, st), (P.REPLY_MESSAGE, b"Code envoye par SMS")]
            )
        return self._reply(req, P.ACCESS_ACCEPT if ok else P.ACCESS_REJECT, account if ok else None, extra)

    def _check(self, req: P.Packet, user: str, account: Account | None) -> tuple[bool, list]:
        if account is None:
            return False, []
        pw = account.password
        hidden = req.get(P.USER_PASSWORD)
        if hidden is not None:
            return crypto.pap_reveal(hidden, self.secret, req.authenticator).decode() == pw, []
        chap = req.get(P.CHAP_PASSWORD)
        if chap is not None:
            challenge = req.get(P.CHAP_CHALLENGE) or req.authenticator
            return crypto.chap_response(chap[0], pw.encode(), challenge) == chap[1:], []
        ms_challenge = req.vsa(P.MICROSOFT, P.MS_CHAP_CHALLENGE)
        v2 = req.vsa(P.MICROSOFT, P.MS_CHAP2_RESPONSE)
        if ms_challenge and v2:
            peer, nt = v2[2:18], v2[26:50]
            if crypto.mschapv2_nt_response(ms_challenge, peer, user, pw) != nt:
                return False, []
            proof = crypto.mschapv2_authenticator_response(pw, nt, peer, ms_challenge, user)
            if self.bad_mschapv2_proof:
                proof = "S=" + "0" * 40
            return True, [P.vsa(P.MICROSOFT, P.MS_CHAP2_SUCCESS, bytes([v2[0]]) + proof.encode())]
        v1 = req.vsa(P.MICROSOFT, P.MS_CHAP_RESPONSE)
        if ms_challenge and v1:
            return crypto.challenge_response(ms_challenge, crypto.nt_password_hash(pw)) == v1[26:50], []
        return False, []

    def _eap_step(self, req: P.Packet, user: str, account: Account | None) -> bytes:
        msg = req.eap() or b""
        state = req.get(P.STATE) or b""
        ctx = self._eap.get(state)
        typ = msg[4] if len(msg) > 4 else None
        if ctx is None:  # identité reçue : on propose d'abord PEAP (25), le client doit répondre NAK
            st = os.urandom(8)
            self._eap[st] = {"step": "offer", "id": 1}
            return self._challenge(req, st, struct.pack("!BBHB", 1, 1, 6, 25) + b"\x20")
        if ctx["step"] == "offer" and typ == 3:
            wanted = msg[5]
            st = os.urandom(8)
            if wanted == 4:
                challenge = os.urandom(16)
                self._eap[st] = {"step": "md5", "id": 2, "challenge": challenge}
                body = bytes([4, 16]) + challenge
            else:
                challenge = os.urandom(16)
                self._eap[st] = {"step": "ms", "id": 2, "challenge": challenge}
                value = bytes([1, 7]) + struct.pack("!H", 4 + 1 + 16 + 4) + bytes([16]) + challenge + b"fake"
                body = bytes([26]) + value
            return self._challenge(req, st, struct.pack("!BBH", 1, 2, 4 + len(body)) + body)
        if ctx["step"] == "md5":
            ok = (
                account is not None
                and msg[6:22]
                == hashlib.md5(  # noqa: S324
                    bytes([msg[1]]) + account.password.encode() + ctx["challenge"]
                ).digest()
            )
            return self._eap_end(req, ok, account)
        if ctx["step"] == "ms":
            data = msg[5:]
            peer, nt = data[5:21], data[29:53]
            ok = (
                account is not None
                and crypto.mschapv2_nt_response(ctx["challenge"], peer, user, account.password) == nt
            )
            if not ok:
                return self._eap_end(req, False, None)
            proof = crypto.mschapv2_authenticator_response(account.password, nt, peer, ctx["challenge"], user)
            st = os.urandom(8)
            self._eap[st] = {"step": "ms-ok"}
            text = (proof + " M=ok").encode()
            body = bytes([26, 3, 7]) + struct.pack("!H", 4 + len(text)) + text
            return self._challenge(req, st, struct.pack("!BBH", 1, 3, 4 + len(body)) + body)
        if ctx["step"] == "ms-ok":
            return self._eap_end(req, typ == 26 and msg[5] == 3, account)
        return self._eap_end(req, False, None)

    def _challenge(self, req: P.Packet, state: bytes, eap: bytes) -> bytes:
        return self._reply(req, P.ACCESS_CHALLENGE, None, [(P.STATE, state), (P.EAP_MESSAGE, eap)])

    def _eap_end(self, req: P.Packet, ok: bool, account: Account | None) -> bytes:
        eap = struct.pack("!BBH", 3 if ok else 4, 9, 4)
        return self._reply(
            req, P.ACCESS_ACCEPT if ok else P.ACCESS_REJECT, account if ok else None, [(P.EAP_MESSAGE, eap)]
        )

    def _reply(self, req: P.Packet, code: int, account: Account | None, extra: list | None = None) -> bytes:
        attrs = list(extra or [])
        if account:
            attrs += [(P.CLASS, c.encode()) for c in account.classes]
            attrs += [(P.FILTER_ID, f.encode()) for f in account.filter_ids]
            attrs.append((P.REPLY_MESSAGE, b"Bienvenue"))
        pkt = P.Packet(code, req.ident, b"\x00" * 16, attrs)
        return P.encode(
            pkt,
            self.secret,
            with_message_authenticator=not self.no_message_authenticator,
            request_auth=req.authenticator,
        )
