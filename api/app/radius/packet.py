"""Paquets RADIUS (RFC 2865) : encodage, décodage et contrôles d'intégrité.

Chaque demande porte un Message-Authenticator (HMAC-MD5, RFC 3579). Depuis la faille
BlastRADIUS (CVE-2024-3596), c'est la seule protection fiable contre un attaquant placé entre
l'application et le serveur : on l'envoie toujours, et on peut exiger qu'il soit présent dans
la réponse (réglage par défaut).
"""

import hashlib
import hmac
import ipaddress
import struct
from dataclasses import dataclass, field

ACCESS_REQUEST = 1
ACCESS_ACCEPT = 2
ACCESS_REJECT = 3
ACCESS_CHALLENGE = 11
CODES = {ACCESS_REQUEST: "Access-Request", ACCESS_ACCEPT: "Access-Accept", ACCESS_REJECT: "Access-Reject"}
CODES[ACCESS_CHALLENGE] = "Access-Challenge"

USER_NAME = 1
USER_PASSWORD = 2
CHAP_PASSWORD = 3
NAS_IP_ADDRESS = 4
SERVICE_TYPE = 6
FILTER_ID = 11
REPLY_MESSAGE = 18
STATE = 24
CLASS = 25
VENDOR_SPECIFIC = 26
CALLING_STATION_ID = 31
NAS_IDENTIFIER = 32
CHAP_CHALLENGE = 60
NAS_PORT_TYPE = 61
EAP_MESSAGE = 79
MESSAGE_AUTHENTICATOR = 80

MICROSOFT = 311
MS_CHAP_RESPONSE = 1
MS_CHAP_ERROR = 2
MS_CHAP_CHALLENGE = 11
MS_CHAP2_RESPONSE = 25
MS_CHAP2_SUCCESS = 26

# Noms affichés dans l'écran de test. Les attributs absents de la liste s'affichent par numéro.
NAMES = {
    1: "User-Name",
    4: "NAS-IP-Address",
    5: "NAS-Port",
    6: "Service-Type",
    7: "Framed-Protocol",
    8: "Framed-IP-Address",
    9: "Framed-IP-Netmask",
    11: "Filter-Id",
    12: "Framed-MTU",
    18: "Reply-Message",
    22: "Framed-Route",
    24: "State",
    25: "Class",
    27: "Session-Timeout",
    28: "Idle-Timeout",
    29: "Termination-Action",
    32: "NAS-Identifier",
    44: "Acct-Session-Id",
    61: "NAS-Port-Type",
    64: "Tunnel-Type",
    65: "Tunnel-Medium-Type",
    79: "EAP-Message",
    80: "Message-Authenticator",
    81: "Tunnel-Private-Group-Id",
    85: "Acct-Interim-Interval",
    88: "Framed-Pool",
}
MS_NAMES = {
    2: "MS-CHAP-Error",
    7: "MS-MPPE-Encryption-Policy",
    8: "MS-MPPE-Encryption-Types",
    10: "MS-CHAP-Domain",
    16: "MS-MPPE-Send-Key",
    17: "MS-MPPE-Recv-Key",
    26: "MS-CHAP2-Success",
}
# Valeurs texte : affichées telles quelles. Les autres en hexadécimal ou en entier.
TEXT = {1, 11, 18, 22, 32, 44, 81, 88}
INTEGER = {5, 6, 7, 12, 27, 28, 29, 61, 64, 65, 85}
ADDRESS = {4, 8, 9}
# Jamais affichés en clair : clés de chiffrement de session.
SECRET_VSA = {16, 17}
SERVICE_TYPES = {1: "Login-User", 2: "Framed-User", 6: "Administrative-User", 8: "Authenticate-Only"}


class PacketError(Exception):
    pass


@dataclass
class Packet:
    code: int
    ident: int
    authenticator: bytes
    attrs: list[tuple[int, bytes]] = field(default_factory=list)

    def get(self, typ: int) -> bytes | None:
        for t, v in self.attrs:
            if t == typ:
                return v
        return None

    def all(self, typ: int) -> list[bytes]:
        return [v for t, v in self.attrs if t == typ]

    def vsa(self, vendor: int, typ: int) -> bytes | None:
        for v in self.all(VENDOR_SPECIFIC):
            for vid, vt, val in parse_vsa(v):
                if vid == vendor and vt == typ:
                    return val
        return None

    def eap(self) -> bytes | None:
        parts = self.all(EAP_MESSAGE)
        return b"".join(parts) if parts else None


def attr(typ: int, value: bytes) -> bytes:
    if len(value) > 253:
        raise PacketError(f"attribut {typ} trop long")
    return bytes([typ, len(value) + 2]) + value


def vsa(vendor: int, typ: int, value: bytes) -> tuple[int, bytes]:
    return VENDOR_SPECIFIC, struct.pack("!I", vendor) + bytes([typ, len(value) + 2]) + value


def parse_vsa(value: bytes) -> list[tuple[int, int, bytes]]:
    if len(value) < 6:
        return []
    vendor = struct.unpack("!I", value[:4])[0]
    out, pos = [], 4
    while pos + 2 <= len(value):
        typ, length = value[pos], value[pos + 1]
        if length < 2 or pos + length > len(value):
            break
        out.append((vendor, typ, value[pos + 2 : pos + length]))
        pos += length
    return out


def encode(pkt: Packet, secret: bytes, *, with_message_authenticator: bool = True, request_auth: bytes = b"") -> bytes:
    """Encode le paquet. Pour une demande, request_auth est vide ; pour une réponse (faux serveur
    des tests), c'est l'authenticator de la demande et le Response Authenticator est calculé."""
    body = b"".join(attr(t, v) for t, v in pkt.attrs if t != MESSAGE_AUTHENTICATOR)
    if with_message_authenticator:
        body += attr(MESSAGE_AUTHENTICATOR, b"\x00" * 16)
    length = 20 + len(body)
    if length > 4096:
        raise PacketError("paquet trop long")
    auth_for_hmac = request_auth or pkt.authenticator
    head = struct.pack("!BBH", pkt.code, pkt.ident, length)
    if with_message_authenticator:
        mac = hmac.new(secret, head + auth_for_hmac + body, hashlib.md5).digest()
        body = body[:-16] + mac
    if request_auth:
        auth = hashlib.md5(head + request_auth + body + secret, usedforsecurity=False).digest()
        return head + auth + body
    return head + pkt.authenticator + body


def decode(data: bytes) -> Packet:
    if len(data) < 20:
        raise PacketError("paquet trop court")
    code, ident, length = struct.unpack("!BBH", data[:4])
    if length < 20 or length > len(data) or length > 4096:
        raise PacketError("longueur incohérente")
    attrs, pos = [], 20
    while pos < length:
        if pos + 2 > length:
            raise PacketError("attribut tronqué")
        typ, alen = data[pos], data[pos + 1]
        if alen < 2 or pos + alen > length:
            raise PacketError("attribut mal formé")
        attrs.append((typ, data[pos + 2 : pos + alen]))
        pos += alen
    return Packet(code, ident, data[4:20], attrs)


def check_response(data: bytes, request_auth: bytes, secret: bytes) -> tuple[bool, str]:
    """Contrôle du Response Authenticator et du Message-Authenticator d'une réponse.
    Renvoie (authenticator correct, état du Message-Authenticator : valid, absent, invalid)."""
    pkt = decode(data)
    length = struct.unpack("!H", data[2:4])[0]
    raw = data[:length]
    expected = hashlib.md5(raw[:4] + request_auth + raw[20:] + secret, usedforsecurity=False).digest()
    auth_ok = hmac.compare_digest(expected, raw[4:20])
    ma = "absent"
    pos = 20
    while pos < length:
        typ, alen = raw[pos], raw[pos + 1]
        if typ == MESSAGE_AUTHENTICATOR and alen == 18:
            zeroed = raw[: pos + 2] + b"\x00" * 16 + raw[pos + 18 :]
            zeroed = zeroed[:4] + request_auth + zeroed[20:]
            mac = hmac.new(secret, zeroed, hashlib.md5).digest()
            ma = "valid" if hmac.compare_digest(mac, raw[pos + 2 : pos + 18]) else "invalid"
            break
        pos += alen
    _ = pkt
    return auth_ok, ma


def check_request_message_authenticator(data: bytes, secret: bytes) -> str:
    """Pour le faux serveur des tests : valid, absent ou invalid."""
    length = struct.unpack("!H", data[2:4])[0]
    raw, pos = data[:length], 20
    while pos < length:
        typ, alen = raw[pos], raw[pos + 1]
        if typ == MESSAGE_AUTHENTICATOR and alen == 18:
            zeroed = raw[: pos + 2] + b"\x00" * 16 + raw[pos + 18 :]
            mac = hmac.new(secret, zeroed, hashlib.md5).digest()
            return "valid" if hmac.compare_digest(mac, raw[pos + 2 : pos + 18]) else "invalid"
        pos += alen
    return "absent"


def describe(pkt: Packet) -> list[tuple[str, str]]:
    """Attributs lisibles pour l'écran de test. Les clés MPPE et l'EAP brut sont masqués."""
    out: list[tuple[str, str]] = []
    for typ, value in pkt.attrs:
        if typ == MESSAGE_AUTHENTICATOR:
            continue
        if typ == VENDOR_SPECIFIC:
            for vendor, vt, val in parse_vsa(value):
                if vendor == MICROSOFT:
                    name = MS_NAMES.get(vt, f"Microsoft-{vt}")
                    if vt in SECRET_VSA:
                        out.append((name, "(masqué)"))
                    elif vt in (2, 10, 26):
                        out.append((name, _text(val[1:] if vt in (2, 26) else val)))
                    else:
                        out.append((name, val.hex()))
                else:
                    out.append((f"Vendor-{vendor}-{vt}", _printable(val)))
            continue
        name = NAMES.get(typ, f"Attribut-{typ}")
        if typ in TEXT:
            out.append((name, _text(value)))
        elif typ in INTEGER and len(value) == 4:
            n = struct.unpack("!I", value)[0]
            out.append((name, SERVICE_TYPES.get(n, str(n)) if typ == 6 else str(n)))
        elif typ in ADDRESS and len(value) == 4:
            out.append((name, str(ipaddress.IPv4Address(value))))
        elif typ == EAP_MESSAGE:
            out.append((name, f"{len(value)} octets"))
        elif typ == CLASS:
            out.append((name, _printable(value)))
        else:
            out.append((name, value.hex()))
    return out


def _text(value: bytes) -> str:
    return value.decode("utf-8", "replace")[:500]


def _printable(value: bytes) -> str:
    try:
        text = value.decode("utf-8")
        if text.isprintable():
            return text[:500]
    except UnicodeDecodeError:
        pass
    return "0x" + value.hex()


def class_values(pkt: Packet) -> list[str]:
    return [_printable(v) for v in pkt.all(CLASS)]


def filter_ids(pkt: Packet) -> list[str]:
    return [_text(v) for v in pkt.all(FILTER_ID)]
