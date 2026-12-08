"""Thèmes de présentation des fichiers exportés (PowerPoint, PDF, Excel, rapport).

Un thème décrit le fond (uni, dégradé, bandeau, diagonale ou classique blanc), les deux couleurs
qui le composent, la couleur d'accent (titres, en-têtes de tableaux, barres) et la police.
L'administrateur en gère la liste dans la Personnalisation et en désigne un par défaut ; chacun
choisit ensuite le sien au moment d'exporter, et peut l'ajuster pour un seul export.

Lisibilité : la couleur du texte posé sur le fond est calculée pour garder un contraste d'au
moins 4,5:1 sur toutes les couleurs du fond. Une couleur de texte imposée qui n'y arrive pas est
remplacée. Tableaux et graphiques sont posés sur un « fond du contenu » qui reste clair, pour
rester lisibles et imprimables quel que soit le fond choisi.
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

HEX = r"^#[0-9a-fA-F]{6}$"
KEY = r"^[a-z0-9][a-z0-9-]{0,39}$"

Style = Literal["classique", "uni", "degrade", "bandeau", "diagonale"]
Direction = Literal["horizontal", "vertical", "diagonal"]
Band = Literal["haut", "gauche", "bas"]
Scope = Literal["tout", "couverture"]
Font = Literal["calibri", "arial", "segoe", "verdana", "trebuchet", "georgia"]

# Police par format : nom Office (PowerPoint, Excel) et pile CSS (PDF, avec des polices libres en secours).
FONTS: dict[str, tuple[str, str]] = {
    "calibri": ("Calibri", '"Inter", "Carlito", "DejaVu Sans", "Liberation Sans", Arial, sans-serif'),
    "arial": ("Arial", '"Liberation Sans", Arial, "DejaVu Sans", sans-serif'),
    "segoe": ("Segoe UI", '"Segoe UI", "Inter", "DejaVu Sans", sans-serif'),
    "verdana": ("Verdana", 'Verdana, "DejaVu Sans", sans-serif'),
    "trebuchet": ("Trebuchet MS", '"Trebuchet MS", "DejaVu Sans", sans-serif'),
    "georgia": ("Georgia", 'Georgia, "DejaVu Serif", "Liberation Serif", serif'),
}

INK = "#1f2933"
WHITE = "#ffffff"
DARK = "#111827"
MIN_CONTRAST = 4.5
# Fond du contenu : au moins cette luminance, pour que tableaux, graphiques et impression restent lisibles.
MIN_SURFACE_LUM = 0.6


class ExportTheme(BaseModel):
    key: str = Field(pattern=KEY)
    name: str = Field(min_length=1, max_length=60)
    style: Style = "classique"
    # Couleur 1 : le fond (uni), le départ du dégradé, le fond derrière le bandeau ou la diagonale
    background: str = Field(default="#ffffff", pattern=HEX)
    # Couleur 2 : l'arrivée du dégradé, le bandeau, la partie en diagonale
    background2: str = Field(default="#1e3a8a", pattern=HEX)
    direction: Direction = "diagonal"
    band: Band = "gauche"
    # Accent : titres, filets, en-têtes de tableaux, barres. Vide = couleur principale de l'application.
    accent: str | None = Field(default=None, pattern=HEX)
    # Fond sous les tableaux et graphiques (reste clair)
    surface: str = Field(default="#ffffff", pattern=HEX)
    # Texte posé sur le fond. Vide = automatique (blanc ou presque noir, le plus lisible).
    text: str | None = Field(default=None, pattern=HEX)
    # Le fond sur toutes les pages, ou seulement sur la couverture (les autres restent blanches)
    scope: Scope = "tout"
    font: Font = "calibri"

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("le thème doit avoir un nom")
        return v

    @model_validator(mode="after")
    def _lower(self) -> "ExportTheme":
        self.background = self.background.lower()
        self.background2 = self.background2.lower()
        self.surface = self.surface.lower()
        self.accent = self.accent.lower() if self.accent else None
        self.text = self.text.lower() if self.text else None
        if lum(self.surface) < MIN_SURFACE_LUM:
            raise ValueError(
                "le fond du contenu doit rester clair : tableaux et graphiques y sont posés "
                "et doivent rester lisibles une fois imprimés"
            )
        return self


def presets() -> list[ExportTheme]:
    """Thèmes livrés d'origine. Le premier reproduit la présentation d'avant les thèmes."""
    return [
        ExportTheme(key="classique", name="Classique", style="classique"),
        ExportTheme(key="nuit", name="Nuit", style="uni", background="#0f172a", accent="#0284c7"),
        ExportTheme(
            key="ocean",
            name="Océan",
            style="degrade",
            background="#0c4a6e",
            background2="#0e7490",
            direction="diagonal",
            accent="#0e7490",
        ),
        ExportTheme(
            key="ardoise",
            name="Bandeau ardoise",
            style="bandeau",
            background="#f8fafc",
            background2="#334155",
            band="gauche",
            accent="#334155",
        ),
        ExportTheme(
            key="corail",
            name="Diagonale corail",
            style="diagonale",
            background="#fff7ed",
            background2="#ea580c",
            accent="#c2410c",
            font="trebuchet",
        ),
        ExportTheme(
            key="sobre",
            name="Sobre",
            style="uni",
            background="#f3f4f6",
            accent="#374151",
            scope="couverture",
            font="arial",
        ),
    ]


class ExportThemes(BaseModel):
    """Rubrique « exports » de la Personnalisation."""

    items: list[ExportTheme] = Field(default_factory=presets, min_length=1, max_length=30)
    default: str = Field(default="classique", max_length=60)
    # Chacun peut ajuster les couleurs le temps d'un export (sans rien enregistrer)
    allow_custom: bool = True

    @model_validator(mode="after")
    def _check(self) -> "ExportThemes":
        keys = [t.key for t in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("deux thèmes d'export ont la même clé")
        # Le défaut peut aussi être un modèle PowerPoint importé : « modele:<identifiant> »
        if self.default not in keys and not re.fullmatch(r"modele:[0-9a-f-]{36}", self.default):
            self.default = keys[0]
        return self

    def pick(self, key: str | None) -> ExportTheme:
        for t in self.items:
            if t.key == key:
                return t
        return next((t for t in self.items if t.key == self.default), self.items[0])


# --- Couleurs --------------------------------------------------------------------------------


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def lum(color: str) -> float:
    def ch(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def mix(color: str, other: str, ratio: float) -> str:
    a, b = _rgb(color), _rgb(other)
    return "#" + "".join(f"{round(x * (1 - ratio) + y * ratio):02x}" for x, y in zip(a, b, strict=True))


def readable_on(backgrounds: list[str], wanted: str | None = None) -> str:
    """Couleur de texte lisible sur toutes ces couleurs de fond.

    La couleur demandée est gardée si elle atteint 4,5:1 partout ; sinon blanc ou presque noir,
    celui dont le plus mauvais contraste est le meilleur.
    """
    if wanted and min(contrast(wanted, b) for b in backgrounds) >= MIN_CONTRAST:
        return wanted
    # Noir pur en dernier recours : sur un gris moyen, ni blanc ni presque noir n'atteignent 4,5:1
    return max((WHITE, DARK, "#000000"), key=lambda c: min(contrast(c, b) for b in backgrounds))


def ink_on(color: str, background: str = WHITE) -> str:
    """Couleur assombrie (ou éclaircie) jusqu'à être lisible sur ce fond (4,5:1)."""
    target = DARK if lum(background) > 0.18 else WHITE
    ink = color
    for _ in range(24):
        if contrast(ink, background) >= MIN_CONTRAST:
            return ink
        ink = mix(ink, target, 0.12)
    return target


def soft_text(text: str, backgrounds: list[str]) -> str:
    """Texte secondaire : un peu fondu dans le fond, sans passer sous 4,5:1."""
    avg = backgrounds[0] if len(backgrounds) == 1 else mix(backgrounds[0], backgrounds[-1], 0.5)
    for ratio in (0.3, 0.2, 0.1):
        c = mix(text, avg, ratio)
        if min(contrast(c, b) for b in backgrounds) >= MIN_CONTRAST:
            return c
    return text


@dataclass
class Look:
    """Thème résolu : toutes les couleurs dont les générateurs ont besoin, contrastes vérifiés."""

    theme: ExportTheme
    style: str
    bg: str  # couleur 1
    bg2: str  # couleur 2
    accent: str
    accent_ink: str  # accent lisible sur le fond du contenu (titres)
    head: str  # en-têtes de tableaux
    on_head: str
    soft: str  # tuiles, lignes de phase
    surface: str
    ink: str  # texte du contenu
    muted: str  # texte secondaire du contenu
    text: str  # texte sur le fond
    text_muted: str
    text_forced: bool  # la couleur de texte demandée a été remplacée (contraste insuffisant)
    font: str  # nom Office
    font_css: str
    all_pages: bool  # fond sur toutes les pages (sinon couverture seulement)

    @property
    def plain(self) -> bool:
        """Pages intérieures sur fond blanc avec un filet d'accent (présentation classique)."""
        return self.style == "classique" or not self.all_pages

    def cover_colors(self) -> list[str]:
        """Couleurs de fond sur lesquelles le texte de couverture est posé."""
        if self.style == "classique":
            return [self.accent]
        if self.style in ("uni", "bandeau", "diagonale"):
            return [self.bg]
        return [self.bg, mix(self.bg, self.bg2, 0.5), self.bg2]

    def css_background(self, for_cover: bool = False) -> str:
        """Fond CSS (PDF) : couleur, dégradé ou deux zones nettes."""
        a, b = self.bg, self.bg2
        if self.style == "classique":
            return self.accent if for_cover else WHITE
        if self.style == "uni":
            return a
        if self.style == "degrade":
            angle = {"horizontal": "90deg", "vertical": "180deg", "diagonal": "135deg"}[self.theme.direction]
            return f"linear-gradient({angle}, {a}, {b})"
        if self.style == "bandeau":
            side = {"haut": "180deg", "gauche": "90deg", "bas": "0deg"}[self.theme.band]
            size = "5pt" if self.theme.band != "gauche" else "10pt"
            return f"linear-gradient({side}, {b} 0, {b} {size}, {a} {size}, {a} 100%)"
        # diagonale : le bout droit dans la couleur 2, loin du titre
        return f"linear-gradient(110deg, {a} 0, {a} 80%, {b} 80%, {b} 100%)"

    def css_page(self) -> str:
        """Fond d'une page PDF entière : bandeau fin et diagonale dans un coin, loin du texte."""
        a, b = self.bg, self.bg2
        if self.style == "bandeau":
            side = {"haut": "180deg", "gauche": "90deg", "bas": "0deg"}[self.theme.band]
            return f"linear-gradient({side}, {b} 0, {b} 6mm, {a} 6mm, {a} 100%)"
        if self.style == "diagonale":
            return f"linear-gradient(180deg, {b} 0, {b} 5mm, {a} 5mm, {a} 100%)"
        return self.css_background()

    def css_sheet(self) -> str:
        """Règles ajoutées quand le fond couvre toutes les pages : contenu sur un panneau clair."""
        if self.plain:
            return ""
        return (
            # Marges réduites : le panneau reprend en marge intérieure ce qu'il gagne sur les bords
            f"@page {{ background: {self.css_page()}; margin-left: 7mm; margin-right: 7mm; }}\n"
            f"section, .sheet {{ background: {self.surface}; border-radius: 8pt; padding: 10pt 12pt;"
            " box-decoration-break: clone; }\n"
            ".facts { table-layout: fixed; }\n"
        )


def resolve(theme: ExportTheme, app_accent: str) -> Look:
    accent = theme.accent or app_accent or "#2563eb"
    surface = theme.surface
    ink = INK if contrast(INK, surface) >= MIN_CONTRAST else DARK
    muted = soft_text(ink, [surface])
    head = mix(accent, "#000000", 0.2)
    on_head = readable_on([head])
    probe = Look(
        theme=theme,
        style=theme.style,
        bg=theme.background,
        bg2=theme.background2,
        accent=accent,
        accent_ink=ink_on(accent, surface),
        head=head,
        on_head=on_head,
        soft=mix(accent, surface, 0.9),
        surface=surface,
        ink=ink,
        muted=muted,
        text=WHITE,
        text_muted=WHITE,
        text_forced=False,
        font=FONTS[theme.font][0],
        font_css=FONTS[theme.font][1],
        all_pages=theme.scope == "tout",
    )
    backs = probe.cover_colors()
    text = readable_on(backs, theme.text)
    probe.text = text
    probe.text_forced = bool(theme.text) and text != theme.text
    probe.text_muted = soft_text(text, backs)
    return probe


def check_contrast(look: Look) -> dict[str, float]:
    """Contrastes mesurés (pour les tests et l'aperçu)."""
    backs = look.cover_colors()
    return {
        "text": round(min(contrast(look.text, b) for b in backs), 2),
        "text_muted": round(min(contrast(look.text_muted, b) for b in backs), 2),
        "ink": round(contrast(look.ink, look.surface), 2),
        "muted": round(contrast(look.muted, look.surface), 2),
        "head": round(contrast(look.on_head, look.head), 2),
        "accent_ink": round(contrast(look.accent_ink, look.surface), 2),
    }
