"""Présentation retenue pour un export : thème de la Personnalisation, thème ajusté ou modèle PowerPoint."""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from .. import custom
from ..models import ExportTemplate
from .templates import TemplateUse, look_for
from .themes import ExportTheme, Look, resolve

PREFIX = "modele:"


@dataclass
class Choice:
    theme: ExportTheme
    template: TemplateUse | None
    look: Look
    label: str  # pour le journal : clé du thème, « ajusté » ou « modele:<nom> »


async def template_use(db: AsyncSession, template_id: uuid.UUID | str | None) -> TemplateUse | None:
    if not template_id:
        return None
    try:
        tid = template_id if isinstance(template_id, uuid.UUID) else uuid.UUID(str(template_id))
    except ValueError:
        return None
    t = await db.get(ExportTemplate, tid)
    if t is None:
        return None
    return TemplateUse(
        name=t.name,
        content=t.content,
        info=t.info or {},
        cover_layout=t.cover_layout,
        content_layout=t.content_layout,
        panel=t.panel,
    )


async def resolve_choice(
    db: AsyncSession,
    *,
    theme: str | None = None,
    template: uuid.UUID | str | None = None,
    custom_theme: ExportTheme | None = None,
) -> Choice:
    """Ordre : modèle demandé, thème ajusté, thème demandé, puis le défaut (thème ou modèle).

    Une clé de thème « modele:<id> » vaut une demande de modèle. Un modèle supprimé entre-temps
    retombe sur le thème par défaut.
    """
    themes = await custom.load(db, "exports")
    app_accent = (await custom.load(db, "theme")).accent
    if theme and theme.startswith(PREFIX):
        template, theme = theme[len(PREFIX) :], None
    if template is None and custom_theme is None and theme is None and themes.default.startswith(PREFIX):
        template = themes.default[len(PREFIX) :]
    use = await template_use(db, template)
    if use is not None:
        base = themes.pick(None)
        return Choice(base, use, look_for(use, app_accent), f"modele:{use.name}")
    if custom_theme is not None:
        return Choice(custom_theme, None, resolve(custom_theme, app_accent), "ajusté")
    picked = themes.pick(theme)
    return Choice(picked, None, resolve(picked, app_accent), picked.key)
