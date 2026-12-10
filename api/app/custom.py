"""Personnalisation de l'application par l'administrateur.

Tout ce qui est modifiable est rangé dans la table app_setting, une ligne par rubrique.
Une rubrique absente prend les valeurs par défaut ci-dessous : une installation neuve
fonctionne sans rien configurer, et « revenir aux valeurs d'origine » revient à effacer la ligne.

Langues : chaque libellé a une variante anglaise facultative (label_en, tree_en, items_en).
Les valeurs d'origine ont la leur. Un libellé modifié par l'administrateur est affiché tel
qu'il a été saisi, en français comme en anglais, tant qu'il n'a pas rempli la variante anglaise.
"""

import ipaddress
import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import kinds
from .exports.themes import ExportThemes
from .models import AppSetting

HEX = r"^#[0-9a-fA-F]{6}$"
LOGO = re.compile(r"^data:image/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$")
MAX_LOGO = 400_000  # caractères, soit un fichier d'environ 300 Ko


class Branding(BaseModel):
    app_name: str = Field(default="Mind Mapper", min_length=1, max_length=60)
    accent: str = Field(default="#ff2e7e", pattern=HEX)
    logo: str | None = Field(default=None, max_length=MAX_LOGO)

    @field_validator("logo")
    @classmethod
    def _logo(cls, v: str | None) -> str | None:
        if v and not LOGO.match(v):
            raise ValueError("logo attendu en PNG, JPEG, WebP ou SVG")
        return v or None


def _en(v: str | None) -> str | None:
    """Variante anglaise : une chaîne vide revient à ne pas en avoir."""
    v = (v or "").strip()
    return v or None


class StatusStyle(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    label_en: str | None = Field(default=None, max_length=40)
    color: str = Field(pattern=HEX)

    _clean = field_validator("label_en")(classmethod(lambda cls, v: _en(v)))


def _status(label: str, color: str) -> StatusStyle:
    return StatusStyle(label=label, label_en=kinds.en(label), color=color)


class Statuses(BaseModel):
    a_faire: StatusStyle = _status("À faire", "#7a96a1")
    en_cours: StatusStyle = _status("En cours", "#1a63c4")
    termine: StatusStyle = _status("Terminé", "#0b7a55")
    bloque: StatusStyle = _status("Bloqué", "#c3102b")


class TaskDef(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    key_point: bool = False


class PhaseDef(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    tasks: list[TaskDef] = Field(default=[], max_length=60)


class KindDef(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_-]{2,32}$")
    label: str = Field(min_length=1, max_length=80)
    label_en: str | None = Field(default=None, max_length=80)
    tree: list[PhaseDef] = Field(default=[], max_length=40)
    # Carte de départ proposée en anglais ; vide, la carte française sert dans les deux langues
    tree_en: list[PhaseDef] = Field(default=[], max_length=40)

    _clean = field_validator("label_en")(classmethod(lambda cls, v: _en(v)))

    def label_for(self, lang: str) -> str:
        return (self.label_en or self.label) if lang == "en" else self.label

    def tree_for(self, lang: str) -> list[PhaseDef]:
        return (self.tree_en or self.tree) if lang == "en" else self.tree


class Kinds(BaseModel):
    items: list[KindDef] = Field(min_length=1, max_length=60)
    # Types fournis d'origine connus lors du dernier enregistrement : un type ajouté par une
    # mise à jour de l'application apparaît, un type supprimé par l'administrateur ne revient pas.
    known: list[str] = Field(default=[], max_length=200)

    @model_validator(mode="after")
    def _unique(self) -> "Kinds":
        keys = [k.key for k in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("deux types d'intervention ont le même code")
        return self


class ChecklistItemDef(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    is_blocking: bool = False


class ChecklistTemplate(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_-]{2,32}$")
    label: str = Field(min_length=1, max_length=80)
    label_en: str | None = Field(default=None, max_length=80)
    items: list[ChecklistItemDef] = Field(default=[], max_length=100)
    items_en: list[ChecklistItemDef] = Field(default=[], max_length=100)

    _clean = field_validator("label_en")(classmethod(lambda cls, v: _en(v)))

    def label_for(self, lang: str) -> str:
        return (self.label_en or self.label) if lang == "en" else self.label

    def items_for(self, lang: str) -> list[ChecklistItemDef]:
        return (self.items_en or self.items) if lang == "en" else self.items


class Checklists(BaseModel):
    items: list[ChecklistTemplate] = Field(default=[], max_length=100)

    @model_validator(mode="after")
    def _unique(self) -> "Checklists":
        keys = [k.key for k in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("deux modèles de check-list ont le même code")
        return self


class Palette(BaseModel):
    """Couleurs de base d'un mode. Les nuances intermédiaires sont calculées par l'interface."""

    bg: str = Field(pattern=HEX)
    surface: str = Field(pattern=HEX)
    ink: str = Field(pattern=HEX)
    muted: str = Field(pattern=HEX)
    line: str = Field(pattern=HEX)


class CustomPalette(BaseModel):
    """Palette de thème créée par l'administrateur, choisie comme une palette prédéfinie."""

    key: str = Field(pattern=r"^perso-[a-z0-9-]{1,24}$")
    label: str = Field(min_length=1, max_length=40)
    light: Palette
    dark: Palette


class Theme(BaseModel):
    """Apparence de l'application. Les palettes prédéfinies sont décrites côté interface (theme.ts)."""

    default_mode: Literal["system", "light", "dark"] = "system"
    # Chaque utilisateur peut choisir son mode ; sinon tout le monde suit default_mode
    allow_user_mode: bool = True
    preset: str = Field(default="glacier", pattern=r"^[a-z0-9-]{2,32}$")
    accent: str = Field(default="#ff2e7e", pattern=HEX)
    # Palettes retouchées à la main ; absentes, celles du préréglage s'appliquent
    light: Palette | None = None
    dark: Palette | None = None
    radius: int = Field(default=12, ge=0, le=24)
    density: Literal["compacte", "confortable", "aeree"] = "confortable"
    font: Literal["inter", "manrope", "atkinson", "systeme"] = "inter"
    heading_font: Literal["space-grotesk", "inter", "manrope", "atkinson", "systeme"] = "space-grotesk"
    motion: bool = True
    # Palettes créées dans la personnalisation, en plus des palettes prédéfinies
    palettes: list[CustomPalette] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def _palettes(self) -> "Theme":
        keys = [p.key for p in self.palettes]
        if len(keys) != len(set(keys)):
            raise ValueError("deux palettes portent le même identifiant")
        return self


class NamedColor(BaseModel):
    name: str = Field(default="", max_length=40)
    hex: str = Field(pattern=HEX)


class Colors(BaseModel):
    """Couleurs proposées pour les tâches, phases et interventions, et comme couleur principale du thème."""

    # Jeu de teintes prédéfini proposé d'office (aucune : seulement les couleurs de l'organisation)
    palette: Literal["standard", "pastel", "sobre", "daltonien", "aucune"] = "standard"
    # Couleurs de l'organisation (charte, codes métier…), dans l'ordre choisi
    custom: list[NamedColor] = Field(default_factory=list, max_length=60)
    # Laisser choisir une couleur libre en plus des couleurs proposées
    allow_free: bool = True

    @model_validator(mode="after")
    def _unique(self) -> "Colors":
        for c in self.custom:
            c.hex = c.hex.lower()
            c.name = c.name.strip()
        hexes = [c.hex for c in self.custom]
        if len(hexes) != len(set(hexes)):
            raise ValueError("la même couleur figure deux fois dans les couleurs de l'organisation")
        return self


def _cl(key: str, label: str, items: list[tuple[str, bool]]) -> ChecklistTemplate:
    return ChecklistTemplate(
        key=key,
        label=label,
        label_en=kinds.en(label),
        items=[ChecklistItemDef(label=t, is_blocking=b) for t, b in items],
        items_en=[ChecklistItemDef(label=kinds.en(t), is_blocking=b) for t, b in items],
    )


def default_checklists() -> Checklists:
    return Checklists(
        items=[
            _cl(
                "switch",
                "Remplacement d'un switch",
                [
                    ("Sauvegarde de la configuration actuelle", True),
                    ("Configuration cible chargée et vérifiée", True),
                    ("Étiquetage des câbles et repérage des ports", False),
                    ("Remplacement physique", False),
                    ("Uplinks et trunks opérationnels", True),
                    ("VLAN et ports d'accès vérifiés", False),
                    ("Mise en supervision", False),
                ],
            ),
            _cl(
                "serveur",
                "Migration d'un serveur",
                [
                    ("Sauvegarde vérifiée et restaurable", True),
                    ("Utilisateurs prévenus de l'interruption", False),
                    ("Services arrêtés proprement", False),
                    ("Migration ou bascule effectuée", False),
                    ("Services redémarrés et testés", True),
                    ("DNS et supervision mis à jour", False),
                ],
            ),
            _cl(
                "reip",
                "Re-IP d'un équipement",
                [
                    ("Nouvelle adresse réservée (DHCP/IPAM)", True),
                    ("Enregistrements DNS préparés", False),
                    ("Changement d'adresse effectué", False),
                    ("Accès et flux testés", True),
                    ("Ancienne adresse libérée", False),
                ],
            ),
            _cl(
                "segmentation",
                "Bascule d'une zone (segmentation)",
                [
                    ("Équipements de la zone recensés", True),
                    ("Règles de filtrage de la zone prêtes", True),
                    ("Ports basculés dans le nouveau VLAN", False),
                    ("Flux autorisés testés", True),
                    ("Flux interdits bien bloqués", True),
                ],
            ),
            _cl(
                "recette",
                "Recette et clôture",
                [
                    ("Tests fonctionnels validés par le client", True),
                    ("Supervision au vert", False),
                    ("Documentation et plans mis à jour", False),
                    ("Procès-verbal de recette signé", True),
                ],
            ),
        ]
    )


def _tree(tree: list[tuple[str, list[tuple[str, bool]]]]) -> list[PhaseDef]:
    return [PhaseDef(title=phase, tasks=[TaskDef(title=t, key_point=k) for t, k in tasks]) for phase, tasks in tree]


def default_kinds() -> Kinds:
    return Kinds(
        items=[
            KindDef(
                key=key,
                label=label,
                label_en=kinds.label(key, "en"),
                tree=_tree(kinds.starter_tree(key)),
                tree_en=_tree(kinds.starter_tree(key, "en")),
            )
            for key, label in kinds.LABELS.items()
        ]
    )


class Trash(BaseModel):
    """Corbeille : nombre de jours pendant lesquels une intervention ou une tâche supprimée
    reste restaurable avant d'être effacée pour de bon."""

    days: int = Field(default=30, ge=1, le=365)


class Checks(BaseModel):
    """Vérifications automatiques (ping, port, page web, DNS) lancées depuis les check-lists."""

    enabled: bool = True
    # Les réseaux du plan d'adressage de l'intervention (ancien et nouveau) sont joignables d'office
    project_networks: bool = True
    # Réseaux joignables en plus, pour toutes les interventions (CIDR, IPv4 ou IPv6)
    extra_networks: list[str] = Field(default=[], max_length=200)
    # Vérifications par personne et par minute
    per_minute: int = Field(default=30, ge=1, le=600)
    timeout: float = Field(default=3.0, ge=0.5, le=15)
    # Un réseau du plan d'adressage plus large que ce préfixe ne compte pas pour les vérifications
    # (n'importe qui peut créer une intervention et écrire 10.0.0.0/8 dans son plan pour sonder
    # tout le réseau interne). L'administrateur ajoute lui-même les grands réseaux plus haut.
    min_prefix_v4: int = Field(default=16, ge=8, le=32)
    min_prefix_v6: int = Field(default=48, ge=32, le=128)

    @field_validator("extra_networks")
    @classmethod
    def _cidr(cls, v: list[str]) -> list[str]:
        out = []
        for raw in v:
            raw = raw.strip()
            if not raw:
                continue
            try:
                net = ipaddress.ip_network(raw, strict=False)
            except ValueError as e:
                raise ValueError(f"réseau invalide : {raw}") from e
            if net.prefixlen == 0:
                raise ValueError("un réseau qui couvre tout Internet (/0) n'est pas accepté")
            if str(net) not in out:
                out.append(str(net))
        return out


class MapMove(BaseModel):
    """Carte : comportement par défaut quand on déplace une tâche qui a des sous-tâches.

    « bloc » emporte toute la grappe, « tuile » ne déplace que la tuile saisie. Chaque utilisateur
    peut choisir autrement pour lui-même ; la touche Alt inverse le choix le temps d'un glisser.
    """

    drag: Literal["bloc", "tuile"] = "bloc"
    # Les sous-tâches suivent avec un léger retard élastique et les liens ondulent (effet « pieuvre »)
    animation: bool = True


# Devises proposées pour le module Coûts (codes ISO 4217). Une seule devise par installation.
CURRENCIES = ("EUR", "USD", "GBP", "CHF", "CAD", "XOF", "XAF", "MAD", "TND", "DZD", "JPY", "AUD")


class CostModule(BaseModel):
    """Module Coûts : budget, dépenses et main-d'œuvre prévues et réelles. Désactivé d'origine."""

    enabled: bool = False
    currency: str = "EUR"
    # Taux horaire appliqué aux personnes qui n'ont pas le leur ; vide = leur temps ne coûte rien
    default_rate: float | None = Field(default=None, ge=0, le=100_000)
    # Une tâche terminée sans temps passé saisi compte le temps prévu comme passé
    done_counts_planned: bool = True
    # Qui voit les montants : les chefs de projet (et l'administrateur) ou tous les membres
    visible_to: Literal["chefs", "membres"] = "chefs"
    # Seuil d'alerte : part du budget déjà dépensée à partir de laquelle on prévient (%)
    warn_pct: int = Field(default=90, ge=50, le=100)

    @field_validator("currency")
    @classmethod
    def _currency(cls, v: str) -> str:
        v = v.strip().upper()
        if v not in CURRENCIES:
            raise ValueError("devise non proposée")
        return v


class PortfolioModule(BaseModel):
    """Module Portefeuille : vue d'ensemble de tous les projets et interventions. Désactivé d'origine."""

    enabled: bool = False
    # Fin prévue dans moins de N jours avec moins de la moitié du travail fait : santé « à surveiller »
    horizon_days: int = Field(default=7, ge=1, le=90)


class Modules(BaseModel):
    """Modules facultatifs de gestion de projet. Tant qu'un module est coupé, il n'apparaît nulle part."""

    costs: CostModule = CostModule()
    portfolio: PortfolioModule = PortfolioModule()


class ChangePolicy(BaseModel):
    """Règles des demandes de changement (voir app/changes.py)."""

    # Membres du comité des changements (CAB) : approbateurs par défaut de toutes les interventions.
    # Vide : ce sont les chefs de projet de chaque intervention.
    cab: list[str] = Field(default=[], max_length=50)
    # Nombre d'avis favorables qu'il faut au comité par défaut (les approbateurs désignés, eux, signent tous).
    quorum: int = Field(default=1, ge=1, le=10)
    # Une période de gel bloque la soumission des changements standard et normaux.
    freeze_blocks: bool = True
    # Délai de prévenance d'un changement normal, en jours (0 = aucun).
    lead_days: int = Field(default=0, ge=0, le=60)
    # Le jour J ne démarre pas tant que l'intervention n'a pas de changement approuvé.
    gate_dayj: bool = False

    @field_validator("cab")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for raw in v:
            raw = str(raw).strip().lower()
            if not re.fullmatch(r"[0-9a-f-]{36}", raw):
                raise ValueError("identifiant de compte invalide")
            if raw not in out:
                out.append(raw)
        return out


class AccountSecurity(BaseModel):
    """Politique des comptes, réglée par l'administrateur dans l'écran Sécurité.

    Les seuils anti force brute et la durée des sessions restent dans api.env : ce sont des
    réglages de serveur. Ici, ce qu'un administrateur doit pouvoir ajuster sans se connecter
    au système.
    """

    # Longueur minimale des mots de passe locaux (12 au moins, recommandation ANSSI et NIST)
    min_length: int = Field(default=12, ge=12, le=128)
    # Contrôle en ligne auprès de Have I Been Pwned (k-anonymat), en plus de la liste hors ligne
    hibp_online: bool = False
    # Mots refusés dans les mots de passe : nom de la société, des sites, du produit…
    banned_words: list[str] = Field(default=[], max_length=50)
    # Double authentification imposée à la prochaine connexion
    mfa_admins: bool = False
    mfa_everyone: bool = False
    # Prévenir la personne (cloche, et mail si elle le reçoit) quand son compte se connecte
    # depuis une adresse IP jamais vue pour lui ces 90 derniers jours
    alert_new_ip: bool = True
    # Annuaire des comptes (/api/users) : « all » = tout le monde voit tout le monde ;
    # « shared » = on ne voit que les personnes avec qui on partage une intervention ou une
    # équipe (les administrateurs et les chefs de projet voient toujours tout l'annuaire).
    directory_scope: Literal["all", "shared"] = "all"
    # Vol de cookie : session liée à l'adresse IP (réseau /24 ou /64, ou adresse exacte) et/ou au
    # navigateur. Un cookie rejoué ailleurs est refusé et la session fermée.
    session_bind_ip: Literal["off", "network", "exact"] = "off"
    session_bind_agent: bool = True
    # Jeton de session renouvelé en cours de route (minutes, 0 = jamais) : un cookie copié
    # cesse de servir peu après, même si la session continue pour son propriétaire.
    session_rotate_minutes: int = Field(default=15, ge=0, le=720)
    # Clés d'accès (passkeys, WebAuthn) : connexion sans mot de passe, résistante à l'hameçonnage
    passkeys: bool = True
    # Imposer une clé d'accès aux administrateurs : sans clé enregistrée, un administrateur ne
    # peut plus se connecter par mot de passe (garder le brise-glace root en secours).
    passkey_admins_only: bool = False

    @field_validator("banned_words")
    @classmethod
    def _words(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for w in v:
            w = w.strip().lower()
            if len(w) > 60:
                raise ValueError("60 caractères au plus par mot interdit")
            if len(w) >= 4 and w not in out:
                out.append(w)
        return out


def _env_lockout(field: str) -> int:
    from .config import get_settings

    return int(getattr(get_settings(), field))


class Lockout(BaseModel):
    """Verrouillage des comptes après des échecs de connexion, réglé dans l'écran Sécurité.

    Les valeurs d'origine sont celles d'api.env (MM_LOGIN_*), pour qu'une installation
    qui les avait déjà ajustées garde le même comportement tant que personne n'y touche ici.
    """

    # Échecs tolérés avant le premier blocage d'un identifiant
    max_failures: int = Field(default_factory=lambda: _env_lockout("login_max_failures"), ge=3, le=50)
    # Durée du premier blocage, en minutes
    lock_minutes: int = Field(default_factory=lambda: _env_lockout("login_lock_minutes"), ge=1, le=1440)
    # Durée doublée à chaque nouvelle série d'échecs, sans dépasser max_minutes
    progressive: bool = True
    max_minutes: int = Field(default_factory=lambda: _env_lockout("login_lock_max_minutes"), ge=1, le=7 * 1440)
    # Verrouillage qui ne se lève que par un administrateur, après ce nombre de séries (0 = jamais)
    permanent_after: int = Field(default=0, ge=0, le=20)
    # Blocage par adresse IP, tous identifiants confondus
    ip_max_failures: int = Field(default_factory=lambda: _env_lockout("login_ip_max_failures"), ge=5, le=1000)
    ip_window_minutes: int = Field(default_factory=lambda: _env_lockout("login_ip_window_minutes"), ge=1, le=1440)
    ip_lock_minutes: int = Field(default_factory=lambda: _env_lockout("login_ip_lock_minutes"), ge=1, le=7 * 1440)
    # Prévenir les administrateurs (cloche, mail, Teams selon leurs préférences) à chaque verrouillage
    notify_admins: bool = True

    @model_validator(mode="after")
    def _coherent(self):
        if self.max_minutes < self.lock_minutes:
            self.max_minutes = self.lock_minutes
        return self


class Syslog(BaseModel):
    """Envoi des journaux vers un serveur syslog ou un SIEM."""

    enabled: bool = False
    host: str = Field(default="", max_length=253)
    port: int = Field(default=514, ge=1, le=65535)
    protocol: Literal["udp", "tcp", "tls"] = "udp"
    # rfc5424 (syslog moderne), cef (ArcSight, QRadar, Sentinel…), json (Elastic, Graylog, Splunk HEC via relais)
    format: Literal["rfc5424", "cef", "json"] = "rfc5424"
    # local0 par défaut ; 4 = auth, 10 = authpriv, 16 à 23 = local0 à local7
    facility: int = Field(default=16, ge=0, le=23)
    sources: list[Literal["audit", "logins", "errors"]] = ["audit", "logins", "errors"]
    # Autorité qui a signé le certificat du collecteur (PEM), pour TLS ; vide = autorités du système
    ca_pem: str = Field(default="", max_length=20_000)

    @field_validator("host")
    @classmethod
    def _host(cls, v: str) -> str:
        v = v.strip()
        if v and not re.fullmatch(r"[A-Za-z0-9.:\-\[\]]+", v):
            raise ValueError("nom ou adresse du serveur invalide")
        return v.strip("[]")

    @model_validator(mode="after")
    def _complete(self):
        if self.enabled and not self.host:
            raise ValueError("indiquez le serveur syslog")
        return self


class Logs(BaseModel):
    """Conservation des journaux et envoi vers un syslog / SIEM."""

    # Journal d'audit : effacé par la sauvegarde nocturne (le compte de l'application ne peut
    # pas effacer ce journal). 0 = garder tout.
    audit_days: int = Field(default=0, ge=0, le=3650)
    # Tentatives de connexion : 8 jours au moins, le verrouillage regarde les 7 derniers jours
    logins_days: int = Field(default=90, ge=8, le=3650)
    # Erreurs du serveur
    errors_days: int = Field(default=30, ge=1, le=3650)
    syslog: Syslog = Syslog()


SECTIONS = {
    "branding": Branding,
    "statuses": Statuses,
    "kinds": Kinds,
    "checklists": Checklists,
    "theme": Theme,
    "colors": Colors,
    "trash": Trash,
    "checks": Checks,
    "map": MapMove,
    "exports": ExportThemes,
    "modules": Modules,
    "changes": ChangePolicy,
    "account_security": AccountSecurity,
    "lockout": Lockout,
    "logs": Logs,
}
# Rubriques de sécurité : enregistrées par leurs propres routes, avec ressaisie du mot de passe,
# jamais par la route générale de la personnalisation.
GUARDED = {"account_security", "lockout", "logs"}
DEFAULTS = {"kinds": default_kinds, "checklists": default_checklists}


async def load(db: AsyncSession, section: str):
    row = await db.get(AppSetting, section)
    if row is None and section == "theme":
        # Avant la rubrique « thème », la couleur principale était rangée dans l'identité : on la reprend.
        return Theme(accent=(await load(db, "branding")).accent)
    if row is None:
        return DEFAULTS.get(section, SECTIONS[section])()
    value = SECTIONS[section].model_validate(row.value)
    if section == "kinds":
        keys = {k.key for k in value.items}
        value.items += [d for d in default_kinds().items if d.key not in keys and d.key not in value.known]
    _fill_english(value)
    return value


def _fill_english(value: BaseModel) -> None:
    """Réglages enregistrés avant l'arrivée de l'anglais : un libellé resté à sa valeur d'origine
    reçoit sa traduction d'origine. Un libellé modifié garde ce que l'administrateur a saisi."""
    if isinstance(value, Statuses):
        for style in (value.a_faire, value.en_cours, value.termine, value.bloque):
            if style.label_en is None and style.label in kinds.EN:
                style.label_en = kinds.en(style.label)
    elif isinstance(value, Kinds):
        origin = {d.key: d for d in default_kinds().items}
        for k in value.items:
            d = origin.get(k.key)
            if d is None:
                continue
            if k.label_en is None and k.label == d.label:
                k.label_en = d.label_en
            if not k.tree_en and k.tree == d.tree:
                k.tree_en = d.tree_en
    elif isinstance(value, Checklists):
        origin = {d.key: d for d in default_checklists().items}
        for c in value.items:
            d = origin.get(c.key)
            if d is None:
                continue
            if c.label_en is None and c.label == d.label:
                c.label_en = d.label_en
            if not c.items_en and c.items == d.items:
                c.items_en = d.items_en


async def save(db: AsyncSession, section: str, value: BaseModel) -> None:
    row = await db.get(AppSetting, section)
    if isinstance(value, Kinds):
        value = value.model_copy(update={"known": list(kinds.LABELS)})
    data = value.model_dump(mode="json")
    if row is None:
        db.add(AppSetting(key=section, value=data, updated_at=datetime.now(UTC)))
    else:
        row.value, row.updated_at = data, datetime.now(UTC)


async def reset(db: AsyncSession, section: str) -> None:
    await db.execute(delete(AppSetting).where(AppSetting.key == section))


async def customized(db: AsyncSession) -> set[str]:
    return set((await db.execute(select(AppSetting.key))).scalars().all())


async def kind_tree(db: AsyncSession, key: str, lang: str = "fr") -> list[tuple[str, list[tuple[str, bool]]]] | None:
    """Carte de départ du type demandé, dans la langue demandée, ou None s'il n'existe pas."""
    for k in (await load(db, "kinds")).items:
        if k.key == key:
            return [(p.title, [(t.title, t.key_point) for t in p.tasks]) for p in k.tree_for(lang)]
    return None
