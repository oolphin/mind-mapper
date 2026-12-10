"""SAML 2.0 côté fournisseur de service (SP) : demande par redirection, réponse par POST.

La demande (AuthnRequest) part en HTTP-Redirect, sans signature : c'est l'usage courant et le
fournisseur d'identité n'a rien à vérifier dessus. La réponse revient en HTTP-POST sur l'ACS.

Contrôles sur la réponse, tous obligatoires :

- signature XML (signxml) de la réponse ou de l'assertion, avec un des certificats du
  fournisseur saisis par l'administrateur, algorithmes SHA-2 seulement sauf réglage contraire ;
- on ne lit que ce que la signature couvre (protection contre l'enveloppement de signature) ;
- statut Success, émetteur, Destination et Recipient égaux à l'ACS, audience égale à notre
  identifiant, InResponseTo égal à la demande partie de ce navigateur ;
- dates NotBefore / NotOnOrAfter, deux minutes de tolérance d'horloge ;
- une seule assertion, pas d'assertion chiffrée (non prise en charge, dit à l'administrateur).

Le XML est lu sans entités externes, sans accès réseau et sans DTD.
"""

import base64
import html
import secrets
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from lxml import etree
from signxml import SignatureConfiguration, XMLVerifier
from signxml.algorithms import DigestAlgorithm, SignatureMethod
from signxml.exceptions import SignXMLException

from .settings import Identity, Provider, normalize_groups

NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
    "md": "urn:oasis:names:tc:SAML:2.0:metadata",
}
SKEW = timedelta(minutes=2)
MAX_RESPONSE = 512 * 1024
SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
EMAIL_ATTRS = (
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
    "urn:oid:0.9.2342.19200300.100.1.3",
    "email",
    "mail",
)
NAME_ATTRS = (
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name",
    "http://schemas.microsoft.com/identity/claims/displayname",
    "urn:oid:2.16.840.1.113730.3.1.241",
    "displayName",
    "name",
)
GROUP_ATTRS = (
    "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups",
    "http://schemas.microsoft.com/ws/2008/06/identity/claims/role",
    "memberOf",
    "groups",
    "Role",
)


class SamlError(Exception):
    pass


def _parser() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False, no_network=True, dtd_validation=False, load_dtd=False, huge_tree=False
    )


def _parse(raw: bytes) -> etree._Element:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise SamlError("XML refusé : DTD ou entité présente")
    try:
        return etree.fromstring(raw, parser=_parser())  # noqa: S320 : analyseur durci ci-dessus
    except etree.XMLSyntaxError as exc:
        raise SamlError("XML illisible") from exc


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(v)
    except ValueError as exc:
        raise SamlError(f"Date illisible : {value[:40]}") from exc
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def new_request_id() -> str:
    # Un identifiant XML doit commencer par une lettre ou un souligné
    return "_" + secrets.token_hex(20)


def authn_request(p: Provider, acs: str, entity_id: str, request_id: str, relay_state: str) -> str:
    """Adresse de redirection vers le fournisseur, demande compressée et encodée."""
    xml = (
        '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
        f'ID="{request_id}" Version="2.0" IssueInstant="{_iso(_now())}" '
        f'Destination="{_attr(p.idp_sso_url)}" AssertionConsumerServiceURL="{_attr(acs)}" '
        f'ProtocolBinding="{POST}">'
        f"<saml:Issuer>{html.escape(entity_id)}</saml:Issuer>"
        '<samlp:NameIDPolicy AllowCreate="true"/>'
        "</samlp:AuthnRequest>"
    )
    deflated = zlib.compress(xml.encode())[2:-4]
    query = urlencode({"SAMLRequest": base64.b64encode(deflated).decode(), "RelayState": relay_state})
    sep = "&" if "?" in p.idp_sso_url else "?"
    return f"{p.idp_sso_url}{sep}{query}"


def certificates(p: Provider) -> list[x509.Certificate]:
    out = []
    for pem in p.idp_certs:
        try:
            out.append(load_cert(pem))
        except SamlError:
            continue
    return out


def load_cert(text: str) -> x509.Certificate:
    """Certificat PEM, ou base64 nu tel qu'il apparaît dans les métadonnées."""
    t = text.strip()
    if not t:
        raise SamlError("Certificat vide")
    try:
        if "BEGIN CERTIFICATE" in t:
            return x509.load_pem_x509_certificate(t.encode())
        return x509.load_der_x509_certificate(base64.b64decode("".join(t.split())))
    except (ValueError, TypeError) as exc:
        raise SamlError("Certificat du fournisseur illisible") from exc


def cert_pem(cert: x509.Certificate) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding

    return cert.public_bytes(Encoding.PEM).decode()


def _config(p: Provider) -> SignatureConfiguration:
    if p.allow_sha1:
        return SignatureConfiguration(
            location="./", signature_methods=frozenset(SignatureMethod), digest_algorithms=frozenset(DigestAlgorithm)
        )
    # Signature attendue directement sous l'élément vérifié, pas plus bas
    return SignatureConfiguration(location="./")


def _verify(element: etree._Element, p: Provider) -> etree._Element | None:
    """Élément tel que couvert par la signature, ou None s'il n'a pas de signature à lui."""
    sig = element.find("ds:Signature", NS)
    if sig is None:
        return None
    certs = certificates(p)
    if not certs:
        raise SamlError("Aucun certificat du fournisseur enregistré")
    last: Exception | None = None
    raw = etree.tostring(element)
    for cert in certs:
        try:
            result = XMLVerifier().verify(raw, x509_cert=cert, expect_config=_config(p), id_attribute="ID")
        except SignXMLException as exc:
            last = exc
            continue
        signed = result.signed_xml
        # La signature doit couvrir l'élément lui-même, pas un morceau choisi à l'intérieur
        if signed is None or signed.tag != element.tag or signed.get("ID") != element.get("ID"):
            raise SamlError("La signature ne couvre pas l'élément attendu")
        return signed
    raise SamlError(f"Signature refusée : {last}")


def parse_response(
    b64: str,
    p: Provider,
    *,
    acs: str,
    entity_id: str,
    request_id: str,
    now: datetime | None = None,
) -> Identity:
    now = now or _now()
    try:
        raw = base64.b64decode(b64, validate=False)
    except (ValueError, TypeError) as exc:
        raise SamlError("Réponse SAML illisible (base64)") from exc
    if len(raw) > MAX_RESPONSE:
        raise SamlError("Réponse SAML trop volumineuse")
    root = _parse(raw)
    if root.tag != f"{{{NS['samlp']}}}Response":
        raise SamlError("Ce n'est pas une réponse SAML (samlp:Response attendu)")
    if root.find("saml:EncryptedAssertion", NS) is not None:
        raise SamlError("Assertion chiffrée : désactivez le chiffrement côté fournisseur (non pris en charge)")
    assertions = root.findall("saml:Assertion", NS)
    if len(assertions) != 1:
        raise SamlError("La réponse doit contenir exactement une assertion")

    # Statut avant la signature : un refus du fournisseur (mot de passe faux…) n'est pas signé partout
    code = root.find("samlp:Status/samlp:StatusCode", NS)
    status = code.get("Value") if code is not None else None
    if status != SUCCESS:
        sub = code.find("samlp:StatusCode", NS) if code is not None else None
        detail = (sub.get("Value") if sub is not None else status) or "inconnu"
        raise SamlError(f"Le fournisseur a refusé la connexion ({detail.rsplit(':', 1)[-1]})")

    signed_response = _verify(root, p)
    if signed_response is not None:
        found = signed_response.findall("saml:Assertion", NS)
        if len(found) != 1:
            raise SamlError("La réponse signée doit contenir exactement une assertion")
        assertion = found[0]
        response = signed_response
        # Une assertion signée en plus de la réponse est aussi vérifiée
        if assertion.find("ds:Signature", NS) is not None:
            checked = _verify(assertion, p)
            assertion = checked if checked is not None else assertion
    else:
        assertion = _verify(assertions[0], p)
        if assertion is None:
            raise SamlError("Ni la réponse ni l'assertion ne sont signées")
        response = root

    dest = response.get("Destination")
    if dest is not None and dest != acs:
        raise SamlError(f"Réponse destinée à une autre adresse ({dest})")
    irt = response.get("InResponseTo")
    if irt is not None and not secrets.compare_digest(irt, request_id):
        raise SamlError("Réponse à une autre demande (InResponseTo)")

    issuer = assertion.findtext("saml:Issuer", namespaces=NS)
    if p.idp_entity_id and (issuer or "").strip() != p.idp_entity_id.strip():
        raise SamlError(f"Assertion d'un autre émetteur ({issuer})")

    cond = assertion.find("saml:Conditions", NS)
    if cond is None:
        raise SamlError("Assertion sans conditions de validité")
    nb, noa = _date(cond.get("NotBefore")), _date(cond.get("NotOnOrAfter"))
    if nb and now + SKEW < nb:
        raise SamlError("Assertion pas encore valable (vérifiez l'heure des serveurs)")
    if noa and now - SKEW >= noa:
        raise SamlError("Assertion expirée (vérifiez l'heure des serveurs)")
    audiences = [a.text.strip() for a in cond.iterfind("saml:AudienceRestriction/saml:Audience", NS) if a.text]
    if entity_id not in audiences:
        raise SamlError(f"Assertion destinée à une autre application (audience {', '.join(audiences) or 'absente'})")

    subject = assertion.find("saml:Subject", NS)
    name_id = subject.find("saml:NameID", NS) if subject is not None else None
    if name_id is None or not (name_id.text or "").strip():
        raise SamlError("Assertion sans NameID")
    confirmed = False
    for sc in subject.iterfind("saml:SubjectConfirmation", NS):
        if sc.get("Method") != "urn:oasis:names:tc:SAML:2.0:cm:bearer":
            continue
        data = sc.find("saml:SubjectConfirmationData", NS)
        if data is None:
            continue
        if data.get("Recipient") != acs:
            continue
        if data.get("InResponseTo") and not secrets.compare_digest(data.get("InResponseTo"), request_id):
            continue
        sc_noa = _date(data.get("NotOnOrAfter"))
        if sc_noa is None or now - SKEW >= sc_noa:
            continue
        confirmed = True
    if not confirmed:
        raise SamlError("Confirmation du sujet absente ou invalide (Recipient, InResponseTo ou date)")
    # Réponse sollicitée : l'InResponseTo doit venir d'un élément couvert par la signature.
    # Si seule l'assertion est signée, l'enveloppe samlp:Response peut avoir été refaite par
    # un tiers autour d'une assertion volée : on exige alors l'InResponseTo dans l'assertion.
    signed_irt = irt if signed_response is not None else None
    if signed_irt is None and not any(
        sc.find("saml:SubjectConfirmationData", NS) is not None
        and sc.find("saml:SubjectConfirmationData", NS).get("InResponseTo")
        for sc in subject.iterfind("saml:SubjectConfirmation", NS)
    ):
        raise SamlError("Réponse non sollicitée refusée : lancez la connexion depuis l'application")

    attrs: dict[str, list[str]] = {}
    for a in assertion.iterfind("saml:AttributeStatement/saml:Attribute", NS):
        key = a.get("Name") or ""
        values = ["".join(v.itertext()).strip() for v in a.iterfind("saml:AttributeValue", NS)]
        attrs.setdefault(key, []).extend(v for v in values if v)
        friendly = a.get("FriendlyName")
        if friendly and friendly not in attrs:
            attrs[friendly] = attrs[key]

    def first(name: str, defaults: tuple[str, ...]) -> str | None:
        for key in ([name] if name else []) + list(defaults):
            if attrs.get(key):
                return attrs[key][0]
        return None

    subject_text = "".join(name_id.itertext()).strip()
    email = first(p.email_attribute, EMAIL_ATTRS)
    if not email and "emailAddress" in (name_id.get("Format") or "") and "@" in subject_text:
        email = subject_text
    groups: list[str] = []
    for key in [p.groups_attribute] if p.groups_attribute else list(GROUP_ATTRS):
        groups.extend(attrs.get(key, []))
    return Identity(
        subject=subject_text[:255],
        email=email.strip().lower()[:254] if email and "@" in email else None,
        email_verified=True,
        name=(first(p.name_attribute, NAME_ATTRS) or "")[:120] or None,
        groups=normalize_groups(groups),
        claims={
            "NameID": subject_text,
            "NameIDFormat": name_id.get("Format"),
            "Issuer": issuer,
            **attrs,
            # Identifiant de l'assertion signée, pour refuser un second usage (voir routers/sso.py)
            "_assertion_id": (assertion.get("ID") or "")[:256],
        },
    )


# --- Métadonnées -----------------------------------------------------------------------------


def sp_metadata(entity_id: str, acs: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<md:EntityDescriptor xmlns:md="{NS["md"]}" entityID="{_attr(entity_id)}">'
        '<md:SPSSODescriptor AuthnRequestsSigned="false" WantAssertionsSigned="true" '
        'protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">'
        "<md:NameIDFormat>urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress</md:NameIDFormat>"
        "<md:NameIDFormat>urn:oasis:names:tc:SAML:2.0:nameid-format:persistent</md:NameIDFormat>"
        f'<md:AssertionConsumerService Binding="{POST}" Location="{_attr(acs)}" index="0" isDefault="true"/>'
        "</md:SPSSODescriptor></md:EntityDescriptor>\n"
    )


@dataclass
class IdpMetadata:
    entity_id: str
    sso_url: str
    certs: list[str]


def parse_idp_metadata(xml: str) -> IdpMetadata:
    """Métadonnées collées par l'administrateur (ADFS, Entra ID, Keycloak, Okta…)."""
    root = _parse(xml.strip().encode())
    if root.tag == f"{{{NS['md']}}}EntitiesDescriptor":
        found = root.find("md:EntityDescriptor", NS)
        if found is None:
            raise SamlError("Aucun EntityDescriptor dans les métadonnées")
        root = found
    if root.tag != f"{{{NS['md']}}}EntityDescriptor":
        raise SamlError("Métadonnées SAML attendues (md:EntityDescriptor)")
    idp = root.find("md:IDPSSODescriptor", NS)
    if idp is None:
        raise SamlError("Ces métadonnées ne décrivent pas un fournisseur d'identité (IDPSSODescriptor)")
    url = ""
    for sso in idp.iterfind("md:SingleSignOnService", NS):
        if sso.get("Binding") == REDIRECT:
            url = sso.get("Location") or ""
            break
    if not url:
        raise SamlError("Le fournisseur ne propose pas la liaison HTTP-Redirect")
    certs: list[str] = []
    for kd in idp.iterfind("md:KeyDescriptor", NS):
        if kd.get("use") not in (None, "signing"):
            continue
        for c in kd.iterfind("ds:KeyInfo/ds:X509Data/ds:X509Certificate", NS):
            pem = cert_pem(load_cert(c.text or ""))
            if pem not in certs:
                certs.append(pem)
    if not certs:
        raise SamlError("Aucun certificat de signature dans les métadonnées")
    return IdpMetadata(entity_id=root.get("entityID") or "", sso_url=url, certs=certs[:4])


def describe_cert(pem: str) -> dict:
    cert = load_cert(pem)
    return {
        "subject": cert.subject.rfc4514_string()[:200],
        "not_before": cert.not_valid_before_utc.isoformat(),
        "not_after": cert.not_valid_after_utc.isoformat(),
        "expired": cert.not_valid_after_utc < _now(),
        "fingerprint": cert.fingerprint(hashes.SHA256()).hex(":").upper(),
    }
