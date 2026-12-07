"""Briques cryptographiques des méthodes RADIUS : MD4, DES, PAP, CHAP, MS-CHAP v1 et v2.

MD4 et DES sont obsolètes, mais MS-CHAP en a besoin : c'est le protocole que parlent Windows
NPS et la plupart des serveurs RADIUS d'entreprise. OpenSSL 3 ne fournit plus MD4 par défaut,
d'où cette implémentation courte (RFC 1320). DES passe par TripleDES avec trois fois la même
clé, ce qui revient exactement à un DES simple.

Les vecteurs de test des RFC 2433 et 2759 sont repris dans tests/test_radius_crypto.py.
"""

import hashlib
import hmac
import struct

from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
from cryptography.hazmat.primitives.ciphers import Cipher, modes

# --- MD4 (RFC 1320) ------------------------------------------------------------------------


def _rotl(x: int, n: int) -> int:
    x &= 0xFFFFFFFF
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


def md4(data: bytes) -> bytes:
    msg = bytearray(data)
    bit_len = (8 * len(data)) & 0xFFFFFFFFFFFFFFFF
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += struct.pack("<Q", bit_len)
    a, b, c, d = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476

    def f(x, y, z):
        return (x & y) | (~x & z)

    def g(x, y, z):
        return (x & y) | (x & z) | (y & z)

    def h(x, y, z):
        return x ^ y ^ z

    for off in range(0, len(msg), 64):
        x = struct.unpack("<16I", msg[off : off + 64])
        aa, bb, cc, dd = a, b, c, d
        for i in (0, 4, 8, 12):
            a = _rotl(a + f(b, c, d) + x[i], 3)
            d = _rotl(d + f(a, b, c) + x[i + 1], 7)
            c = _rotl(c + f(d, a, b) + x[i + 2], 11)
            b = _rotl(b + f(c, d, a) + x[i + 3], 19)
        for i in (0, 1, 2, 3):
            a = _rotl(a + g(b, c, d) + x[i] + 0x5A827999, 3)
            d = _rotl(d + g(a, b, c) + x[i + 4] + 0x5A827999, 5)
            c = _rotl(c + g(d, a, b) + x[i + 8] + 0x5A827999, 9)
            b = _rotl(b + g(c, d, a) + x[i + 12] + 0x5A827999, 13)
        for i in (0, 2, 1, 3):
            a = _rotl(a + h(b, c, d) + x[i] + 0x6ED9EBA1, 3)
            d = _rotl(d + h(a, b, c) + x[i + 8] + 0x6ED9EBA1, 9)
            c = _rotl(c + h(d, a, b) + x[i + 4] + 0x6ED9EBA1, 11)
            b = _rotl(b + h(c, d, a) + x[i + 12] + 0x6ED9EBA1, 15)
        a = (a + aa) & 0xFFFFFFFF
        b = (b + bb) & 0xFFFFFFFF
        c = (c + cc) & 0xFFFFFFFF
        d = (d + dd) & 0xFFFFFFFF
    return struct.pack("<4I", a, b, c, d)


# --- DES ---------------------------------------------------------------------------------------


def _des_key(key7: bytes) -> bytes:
    """Clé de 7 octets étendue à 8 octets avec bits de parité, comme le fait MS-CHAP."""
    bits = int.from_bytes(key7, "big")
    out = bytearray()
    for i in range(8):
        byte = ((bits >> (56 - 7 * (i + 1))) & 0x7F) << 1
        parity = bin(byte).count("1") % 2 == 0
        out.append(byte | (1 if parity else 0))
    return bytes(out)


def des_encrypt(key7: bytes, block: bytes) -> bytes:
    key = _des_key(key7)
    enc = Cipher(TripleDES(key * 3), modes.ECB()).encryptor()  # noqa: S305  # nosec B305 (imposé par MS-CHAP)
    return enc.update(block) + enc.finalize()


# --- PAP (RFC 2865, 5.2) -----------------------------------------------------------------------


def pap_hide(password: bytes, secret: bytes, authenticator: bytes) -> bytes:
    if len(password) > 128:
        raise ValueError("mot de passe trop long pour RADIUS (128 octets au maximum)")
    padded = password + b"\x00" * (-len(password) % 16 or (16 if not password else 0))
    out = b""
    last = authenticator
    for i in range(0, len(padded), 16):
        b = hashlib.md5(secret + last, usedforsecurity=False).digest()
        chunk = bytes(x ^ y for x, y in zip(padded[i : i + 16], b, strict=True))
        out += chunk
        last = chunk
    return out


def pap_reveal(hidden: bytes, secret: bytes, authenticator: bytes) -> bytes:
    """Opération inverse, utilisée par le faux serveur des tests."""
    out = b""
    last = authenticator
    for i in range(0, len(hidden), 16):
        b = hashlib.md5(secret + last, usedforsecurity=False).digest()
        chunk = hidden[i : i + 16]
        out += bytes(x ^ y for x, y in zip(chunk, b, strict=True))
        last = chunk
    return out.rstrip(b"\x00")


# --- CHAP (RFC 1994) ---------------------------------------------------------------------------


def chap_response(ident: int, password: bytes, challenge: bytes) -> bytes:
    # CHAP et EAP-MD5 imposent MD5 (RFC 1994, 3748) : rien n'est stocké
    # nosemgrep: python.lang.security.audit.md5-used-as-password.md5-used-as-password
    return hashlib.md5(bytes([ident]) + password + challenge, usedforsecurity=False).digest()


# --- MS-CHAP v1 (RFC 2433) et v2 (RFC 2759) ----------------------------------------------------


def nt_password_hash(password: str) -> bytes:
    return md4(password.encode("utf-16-le"))


def challenge_response(challenge8: bytes, pw_hash: bytes) -> bytes:
    z = pw_hash + b"\x00" * 5
    return des_encrypt(z[0:7], challenge8) + des_encrypt(z[7:14], challenge8) + des_encrypt(z[14:21], challenge8)


def mschap_username(user: str) -> bytes:
    """Nom utilisé dans le calcul MS-CHAPv2 : sans le préfixe DOMAINE\\ (RFC 2759, 8.2)."""
    return user.rsplit("\\", 1)[-1].encode()


def challenge_hash(peer: bytes, authenticator: bytes, user: str) -> bytes:
    # MS-CHAPv2 impose SHA-1 (RFC 2759) : rien n'est stocké
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(peer + authenticator + mschap_username(user), usedforsecurity=False).digest()[:8]


def mschapv2_nt_response(authenticator: bytes, peer: bytes, user: str, password: str) -> bytes:
    return challenge_response(challenge_hash(peer, authenticator, user), nt_password_hash(password))


_MAGIC1 = b"Magic server to client signing constant"
_MAGIC2 = b"Pad to make it do more than one iteration"


def mschapv2_authenticator_response(
    password: str, nt_response: bytes, peer: bytes, authenticator: bytes, user: str
) -> str:
    """Valeur « S=… » que le serveur doit renvoyer : elle prouve qu'il connaît le mot de passe."""
    hh = md4(nt_password_hash(password))
    # MS-CHAPv2 impose SHA-1 (RFC 2759) : rien n'est stocké
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    digest = hashlib.sha1(hh + nt_response + _MAGIC1, usedforsecurity=False).digest()
    # MS-CHAPv2 impose SHA-1 (RFC 2759) : rien n'est stocké
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    digest = hashlib.sha1(digest + challenge_hash(peer, authenticator, user) + _MAGIC2, usedforsecurity=False).digest()
    return "S=" + digest.hex().upper()


def mschapv2_check_success(expected: str, received: bytes) -> bool:
    text = received.decode("ascii", "replace")
    # « S=<40 hex> » éventuellement suivi de « M=message »
    found = text[text.find("S=") : text.find("S=") + 42] if "S=" in text else ""
    return hmac.compare_digest(found.upper(), expected.upper())
