"""Classeur de pilotage (.xlsx) : tâches en tableau Excel, synthèses croisées, graphiques.

Construit avec XlsxWriter, qui sait écrire une formule avec sa valeur déjà calculée : le
classeur s'affiche juste partout (aperçu de messagerie, visionneuse en ligne), et Excel ou
LibreOffice recalculent quand on modifie la feuille « Tâches ».

Feuilles :
- Synthèse : indicateurs, répartition par statut, avancement par phase, charge par intervenant ;
- Tâches : un tableau Excel nommé « Taches » (filtres, tris, niveaux de plan, mise en forme
  conditionnelle par statut, priorité, avancement et retard) avec les colonnes de la vue ;
- Par phase, Par intervenant, Par équipe, Statut × priorité : tableaux croisés en formules ;
- Croisé dynamique : un vrai tableau croisé dynamique, recalculé à l'ouverture ;
- Retards et alertes, Planning (diagramme de Gantt), Charge (heures par jour), Risques, Check-lists.
"""

import io
from datetime import datetime
from typing import Any

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from .data import BOOK_COLUMNS, PRIORITIES, PRIORITY_COLORS, RISK_COLORS, STATUSES, Dataset, Row, cell_value
from .pivot import add_pivot
from .themes import Look, presets, resolve

# Nature de chaque colonne : format et largeur.
KIND = {
    "n": ("int", 6),
    "wbs": ("text", 9),
    "title": ("title", 44),
    "kind": ("text", 10),
    "phase": ("text", 24),
    "parent": ("text", 24),
    "status": ("status", 13),
    "pct": ("pct", 12),
    "priority": ("prio", 18),
    "key": ("text", 9),
    "assignees": ("text", 26),
    "lead": ("text", 18),
    "teams": ("text", 20),
    "start": ("dt", 16),
    "end": ("dt", 16),
    "duration": ("hours", 11),
    "elapsed": ("hours", 11),
    "actual_start": ("dt", 16),
    "actual_end": ("dt", 16),
    "due": ("dt", 16),
    "late_days": ("days", 10),
    "checklist": ("text", 11),
    "blocking": ("int", 11),
    "slack": ("hours", 10),
    "critical": ("text", 9),
    "acceptance": ("text", 22),
    "no_return": ("text", 10),
    "weight": ("int", 8),
    "color": ("color", 11),
    "description": ("wrap", 50),
    "leaf": ("int", 7),
}

INK = "#1f2933"
MUTED = "#6b7280"
GRID = "#e5e7eb"


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _lum(color: str) -> float:
    def ch(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex(color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def mix(color: str, other: str, ratio: float) -> str:
    a, b = _hex(color), _hex(other)
    return "#" + "".join(f"{round(x * (1 - ratio) + y * ratio):02x}" for x, y in zip(a, b, strict=True))


def on(color: str) -> str:
    return "#ffffff" if _lum(color) < 0.4 else "#111827"


def safe_color(color: str | None, fallback: str = "#2563eb") -> str:
    c = (color or "").strip()
    if len(c) in (4, 7) and c.startswith("#") and all(x in "0123456789abcdefABCDEF" for x in c[1:]):
        return c if len(c) == 7 else "#" + "".join(x * 2 for x in c[1:])
    return fallback


class Formats:
    """Formats créés à la demande (XlsxWriter en limite le nombre)."""

    def __init__(self, wb: xlsxwriter.Workbook, accent: str, font: str = "Calibri"):
        self.wb = wb
        self.accent = accent
        self.font = font
        self.look: Look | None = None
        self.cache: dict[tuple, Any] = {}

    def __call__(self, **props: Any):
        key = tuple(sorted(props.items()))
        if key not in self.cache:
            base = {"font_name": self.font, "font_size": 10, "font_color": INK, "valign": "vcenter"}
            self.cache[key] = self.wb.add_format(base | props)
        return self.cache[key]


def _structured(col: str) -> str:
    # Dans une référence structurée, ' [ ] # doivent être précédés d'une apostrophe.
    for ch in "'[]#":
        col = col.replace(ch, "'" + ch)
    return col


def build(ds: Dataset) -> bytes:
    out = io.BytesIO()
    # strings_to_formulas à False : un titre de tâche « =HYPERLINK(...) » ou « =cmd|'/C calc'!A0 » reste
    # du texte (injection de formule). Les formules du classeur passent par write_formula, explicitement.
    wb = xlsxwriter.Workbook(
        out,
        {
            "in_memory": True,
            "default_date_format": "dd/mm/yyyy hh:mm",
            "strings_to_formulas": False,
            "strings_to_urls": False,
        },
    )
    p = ds.project
    wb.set_properties(
        {
            "title": f"{p.code} · {p.title}",
            "subject": ds.t("book_title"),
            "author": ds.app_name,
            "company": "LAB-INF0",
            "comments": ds.t("copyright"),
            "created": ds.now.replace(tzinfo=None),
        }
    )
    wb.set_calc_mode("auto")
    look = ds.look or resolve(presets()[0], safe_color(ds.accent))
    accent = safe_color(look.accent)
    F = Formats(wb, accent, look.font)
    F.look = look
    t = ds.t

    # Feuilles dans l'ordre de lecture ; la synthèse est remplie en dernier (elle lit les autres).
    ws_sum = wb.add_worksheet(t("s_summary")[:31])
    ws_tasks = wb.add_worksheet(t("s_tasks")[:31])
    table = _tasks(wb, ws_tasks, ds, F)
    ws_phase = wb.add_worksheet(t("s_phase")[:31])
    ws_person = wb.add_worksheet(t("s_person")[:31])
    ws_team = wb.add_worksheet(t("s_team")[:31])
    ws_cross = wb.add_worksheet(t("s_cross")[:31])
    phase_ref = _group_sheet(wb, ws_phase, ds, F, table, ds.by_phase, "phase", t("t_phase"), "eq")
    person_ref = _group_sheet(wb, ws_person, ds, F, table, ds.by_person, "assignees", t("t_person"), "list")
    _group_sheet(wb, ws_team, ds, F, table, ds.by_team, "teams", t("t_team"), "list")
    status_ref = _cross_sheet(wb, ws_cross, ds, F, table)
    pivot_sheet = t("pivot")[:31]
    ws_pivot = wb.add_worksheet(pivot_sheet)
    ws_pivot.write(0, 0, t("pivot_name"), F(bold=True, font_size=14, font_color=mix(F.accent, "#000000", 0.2)))
    ws_pivot.write(1, 0, t("about_3"), F(font_color=MUTED, italic=True))
    ws_pivot.set_column(0, 0, 34)
    _alerts_sheet(wb, wb.add_worksheet(t("s_late")[:31]), ds, F)
    _gantt_sheet(wb, wb.add_worksheet(t("s_gantt")[:31]), ds, F)
    _load_sheet(wb, wb.add_worksheet(t("s_load")[:31]), ds, F)
    _risks_sheet(wb, wb.add_worksheet(t("s_risks")[:31]), ds, F)
    if ds.costs:
        _costs_sheet(wb, wb.add_worksheet(t("s_costs")[:31]), ds, F)
    _checklists_sheet(wb, wb.add_worksheet(t("s_checklists")[:31]), ds, F)
    _acceptance_sheet(wb, wb.add_worksheet(t("s_acceptance")[:31]), ds, F)
    _summary(wb, ws_sum, ds, F, phase_ref, person_ref, status_ref)
    for sheet in wb.worksheets():
        sheet.set_tab_color(accent)
    ws_sum.activate()
    wb.close()
    data = out.getvalue()
    return add_pivot(data, ds, table, pivot_sheet)


# --- Feuille Tâches ------------------------------------------------------------------------


def _tasks(wb, ws, ds: Dataset, F: Formats) -> dict[str, Any]:
    """Tableau « Taches ». Renvoie le nom des colonnes utiles aux formules des synthèses."""
    t = ds.t
    cols = list(ds.columns)
    helpers = [c for c in (*BOOK_COLUMNS, "leaf") if c not in cols]
    all_cols = cols + helpers
    labels = {c: t(f"c_{c}") if c != "leaf" else ("Feuille" if ds.lang == "fr" else "Leaf") for c in all_cols}

    accent = F.accent
    head = F(
        bold=True,
        font_color="#ffffff",
        bg_color=mix(accent, "#000000", 0.15),
        text_wrap=True,
        border=1,
        border_color=mix(accent, "#000000", 0.25),
    )
    ws.set_row(0, 30)
    ws.freeze_panes(1, cols.index("title") + 1 if "title" in cols else 1)
    ws.hide_gridlines(2)

    in_tree_order = not ds.filtered or all(a.n < b.n for a, b in zip(ds.rows, ds.rows[1:], strict=False))
    if in_tree_order:
        ws.outline_settings(True, False, True, False)

    def fmt_for(c: str, r: Row):
        kind = KIND.get(c, ("text", 12))[0]
        bold = r.kind == "phase" or not r.leaf
        base: dict[str, Any] = {"bold": bold} if bold else {}
        if r.kind == "phase":
            base["bg_color"] = mix(accent, "#ffffff", 0.88)
        match kind:
            case "title":
                if r.color:
                    # Bande à gauche de la couleur de repérage, fond légèrement teinté si elle est propre
                    # à la tâche (une couleur héritée du parent ne fait que la bande).
                    c = safe_color(r.color)
                    base |= {"left": 5, "left_color": c}
                    if r.own_color:
                        base["bg_color"] = mix(c, "#ffffff", 0.82)
                return F(**base, indent=min(r.depth, 10))
            case "color":
                if r.color:
                    c = safe_color(r.color)
                    return F(**(base | {"bg_color": c, "font_color": on(c), "align": "center"}))
                return F(**base)
            case "dt":
                return F(**base, num_format="dd/mm/yyyy hh:mm", align="left")
            case "pct":
                return F(**base, num_format="0%")
            case "hours" | "days":
                return F(**base, num_format="0.0")
            case "int":
                return F(**base, num_format="0", align="center")
            case "wrap":
                return F(**base, text_wrap=True, valign="top")
        return F(**base)

    for j, c in enumerate(all_cols):
        width = KIND.get(c, ("text", 12))[1]
        opts = {"hidden": True, "level": 1} if c in helpers else {}
        ws.set_column(j, j, width, None, opts)
    for i, r in enumerate(ds.rows, start=1):
        for j, c in enumerate(all_cols):
            v = 1 if (c == "leaf" and r.leaf and r.kind != "phase") else 0 if c == "leaf" else cell_value(ds, r, c)
            if c == "phase" and not v:
                v = t("t_none_phase")
            f = fmt_for(c, r)
            if v is None or v == "":
                ws.write_blank(i, j, None, f)
            elif isinstance(v, datetime):
                ws.write_datetime(i, j, v, f)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                ws.write_number(i, j, v, f)
            else:
                ws.write_string(i, j, str(v), f)
        if in_tree_order and r.depth:
            ws.set_row(i, None, None, {"level": min(r.depth, 7)})

    last = max(len(ds.rows), 1)
    ws.add_table(
        0,
        0,
        last,
        len(all_cols) - 1,
        {
            "name": "Taches",
            "style": "Table Style Light 1",
            "columns": [{"header": labels[c], "header_format": head} for c in all_cols],
            "autofilter": True,
        },
    )
    # Mise en forme conditionnelle : statut, priorité, avancement, retard, échéance dépassée.
    rng = lambda c: f"{xl_col_to_name(all_cols.index(c))}2:{xl_col_to_name(all_cols.index(c))}{last + 1}"  # noqa: E731
    if "status" in cols:
        for s in STATUSES:
            color = safe_color(ds.status_color(s), MUTED)
            ws.conditional_format(
                rng("status"),
                {
                    "type": "cell",
                    "criteria": "==",
                    "value": _lit(ds.status_label(s)),
                    "format": F(bg_color=color, font_color=on(color), bold=True, align="center"),
                },
            )
    if "priority" in cols:
        for pr in PRIORITIES:
            color = PRIORITY_COLORS[pr]
            ws.conditional_format(
                rng("priority"),
                {
                    "type": "cell",
                    "criteria": "==",
                    "value": _lit(ds.priority_label(pr)),
                    "format": F(
                        bg_color=mix(color, "#ffffff", 0.82), font_color=mix(color, "#000000", 0.25), bold=True
                    ),
                },
            )
    if "pct" in cols:
        ws.conditional_format(
            rng("pct"),
            {
                "type": "data_bar",
                "bar_color": accent,
                "bar_solid": True,
                "min_type": "num",
                "min_value": 0,
                "max_type": "num",
                "max_value": 1,
                "bar_border_color": accent,
            },
        )
    if "late_days" in all_cols:
        ws.conditional_format(
            rng("late_days"),
            {"type": "cell", "criteria": ">", "value": 0, "format": F(font_color="#b91c1c", bold=True)},
        )
        if "due" in cols:
            late_col = xl_col_to_name(all_cols.index("late_days"))
            ws.conditional_format(
                rng("due"),
                {
                    "type": "formula",
                    "criteria": f"=${late_col}2>0",
                    "format": F(font_color="#b91c1c", bold=True, bg_color="#fee2e2"),
                },
            )
    if "critical" in cols:
        ws.conditional_format(
            rng("critical"),
            {
                "type": "cell",
                "criteria": "==",
                "value": _lit(t("t_yes")),
                "format": F(font_color="#b91c1c", bold=True),
            },
        )
    return {
        "name": "Taches",
        "label": labels,
        "cols": all_cols,
        "rows": last,
        "sheet": ws.get_name(),
    }


def _ref(table: dict[str, Any], col: str) -> str:
    return f"Taches[{_structured(table['label'][col])}]"


def _lit(value: str) -> str:
    """Chaîne entre guillemets dans une formule ou une règle de mise en forme."""
    return '"' + value.replace('"', '""') + '"'


def _eq(value: str) -> str:
    """Critère COUNTIFS « égal à ce texte » : ni opérateur (<, >, =) ni joker (*, ?) n'est interprété."""
    if not value:
        return '""'
    return _lit("=" + _wild(value))


def _wild(value: str) -> str:
    return value.replace("~", "~~").replace("*", "~*").replace("?", "~?")


def _crit(table: dict, col: str, value: str, mode: str) -> list[list[tuple[str, str]]]:
    """Critères COUNTIFS. mode list : la valeur est l'un des noms d'une liste « a, b, c »."""
    rng = _ref(table, col)
    if mode == "list" and value:
        v = _wild(value)
        return [[(rng, _eq(value))], [(rng, _lit(f"{v}, *"))], [(rng, _lit(f"*, {v}"))], [(rng, _lit(f"*, {v}, *"))]]
    return [[(rng, _eq(value))]]


def _countifs(variants: list[list[tuple[str, str]]], extra: list[tuple[str, str]]) -> str:
    parts = []
    for v in variants:
        args = ",".join(f"{r},{c}" for r, c in [*v, *extra])
        parts.append(f"COUNTIFS({args})")
    return "+".join(parts)


def _sumifs(sum_rng: str, variants: list[list[tuple[str, str]]], extra: list[tuple[str, str]]) -> str:
    parts = []
    for v in variants:
        args = ",".join(f"{r},{c}" for r, c in [*v, *extra])
        parts.append(f"SUMIFS({sum_rng},{args})")
    return "+".join(parts)


def _title(ws, F: Formats, ds: Dataset, title: str, note: str | None = None, width: int = 8) -> int:
    ws.hide_gridlines(2)
    ws.set_row(0, 26)
    ws.merge_range(0, 0, 0, width - 1, title, F(bold=True, font_size=16, font_color=mix(F.accent, "#000000", 0.2)))
    sub = f"{ds.project.code} · {ds.project.title} · {ds.scope_text()}"
    ws.merge_range(1, 0, 1, width - 1, sub, F(font_color=MUTED, italic=True))
    if note:
        ws.merge_range(2, 0, 2, width - 1, note, F(font_color=MUTED))
        return 4
    return 3


def _head(F: Formats):
    return F(
        bold=True,
        font_color="#ffffff",
        bg_color=mix(F.accent, "#000000", 0.15),
        text_wrap=True,
        align="center",
        border=1,
        border_color="#ffffff",
    )


# --- Synthèses croisées en formules ------------------------------------------------------


def _group_sheet(wb, ws, ds: Dataset, F: Formats, table: dict, groups, col: str, label: str, mode: str) -> dict:
    t = ds.t
    top = _title(ws, F, ds, f"{t('s_tasks')} · {label}", width=12)
    heads = [
        label,
        t("t_tasks"),
        *[ds.status_label(s) for s in STATUSES],
        t("k_late"),
        t("t_pct_done"),
        t("k_progress"),
        t("t_hours"),
    ]
    ws.set_column(0, 0, 32)
    ws.set_column(1, len(heads) - 1, 12)
    ws.set_row(top, 30)
    for j, h in enumerate(heads):
        color = ds.status_color(STATUSES[j - 2]) if 2 <= j < 2 + len(STATUSES) else None
        fmt = (
            _head(F)
            if not color
            else F(
                bold=True,
                bg_color=safe_color(color),
                font_color=on(safe_color(color)),
                align="center",
                text_wrap=True,
                border=1,
                border_color="#ffffff",
            )
        )
        ws.write(top, j, h, fmt)
    leaf = [(_ref(table, "leaf"), "1")]
    num = F(num_format="0", align="center", border=1, border_color=GRID)
    pct = F(num_format="0%", align="center", border=1, border_color=GRID)
    hrs = F(num_format="0.0", align="center", border=1, border_color=GRID)
    txt = F(border=1, border_color=GRID)
    none_keys = {t("t_none_person"), t("t_none_team")}
    first = top + 1
    status_rng = _ref(table, "status")
    late_rng = _ref(table, "late_days")
    pct_rng = _ref(table, "pct")
    dur_rng = _ref(table, "duration")
    for i, g in enumerate(groups):
        row = first + i
        key = "" if g.key in none_keys else g.key
        variants = _crit(table, col, key, mode)
        label_fmt = F(border=1, border_color=GRID, left=5, left_color=safe_color(g.color)) if g.color else txt
        ws.write_string(row, 0, g.label, label_fmt)
        ws.write_formula(row, 1, "=" + _countifs(variants, leaf), num, g.tasks)
        for j, s in enumerate(STATUSES):
            ws.write_formula(
                row,
                2 + j,
                "=" + _countifs(variants, [*leaf, (status_rng, _eq(ds.status_label(s)))]),
                num,
                g.by_status[s],
            )
        ws.write_formula(row, 6, "=" + _countifs(variants, [*leaf, (late_rng, '">0"')]), num, g.late)
        b = xl_rowcol_to_cell(row, 1)
        done = xl_rowcol_to_cell(row, 4)
        ws.write_formula(row, 7, f"=IF({b}>0,{done}/{b},0)", pct, g.done_pct / 100)
        avg = sum(r.pct for r in _members(ds, g.key, col, mode)) / g.tasks / 100 if g.tasks else 0
        ws.write_formula(row, 8, f"=IF({b}>0,({_sumifs(pct_rng, variants, leaf)})/{b},0)", pct, avg)
        ws.write_formula(row, 9, "=" + _sumifs(dur_rng, variants, leaf), hrs, round(g.minutes / 60, 2))
    last = first + len(groups) - 1
    tot = last + 1
    bold_num = F(num_format="0", align="center", bold=True, top=2, bg_color=mix(F.accent, "#ffffff", 0.9))
    ws.write(tot, 0, t("t_total"), F(bold=True, top=2, bg_color=mix(F.accent, "#ffffff", 0.9)))
    if groups:
        for j in range(1, 7):
            c = xl_col_to_name(j)
            cached = sum(g.tasks for g in groups) if j == 1 else None
            if j == 1:
                cached = sum(g.tasks for g in groups)
            elif 2 <= j <= 5:
                cached = sum(g.by_status[STATUSES[j - 2]] for g in groups)
            else:
                cached = sum(g.late for g in groups)
            ws.write_formula(tot, j, f"=SUM({c}{first + 1}:{c}{last + 1})", bold_num, cached)
        ws.write_formula(
            tot,
            9,
            f"=SUM(J{first + 1}:J{last + 1})",
            F(num_format="0.0", align="center", bold=True, top=2, bg_color=mix(F.accent, "#ffffff", 0.9)),
            round(sum(g.minutes for g in groups) / 60, 2),
        )
        ws.conditional_format(
            first,
            7,
            last,
            8,
            {
                "type": "data_bar",
                "bar_color": F.accent,
                "bar_solid": True,
                "min_type": "num",
                "min_value": 0,
                "max_type": "num",
                "max_value": 1,
            },
        )
        ws.conditional_format(
            first,
            6,
            last,
            6,
            {"type": "cell", "criteria": ">", "value": 0, "format": F(font_color="#b91c1c", bold=True)},
        )
        # Graphique : barres empilées par statut
        chart = wb.add_chart({"type": "bar", "subtype": "stacked"})
        for j, s in enumerate(STATUSES):
            chart.add_series(
                {
                    "name": [ws.get_name(), top, 2 + j],
                    "categories": [ws.get_name(), first, 0, last, 0],
                    "values": [ws.get_name(), first, 2 + j, last, 2 + j],
                    "fill": {"color": safe_color(ds.status_color(s))},
                    "gap": 60,
                }
            )
        chart.set_title({"name": f"{t('t_tasks')} · {label}", "name_font": {"size": 11, "bold": True}})
        chart.set_y_axis({"reverse": True, "num_font": {"size": 9}})
        biggest = max((g.tasks for g in groups), default=1)
        chart.set_x_axis(
            {
                "num_font": {"size": 9},
                "major_gridlines": {"visible": True, "line": {"color": GRID}},
                "min": 0,
                "num_format": "0",
                "major_unit": max(1, -(-biggest // 8)),
            }
        )
        chart.set_legend({"position": "bottom"})
        chart.set_size({"width": 720, "height": max(260, 26 * len(groups) + 120)})
        ws.insert_chart(tot + 2, 0, chart)
    ws.freeze_panes(top + 1, 1)
    return {"sheet": ws.get_name(), "first": first, "last": last, "top": top}


def _members(ds: Dataset, key: str, col: str, mode: str) -> list[Row]:
    leaves = [r for r in ds.rows if r.leaf and r.kind != "phase"]
    if col == "phase":
        none = ds.t("t_none_phase")
        return [r for r in leaves if (r.phase or none) == key]
    if col == "assignees":
        none = ds.t("t_none_person")
        return [r for r in leaves if (key in r.assignees) or (key == none and not r.assignees)]
    none = ds.t("t_none_team")
    return [r for r in leaves if (key in r.teams) or (key == none and not r.teams)]


def _cross_sheet(wb, ws, ds: Dataset, F: Formats, table: dict) -> dict:
    """Statut × priorité, puis une petite table par statut pour le camembert de la synthèse."""
    t = ds.t
    top = _title(ws, F, ds, t("s_cross"), width=8)
    ws.set_column(0, 0, 24)
    ws.set_column(1, 7, 13)
    ws.set_row(top, 30)
    ws.write(top, 0, f"{t('t_priority')} \\ {t('t_status')}", _head(F))
    for j, s in enumerate(STATUSES):
        color = safe_color(ds.status_color(s))
        ws.write(
            top,
            1 + j,
            ds.status_label(s),
            F(
                bold=True,
                bg_color=color,
                font_color=on(color),
                align="center",
                text_wrap=True,
                border=1,
                border_color="#ffffff",
            ),
        )
    ws.write(top, 5, t("t_total"), _head(F))
    leaf = [(_ref(table, "leaf"), "1")]
    num = F(num_format="0", align="center", border=1, border_color=GRID)
    keys = [*PRIORITIES, ""]
    for i, pr in enumerate(keys):
        row = top + 1 + i
        color = PRIORITY_COLORS.get(pr, "#9ca3af")
        ws.write(
            row,
            0,
            ds.priority_label(pr or None),
            F(
                bold=True,
                bg_color=mix(color, "#ffffff", 0.82),
                font_color=mix(color, "#000000", 0.25),
                border=1,
                border_color=GRID,
            ),
        )
        crit_p = (_ref(table, "priority"), _eq(ds.priority_label(pr)) if pr else '""')
        for j, s in enumerate(STATUSES):
            f = f"=COUNTIFS({_ref(table, 'status')},{_eq(ds.status_label(s))},{crit_p[0]},{crit_p[1]},{leaf[0][0]},1)"
            ws.write_formula(row, 1 + j, f, num, ds.cross[pr][s])
        ws.write_formula(
            row,
            5,
            f"=SUM(B{row + 1}:E{row + 1})",
            F(num_format="0", align="center", bold=True),
            sum(ds.cross[pr].values()),
        )
    end = top + len(keys)
    tot = end + 1
    ws.write(tot, 0, t("t_total"), F(bold=True, top=2))
    for j in range(1, 6):
        c = xl_col_to_name(j)
        cached = (
            sum(ds.cross[pr][STATUSES[j - 1]] for pr in keys)
            if j <= 4
            else sum(sum(v.values()) for v in ds.cross.values())
        )
        ws.write_formula(
            tot, j, f"=SUM({c}{top + 2}:{c}{end + 1})", F(num_format="0", align="center", bold=True, top=2), cached
        )
    ws.conditional_format(
        top + 1,
        1,
        end,
        4,
        {"type": "2_color_scale", "min_color": "#ffffff", "max_color": mix(F.accent, "#ffffff", 0.35)},
    )

    # Répartition par statut (lue par la synthèse)
    st_top = tot + 3
    ws.write(st_top, 0, t("t_status"), _head(F))
    ws.write(st_top, 1, t("t_count"), _head(F))
    ws.write(st_top, 2, t("t_share"), _head(F))
    total = sum(ds.kpi["by_status"].values())
    for i, s in enumerate(STATUSES):
        row = st_top + 1 + i
        ws.write(row, 0, ds.status_label(s), F(border=1, border_color=GRID))
        ws.write_formula(row, 1, f"={xl_col_to_name(1 + i)}{tot + 1}", num, ds.kpi["by_status"][s])
        ws.write_formula(
            row,
            2,
            f"=IF(SUM($B${st_top + 2}:$B${st_top + 5})>0,B{row + 1}/SUM($B${st_top + 2}:$B${st_top + 5}),0)",
            F(num_format="0%", align="center", border=1, border_color=GRID),
            (ds.kpi["by_status"][s] / total) if total else 0,
        )
    chart = wb.add_chart({"type": "column", "subtype": "stacked"})
    for j, s in enumerate(STATUSES):
        chart.add_series(
            {
                "name": [ws.get_name(), top, 1 + j],
                "categories": [ws.get_name(), top + 1, 0, end, 0],
                "values": [ws.get_name(), top + 1, 1 + j, end, 1 + j],
                "fill": {"color": safe_color(ds.status_color(s))},
                "gap": 80,
            }
        )
    chart.set_title({"name": t("s_cross"), "name_font": {"size": 11, "bold": True}})
    chart.set_legend({"position": "bottom"})
    chart.set_y_axis({"major_gridlines": {"visible": True, "line": {"color": GRID}}})
    chart.set_size({"width": 620, "height": 320})
    ws.insert_chart(top, 7, chart)
    ws.freeze_panes(top + 1, 1)
    return {"sheet": ws.get_name(), "first": st_top + 1, "last": st_top + 4}


# --- Alertes, planning, charge, risques, check-lists --------------------------------------


def _alerts_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    t = ds.t
    top = _title(ws, F, ds, t("s_late"), width=8)
    heads = [
        t("c_wbs"),
        t("c_title"),
        t("c_phase"),
        t("c_status"),
        t("c_due"),
        t("c_late_days"),
        t("c_assignees"),
        t("t_reason"),
    ]
    widths = [9, 40, 22, 13, 16, 10, 26, 44]
    for j, (h, w) in enumerate(zip(heads, widths, strict=True)):
        ws.set_column(j, j, w)
        ws.write(top, j, h, _head(F))
    if not ds.alerts:
        ws.write(top + 1, 0, t("t_empty"), F(italic=True, font_color=MUTED))
        return
    cell = F(border=1, border_color=GRID, text_wrap=True, valign="top")
    for i, (r, why) in enumerate(ds.alerts):
        row = top + 1 + i
        color = safe_color(ds.status_color(r.status))
        ws.write(row, 0, r.wbs, cell)
        ws.write(row, 1, r.title, F(border=1, border_color=GRID, text_wrap=True, valign="top", bold=True))
        ws.write(row, 2, r.phase or "", cell)
        ws.write(
            row,
            3,
            ds.status_label(r.status),
            F(bg_color=color, font_color=on(color), bold=True, align="center", valign="top"),
        )
        due = ds.local(r.due)
        if due:
            ws.write_datetime(row, 4, due, F(num_format="dd/mm/yyyy hh:mm", border=1, border_color=GRID, valign="top"))
        else:
            ws.write_blank(row, 4, None, cell)
        if r.late:
            ws.write_number(row, 5, r.late_days, F(num_format="0.0", font_color="#b91c1c", bold=True, valign="top"))
        else:
            ws.write_blank(row, 5, None, cell)
        ws.write(row, 6, ", ".join(r.assignees), cell)
        ws.write(row, 7, " · ".join(why), cell)
    ws.autofilter(top, 0, top + len(ds.alerts), len(heads) - 1)
    ws.freeze_panes(top + 1, 2)


def _gantt_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    """Diagramme de Gantt en barres empilées : une série invisible pour le début, une pour la durée."""
    t = ds.t
    top = _title(ws, F, ds, t("s_gantt"), t("gantt_note"), width=8)
    heads = [t("c_wbs"), t("c_title"), t("c_start"), t("c_end"), t("c_duration"), t("c_critical"), t("c_status")]
    widths = [9, 40, 16, 16, 11, 9, 13]
    for j, (h, w) in enumerate(zip(heads, widths, strict=True)):
        ws.set_column(j, j, w)
        ws.write(top, j, h, _head(F))
    rows = [r for r in ds.rows if r.start and r.end][:120]
    dt = F(num_format="dd/mm/yyyy hh:mm", border=1, border_color=GRID)
    for i, r in enumerate(rows):
        row = top + 1 + i
        bold = not r.leaf
        ws.write(row, 0, r.wbs, F(border=1, border_color=GRID, bold=bold))
        ws.write(row, 1, r.title, F(border=1, border_color=GRID, bold=bold, indent=min(r.depth, 6)))
        ws.write_datetime(row, 2, ds.local(r.start), dt)
        ws.write_datetime(row, 3, ds.local(r.end), dt)
        ws.write_formula(
            row,
            4,
            f"=(D{row + 1}-C{row + 1})*24",
            F(num_format="0.0", border=1, border_color=GRID),
            round((r.end - r.start).total_seconds() / 3600, 2),
        )
        ws.write(
            row,
            5,
            t("t_yes") if r.critical and r.leaf else "",
            F(border=1, border_color=GRID, font_color="#b91c1c", bold=True),
        )
        color = safe_color(ds.status_color(r.status))
        ws.write(row, 6, ds.status_label(r.status), F(bg_color=color, font_color=on(color), align="center"))
        # Colonne cachée : durée en jours pour le graphique
        ws.write_formula(row, 8, f"=D{row + 1}-C{row + 1}", None, (r.end - r.start).total_seconds() / 86400)
    ws.set_column(8, 8, None, None, {"hidden": True})
    if not rows:
        ws.write(top + 1, 0, t("t_empty"), F(italic=True, font_color=MUTED))
        return
    first, last = top + 1, top + len(rows)
    chart = wb.add_chart({"type": "bar", "subtype": "stacked"})
    name = ws.get_name()
    chart.add_series(
        {
            "categories": [name, first, 1, last, 1],
            "values": [name, first, 2, last, 2],
            "fill": {"none": True},
            "border": {"none": True},
            "name": t("c_start"),
        }
    )
    points = []
    for r in rows:
        if not r.leaf:
            points.append({"fill": {"color": "#475569"}})
        elif r.critical:
            points.append({"fill": {"color": "#dc2626"}})
        else:
            points.append({"fill": {"color": safe_color(ds.status_color(r.status), F.accent)}})
    chart.add_series(
        {
            "categories": [name, first, 1, last, 1],
            "values": [name, first, 8, last, 8],
            "points": points,
            "gap": 40,
            "name": t("t_planned"),
        }
    )
    lo = min(ds.local(r.start) for r in rows)
    hi = max(ds.local(r.end) for r in rows)
    base = datetime(1899, 12, 30)
    lo_n = (lo - base).total_seconds() / 86400
    hi_n = (hi - base).total_seconds() / 86400
    span = max(hi_n - lo_n, 1 / 24)
    chart.set_x_axis(
        {
            "min": lo_n - span * 0.02,
            "max": hi_n + span * 0.02,
            "num_format": "dd/mm hh:mm" if span < 4 else "dd/mm/yy",
            "major_gridlines": {"visible": True, "line": {"color": GRID}},
            "num_font": {"size": 8},
        }
    )
    chart.set_y_axis({"reverse": True, "num_font": {"size": 8}})
    chart.set_legend({"none": True})
    chart.set_title({"name": t("s_gantt"), "name_font": {"size": 11, "bold": True}})
    chart.set_size({"width": 900, "height": max(320, 18 * len(rows) + 120)})
    ws.insert_chart(top, 10, chart)
    ws.freeze_panes(top + 1, 2)


def _load_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    t = ds.t
    top = _title(ws, F, ds, t("s_load"), t("load_note"), width=10)
    days = sorted({d for v in ds.load.values() for d in v})
    ws.set_column(0, 0, 26)
    ws.write(top, 0, t("t_person"), _head(F))
    if not days:
        ws.write(top + 1, 0, t("t_empty"), F(italic=True, font_color=MUTED))
        return
    days = days[:180]
    ws.set_column(1, len(days), 7)
    ws.set_column(len(days) + 1, len(days) + 1, 10)
    ws.set_row(top, 34)
    for j, d in enumerate(days):
        ws.write_datetime(
            top,
            1 + j,
            datetime(d.year, d.month, d.day),
            F(
                num_format="ddd dd/mm",
                bold=True,
                font_color="#ffffff",
                bg_color=mix(F.accent, "#000000", 0.15),
                text_wrap=True,
                align="center",
                border=1,
                border_color="#ffffff",
            ),
        )
    ws.write(top, len(days) + 1, t("t_total"), _head(F))
    people = [g.label for g in ds.by_person if g.label in ds.load]
    hrs = F(num_format="0.0;-0.0;;@", align="center", border=1, border_color=GRID)
    for i, who in enumerate(people):
        row = top + 1 + i
        ws.write(row, 0, who, F(bold=True, border=1, border_color=GRID))
        for j, d in enumerate(days):
            v = ds.load[who].get(d)
            if v:
                ws.write_number(row, 1 + j, round(v, 2), hrs)
            else:
                ws.write_blank(row, 1 + j, None, hrs)
        c0, c1 = xl_col_to_name(1), xl_col_to_name(len(days))
        ws.write_formula(
            row,
            len(days) + 1,
            f"=SUM({c0}{row + 1}:{c1}{row + 1})",
            F(num_format="0.0", bold=True, align="center"),
            round(sum(ds.load[who].values()), 2),
        )
    last = top + len(people)
    if people:
        ws.conditional_format(
            top + 1,
            1,
            last,
            len(days),
            {
                "type": "3_color_scale",
                "min_color": "#f0fdf4",
                "mid_type": "num",
                "mid_value": 7,
                "mid_color": "#fde68a",
                "max_type": "num",
                "max_value": 12,
                "max_color": "#f87171",
            },
        )
        chart = wb.add_chart({"type": "bar"})
        chart.add_series(
            {
                "name": t("t_hours"),
                "categories": [ws.get_name(), top + 1, 0, last, 0],
                "values": [ws.get_name(), top + 1, len(days) + 1, last, len(days) + 1],
                "fill": {"color": F.accent},
                "gap": 50,
                "data_labels": {"value": True, "num_format": "0.0", "font": {"size": 8}},
            }
        )
        chart.set_title({"name": t("k_load"), "name_font": {"size": 11, "bold": True}})
        chart.set_legend({"none": True})
        chart.set_y_axis({"reverse": True})
        chart.set_size({"width": 620, "height": max(240, 26 * len(people) + 100)})
        ws.insert_chart(last + 2, 0, chart)
    ws.freeze_panes(top + 1, 1)


def _risks_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    t = ds.t
    top = _title(ws, F, ds, t("s_risks"), width=10)
    if not ds.risks:
        ws.set_column(0, 0, 90)
        ws.write(top, 0, t("r_none"), F(italic=True, font_color=MUTED))
        return
    heads = [
        t("r_title"),
        t("r_category"),
        t("r_state"),
        t("r_proba"),
        t("r_impact"),
        t("r_score"),
        t("r_level"),
        t("r_owner"),
        t("r_due"),
        t("r_notes"),
    ]
    widths = [38, 13, 16, 11, 9, 10, 11, 20, 14, 50]
    for j, (h, w) in enumerate(zip(heads, widths, strict=True)):
        ws.set_column(j, j, w)
        ws.write(top, j, h, _head(F))
    cell = F(border=1, border_color=GRID, valign="top", text_wrap=True)
    num = F(border=1, border_color=GRID, valign="top", align="center", num_format="0")
    for i, r in enumerate(ds.risks):
        row = top + 1 + i
        ws.write(row, 0, r["title"], F(border=1, border_color=GRID, valign="top", text_wrap=True, bold=True))
        ws.write(row, 1, t(f"r_{r['category']}"), cell)
        ws.write(row, 2, t(f"r_{r['state']}"), cell)
        ws.write_number(row, 3, r["p"], num)
        ws.write_number(row, 4, r["i"], num)
        ws.write_formula(row, 5, f"=D{row + 1}*E{row + 1}", num, r["score"])
        ws.write_formula(
            row,
            6,
            f'=IF(F{row + 1}>=15,"{t("r_lvl3")}",IF(F{row + 1}>=10,"{t("r_lvl2")}",IF(F{row + 1}>=5,"{t("r_lvl1")}",'
            f'"{t("r_lvl0")}")))',
            F(border=1, border_color=GRID, valign="top", align="center", bold=True),
            t(f"r_lvl{r['level']}"),
        )
        ws.write(row, 7, r["owner"] or "", cell)
        due = ds.local(r["due"])
        if due:
            ws.write_datetime(row, 8, due, F(num_format="dd/mm/yyyy", border=1, border_color=GRID, valign="top"))
        else:
            ws.write_blank(row, 8, None, cell)
        ws.write(row, 9, r["notes"] or "", cell)
    last = top + len(ds.risks)
    for lvl, color in enumerate(RISK_COLORS):
        ws.conditional_format(
            top + 1,
            6,
            last,
            6,
            {
                "type": "cell",
                "criteria": "==",
                "value": _lit(t(f"r_lvl{lvl}")),
                "format": F(bg_color=color, font_color=on(color), bold=True),
            },
        )
    ws.conditional_format(
        top + 1,
        5,
        last,
        5,
        {
            "type": "3_color_scale",
            "min_color": "#dcfce7",
            "mid_color": "#fde68a",
            "max_color": "#fca5a5",
            "min_type": "num",
            "min_value": 1,
            "mid_type": "num",
            "mid_value": 10,
            "max_type": "num",
            "max_value": 25,
        },
    )
    ws.autofilter(top, 0, last, len(heads) - 1)

    # Matrice probabilité × impact (risques ouverts)
    m_top = last + 3
    ws.write(m_top, 0, f"{t('r_proba')} \\ {t('r_impact')}", _head(F))
    for i in range(1, 6):
        ws.write(m_top, i, i, _head(F))
    for pv in range(5, 0, -1):
        row = m_top + (6 - pv)
        ws.write(row, 0, pv, _head(F))
        for iv in range(1, 6):
            score = pv * iv
            level = 3 if score >= 15 else 2 if score >= 10 else 1 if score >= 5 else 0
            names = [r["title"] for r in ds.risks if r["p"] == pv and r["i"] == iv and r["state"] not in ("clos",)]
            color = RISK_COLORS[level]
            ws.write(
                row,
                iv,
                "\n".join(names[:4]) + (f"\n+{len(names) - 4}" if len(names) > 4 else ""),
                F(
                    bg_color=mix(color, "#ffffff", 0.45),
                    text_wrap=True,
                    valign="top",
                    font_size=8,
                    border=1,
                    border_color="#ffffff",
                ),
            )
        ws.set_row(row, 48)


def money_format(currency: str, lang: str) -> str:
    """Format de nombre Excel pour un montant : 1 234,50 € ; sans décimales pour XOF, XAF, JPY."""
    from ..costs import NO_DECIMALS, SYMBOLS

    sym = SYMBOLS.get(currency, currency).replace('"', "")
    digits = "" if currency in NO_DECIMALS else ".00"
    return f'#,##0{digits} "{sym}";-#,##0{digits} "{sym}"'


def _costs_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    """Module Coûts : synthèse en formules, par phase, par personne et détail par tâche."""
    t = ds.t
    c = ds.costs
    cur = c["currency"]
    tot = c["totals"]
    top = _title(ws, F, ds, t("s_costs"), t("co_note", cur=cur), width=9)
    mfmt = money_format(cur, ds.lang)
    cell = F(border=1, border_color=GRID)
    money_cell = F(border=1, border_color=GRID, num_format=mfmt)
    money_bold = F(border=1, border_color=GRID, num_format=mfmt, bold=True)
    pct_cell = F(border=1, border_color=GRID, num_format="0%", bold=True)
    label = F(border=1, border_color=GRID, bold=True, bg_color=mix(F.accent, "#ffffff", 0.88))
    widths = [44, 16, 16, 16, 16, 16, 16, 16, 16]
    for j, w in enumerate(widths):
        ws.set_column(j, j, w)

    # Détail par tâche d'abord en mémoire : la synthèse en haut le somme par formules.
    # Vue filtrée : le détail suit le filtre, la synthèse garde les totaux de l'intervention entière.
    rows = [r for r in ds.rows if r.id in c["nodes"]]

    # Synthèse (B : prévu, C : réel)
    ws.write(top, 0, "", _head(F))
    ws.write(top, 1, t("co_planned"), _head(F))
    ws.write(top, 2, t("co_actual"), _head(F))
    detail_top = top + 12 + len(c["phases"]) + len(c["people"]) + 6
    first, last = detail_top + 2, detail_top + 1 + max(len(rows), 1)

    def col_sum(letter: str) -> str:
        return f"SUM({letter}{first}:{letter}{last})"

    lines = [
        (t("co_fixed"), f"={col_sum('C')}", tot["fixed_planned"], f"={col_sum('D')}", tot["fixed_actual"]),
        (t("co_labour"), f"={col_sum('E')}", tot["labour_planned"], f"={col_sum('F')}", tot["labour_actual"]),
    ]
    r0 = top + 1
    for i, (name, fp, vp, fa, va) in enumerate(lines):
        ws.write(r0 + i, 0, name, label)
        if ds.filtered:
            ws.write_number(r0 + i, 1, vp, money_cell)
            ws.write_number(r0 + i, 2, va, money_cell)
        else:
            ws.write_formula(r0 + i, 1, fp, money_cell, vp)
            ws.write_formula(r0 + i, 2, fa, money_cell, va)
    tr_ = r0 + 2
    ws.write(tr_, 0, t("co_total"), label)
    ws.write_formula(tr_, 1, f"=B{r0 + 1}+B{r0 + 2}", money_bold, tot["planned"])
    ws.write_formula(tr_, 2, f"=C{r0 + 1}+C{r0 + 2}", money_bold, tot["actual"])
    ws.write(tr_ + 1, 0, t("co_variance"), label)
    ws.write_formula(tr_ + 1, 2, f"=C{tr_ + 1}-B{tr_ + 1}", money_bold, tot["variance"])
    ws.write(tr_ + 2, 0, t("co_forecast"), label)
    ws.write_number(tr_ + 2, 2, tot["forecast"], money_bold)
    ws.write(tr_ + 3, 0, t("co_budget"), label)
    if tot["budget"] is not None:
        ws.write_number(tr_ + 3, 2, tot["budget"], money_bold)
        ws.write(tr_ + 4, 0, t("co_remaining"), label)
        ws.write_formula(tr_ + 4, 2, f"=C{tr_ + 4}-C{tr_ + 1}", money_bold, tot["remaining"])
        ws.write(tr_ + 5, 0, t("co_consumed"), label)
        ws.write_formula(
            tr_ + 5, 2, f"=IF(C{tr_ + 4}>0,C{tr_ + 1}/C{tr_ + 4},0)", pct_cell, (tot["consumed_pct"] or 0) / 100
        )
    else:
        ws.write(tr_ + 3, 2, t("co_state_sans_budget"), cell)
    ws.write(tr_ + 6, 0, t("co_state"), label)
    state_color = {"ok": "#16a34a", "attention": "#d97706", "depasse": "#dc2626"}.get(tot["state"], "#6b7280")
    ws.write(tr_ + 6, 2, t("co_state_" + tot["state"]), F(bold=True, font_color="#ffffff", bg_color=state_color))

    # Par phase
    row = tr_ + 8
    ws.write(row, 0, t("co_by_phase"), F(bold=True, font_size=12))
    row += 1
    for j, h in enumerate([t("co_phase"), t("co_planned"), t("co_actual"), t("co_forecast"), t("co_variance")]):
        ws.write(row, j, h, _head(F))
    for ph in c["phases"]:
        row += 1
        ws.write(row, 0, ph["title"], cell)
        ws.write_number(row, 1, ph["planned"], money_cell)
        ws.write_number(row, 2, ph["actual"], money_cell)
        ws.write_number(row, 3, ph["forecast"], money_cell)
        ws.write_formula(row, 4, f"=C{row + 1}-B{row + 1}", money_cell, ph["variance"])

    # Par personne
    row += 2
    ws.write(row, 0, t("co_by_person"), F(bold=True, font_size=12))
    row += 1
    heads = [t("co_person"), t("co_hours_planned"), t("co_hours_actual"), t("co_planned"), t("co_actual")]
    for j, h in enumerate(heads):
        ws.write(row, j, h, _head(F))
    hours = F(border=1, border_color=GRID, num_format="0.0")
    for p in c["people"]:
        row += 1
        ws.write(row, 0, p["name"], cell)
        ws.write_number(row, 1, p["hours_planned"], hours)
        ws.write_number(row, 2, p["hours_actual"], hours)
        ws.write_number(row, 3, p["planned"], money_cell)
        ws.write_number(row, 4, p["actual"], money_cell)
    if c["missing_rates"]:
        row += 1
        ws.write(row, 0, t("co_missing", names=", ".join(c["missing_rates"])), F(font_color="#b45309", italic=True))

    # Détail par tâche : montants propres, totaux en formules
    row = detail_top
    ws.write(row, 0, t("co_by_task"), F(bold=True, font_size=12))
    row += 1
    heads = [
        t("co_task"),
        "WBS",
        f"{t('co_fixed')} · {t('co_planned')}",
        f"{t('co_fixed')} · {t('co_actual')}",
        f"{t('co_labour')} · {t('co_planned')}",
        f"{t('co_labour')} · {t('co_actual')}",
        f"{t('co_total')} · {t('co_planned')}",
        f"{t('co_total')} · {t('co_actual')}",
        t("co_variance"),
    ]
    for j, h in enumerate(heads):
        ws.write(row, j, h, _head(F))
    ws.set_row(row, 30)
    for r in rows:
        row += 1
        n = c["nodes"][r.id]
        ws.write(row, 0, ("  " * r.depth) + r.title, F(border=1, border_color=GRID, bold=not r.leaf))
        ws.write(row, 1, r.wbs, cell)
        ws.write_number(row, 2, n["fixed_planned"], money_cell)
        ws.write_number(row, 3, n["fixed_actual"], money_cell)
        ws.write_number(row, 4, n["labour_planned"], money_cell)
        ws.write_number(row, 5, n["labour_actual"], money_cell)
        x = row + 1
        ws.write_formula(row, 6, f"=C{x}+E{x}", money_cell, n["planned"])
        ws.write_formula(row, 7, f"=D{x}+F{x}", money_cell, n["actual"])
        ws.write_formula(row, 8, f"=H{x}-G{x}", money_cell, n["actual"] - n["planned"])
    if rows:
        ws.conditional_format(
            first - 1,
            8,
            last - 1,
            8,
            {"type": "cell", "criteria": ">", "value": 0.005, "format": F(font_color="#b91c1c", bold=True)},
        )
        ws.autofilter(first - 2, 0, last - 1, len(heads) - 1)


def _checklists_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    t = ds.t
    top = _title(ws, F, ds, t("s_checklists"), width=8)
    heads = [
        t("c_wbs"),
        t("t_task"),
        t("t_item"),
        "Détail" if ds.lang == "fr" else "Detail",
        t("t_done"),
        t("t_blocking"),
        t("t_by"),
        t("t_at"),
    ]
    widths = [9, 34, 40, 44, 9, 10, 20, 16]
    for j, (h, w) in enumerate(zip(heads, widths, strict=True)):
        ws.set_column(j, j, w)
        ws.write(top, j, h, _head(F))
    row = top
    cell = F(border=1, border_color=GRID, valign="top", text_wrap=True)
    for cl in ds.checklists:
        r = cl["row"]
        for it in cl["items"]:
            row += 1
            detail = " · ".join(f"{h} : {v}" for h, v in zip(cl["columns"], it["cells"], strict=False) if v)
            ws.write(row, 0, r.wbs, cell)
            ws.write(row, 1, r.title, cell)
            ws.write(row, 2, it["label"], cell)
            ws.write(row, 3, detail, cell)
            ws.write(
                row,
                4,
                "✔" if it["done"] else "○",
                F(align="center", font_color="#15803d" if it["done"] else MUTED, bold=it["done"]),
            )
            ws.write(row, 5, t("t_yes") if it["blocking"] else "", F(font_color="#b45309", bold=True, align="center"))
            ws.write(row, 6, it["by"] or "", cell)
            at = ds.local(it["at"])
            if at:
                ws.write_datetime(row, 7, at, F(num_format="dd/mm/yyyy hh:mm", border=1, border_color=GRID))
            else:
                ws.write_blank(row, 7, None, cell)
    if row == top:
        ws.write(top + 1, 0, t("t_empty"), F(italic=True, font_color=MUTED))
        return
    ws.autofilter(top, 0, row, len(heads) - 1)
    ws.freeze_panes(top + 1, 2)


ACC_COLORS = {"a_recetter": "#b45309", "valide": "#15803d", "reserves": "#a16207", "refuse": "#b91c1c"}


def _acceptance_sheet(wb, ws, ds: Dataset, F: Formats) -> None:
    """Procès-verbal de recette : une ligne par recette, puis une ligne par réserve."""
    t = ds.t
    pv = ds.acceptance
    note = t("acc_counts", **pv["counts"]) if pv["items"] else None
    top = _title(ws, F, ds, t("s_acceptance"), note=note, width=9)
    heads = [
        t("acc_scope"),
        t("c_kind"),
        t("acc_state"),
        t("acc_requested"),
        t("acc_requested_at"),
        t("acc_validators"),
        t("acc_decided"),
        t("acc_decided_at"),
        t("acc_comment"),
    ]
    widths = [38, 12, 24, 20, 16, 24, 20, 16, 50]
    for j, (h, w) in enumerate(zip(heads, widths, strict=True)):
        ws.set_column(j, j, w)
        ws.write(top, j, h, _head(F))
    cell = F(border=1, border_color=GRID, valign="top", text_wrap=True)
    when = F(num_format="dd/mm/yyyy hh:mm", border=1, border_color=GRID, valign="top")
    row = top
    kinds = {"projet": t("acc_whole"), "phase": t("phase"), "tache": t("tache"), "jalon": t("jalon")}

    def date(r: int, c: int, value: str | None) -> None:
        dt = ds.local(datetime.fromisoformat(value)) if value else None
        if dt:
            ws.write_datetime(r, c, dt, when)
        else:
            ws.write_blank(r, c, None, cell)

    for it in pv["items"]:
        row += 1
        color = ACC_COLORS.get(it["state"], MUTED)
        state = t("acc_" + it["state"]) + (f" · {t('acc_round', n=it['round'])}" if it["round"] > 1 else "")
        ws.write(row, 0, it["scope"] or t("acc_whole"), F(bold=True, border=1, border_color=GRID, text_wrap=True))
        ws.write(row, 1, kinds.get(it["kind"], it["kind"]), cell)
        ws.write(row, 2, state, F(bold=True, font_color=color, border=1, border_color=GRID))
        ws.write(row, 3, it["requested_by"] or "", cell)
        date(row, 4, it["requested_at"])
        ws.write(row, 5, ", ".join(it["validators"]) or t("acc_validators_default"), cell)
        ws.write(row, 6, it["decided_by"] or "", cell)
        date(row, 7, it["decided_at"])
        ws.write(row, 8, it["decision_comment"] or it["request_note"] or "", cell)
    if row == top:
        ws.write(top + 1, 0, t("acc_none"), F(italic=True, font_color=MUTED))
        return
    ws.autofilter(top, 0, row, len(heads) - 1)
    ws.freeze_panes(top + 1, 1)

    reserves = [(it, r) for it in pv["items"] for r in it["reserves"]]
    if not reserves:
        return
    row += 2
    ws.write(row, 0, t("acc_reserves_title"), F(bold=True, font_size=12))
    row += 1
    rh = [t("acc_scope"), t("acc_reserve"), t("acc_severity"), t("acc_due"), t("acc_lifted"), t("acc_lifted_by")]
    for j, h in enumerate(rh):
        ws.write(row, j, h, _head(F))
    for it, r in reserves:
        row += 1
        ws.write(row, 0, it["scope"] or t("acc_whole"), cell)
        ws.write(row, 1, r["label"] + (f"\n{r['lift_comment']}" if r["lift_comment"] else ""), cell)
        major = r["severity"] == "majeure"
        ws.write(
            row,
            2,
            t("acc_" + r["severity"]),
            F(border=1, border_color=GRID, bold=major, font_color="#b91c1c" if major else INK),
        )
        date(row, 3, r["due_at"])
        if r["lifted_at"]:
            date(row, 4, r["lifted_at"])
        else:
            ws.write(row, 4, "○", F(align="center", font_color="#b45309", bold=True, border=1, border_color=GRID))
        ws.write(row, 5, r["lifted_by"] or "", cell)


# --- Synthèse -------------------------------------------------------------------------------


def _title_band(ws, F: Formats, lines: list[tuple[str, dict]]) -> None:
    """Bandeau de titre aux couleurs du thème d'export (colonnes B à M, lignes 2 et 3).

    Une cellule n'a pas de dégradé : on colore chaque colonne d'une teinte intermédiaire, le texte
    déborde sur les cellules vides voisines. Bandeau et diagonale : la couleur 2 sur un côté.
    """
    look = F.look
    cols = list(range(1, 13))

    def color(i: int) -> str:
        if look.style == "classique":
            return look.accent
        if look.style == "degrade":
            return mix(look.bg, look.bg2, i / (len(cols) - 1))
        if look.style == "bandeau" and look.theme.band == "gauche":
            return look.bg2 if i == 0 else look.bg
        if look.style == "diagonale":
            return look.bg2 if i >= len(cols) - 2 else look.bg
        return look.bg

    band = look.theme.band if look.style == "bandeau" else None
    first = 1 if band == "gauche" else 0
    for r, (text, props) in enumerate(lines, start=1):
        if band == "bas" and r == len(lines):
            props = props | {"bottom": 5, "bottom_color": look.bg2}
        if band == "haut" and r == 1:
            props = props | {"top": 5, "top_color": look.bg2}
        for i, c in enumerate(cols):
            fmt = F(bg_color=color(i), font_color=look.text, indent=1, **props)
            ws.write_string(r, c, text if i == first else "", fmt)


def _summary(wb, ws, ds: Dataset, F: Formats, phase_ref: dict, person_ref: dict, status_ref: dict) -> None:
    t = ds.t
    k = ds.kpi
    p = ds.project
    accent = F.accent
    ws.hide_gridlines(2)
    ws.set_column(0, 0, 2)
    ws.set_column(1, 12, 13)
    ws.set_row(1, 34)
    _title_band(
        ws,
        F,
        [
            (f"{p.title}", {"bold": True, "font_size": 20}),
            (f"{p.code} · {ds.kind_label} · {t('book_title')}", {}),
        ],
    )
    when = ds.now.astimezone(ds.tz).strftime("%d/%m/%Y %H:%M")
    ws.merge_range(
        3,
        1,
        3,
        12,
        f"{t('generated', date=when, zone=ds.zone_name)} · {ds.scope_text()}",
        F(font_color=MUTED, italic=True),
    )

    # Tuiles d'indicateurs
    tiles = [
        (t("k_progress"), k["pct"] / 100, "0%", t("k_weighted")),
        (t("k_tasks"), k["tasks"], "0", f"{k['done']} {t('k_done').lower()}"),
        (t("k_doing"), k["doing"], "0", ""),
        (t("k_blocked"), k["blocked"], "0", ""),
        (t("k_late"), k["late"], "0", ""),
        (t("k_items"), f"{k['items_done']}/{k['items_total']}", "@", ""),
    ]
    soft = mix(accent, "#ffffff", 0.9)
    for i, (label, value, nf, note) in enumerate(tiles):
        c = 1 + i * 2
        hot = label in (t("k_blocked"), t("k_late")) and isinstance(value, int) and value > 0
        ink = "#b91c1c" if hot else mix(accent, "#000000", 0.25)
        ws.merge_range(5, c, 5, c + 1, label, F(bold=True, font_size=9, font_color=MUTED, bg_color=soft, indent=1))
        big = F(bold=True, font_size=22, font_color=ink, bg_color=soft, num_format=nf, indent=1, align="left")
        if isinstance(value, str):
            ws.merge_range(6, c, 6, c + 1, value, big)
        else:
            ws.merge_range(6, c, 6, c + 1, None, big)
            ws.write_number(6, c, value, big)
        ws.merge_range(7, c, 7, c + 1, note, F(font_size=8, font_color=MUTED, bg_color=soft, indent=1))
    ws.set_row(6, 34)

    # Dates clés
    facts = [
        (t("k_window"), " → ".join(x for x in (ds.fmt(k["window_start"]), ds.fmt(k["window_end"])) if x) or "—"),
        (t("k_end"), ds.fmt(k["end"]) or "—"),
        (t("k_rollback"), ds.fmt(k["no_return"]) or "—"),
        (t("k_overrun"), f"{round(k['overrun_min'] / 60, 1)} h" if k["overrun_min"] else "—"),
        (t("k_critical"), str(k["critical"])),
        (t("k_risks"), str(k["risks_open"])),
        (t("k_keypoints"), str(k["keypoints"])),
        (t("k_load"), f"{k['hours']} h"),
    ]
    row = 9
    for i, (label, value) in enumerate(facts):
        r = row + i // 2
        c = 1 + (i % 2) * 6
        ws.merge_range(r, c, r, c + 1, label, F(bold=True, font_color=MUTED, font_size=9))
        hot = label == t("k_overrun") and k["overrun_min"]
        ws.merge_range(r, c + 2, r, c + 5, value, F(font_color="#b91c1c" if hot else INK, bold=bool(hot)))
    lead_row = row + 4
    ws.merge_range(
        lead_row,
        1,
        lead_row,
        2,
        "Chef(s) de projet" if ds.lang == "fr" else "Project lead(s)",
        F(bold=True, font_color=MUTED, font_size=9),
    )
    ws.merge_range(lead_row, 3, lead_row, 12, ", ".join(ds.leads) or "—", F())

    # Graphiques : statut (anneau), phases (barres empilées), charge par intervenant
    pie = wb.add_chart({"type": "doughnut"})
    pie.add_series(
        {
            "name": t("t_status"),
            "categories": [status_ref["sheet"], status_ref["first"], 0, status_ref["last"], 0],
            "values": [status_ref["sheet"], status_ref["first"], 1, status_ref["last"], 1],
            "points": [{"fill": {"color": safe_color(ds.status_color(s))}} for s in STATUSES],
            "data_labels": {"value": True, "font": {"bold": True, "color": "#ffffff"}},
        }
    )
    pie.set_hole_size(55)
    pie.set_title({"name": t("t_status"), "name_font": {"size": 11, "bold": True}})
    pie.set_legend({"position": "right"})
    pie.set_size({"width": 470, "height": 300})
    ws.insert_chart(lead_row + 2, 1, pie)

    bar = wb.add_chart({"type": "bar", "subtype": "stacked"})
    if phase_ref["last"] >= phase_ref["first"]:
        for j, s in enumerate(STATUSES):
            bar.add_series(
                {
                    "name": [phase_ref["sheet"], phase_ref["top"], 2 + j],
                    "categories": [phase_ref["sheet"], phase_ref["first"], 0, phase_ref["last"], 0],
                    "values": [phase_ref["sheet"], phase_ref["first"], 2 + j, phase_ref["last"], 2 + j],
                    "fill": {"color": safe_color(ds.status_color(s))},
                    "gap": 50,
                }
            )
        bar.set_title({"name": t("s_phase"), "name_font": {"size": 11, "bold": True}})
        bar.set_y_axis({"reverse": True, "num_font": {"size": 8}})
        biggest = max((g.tasks for g in ds.by_phase), default=1)
        bar.set_x_axis(
            {
                "major_gridlines": {"visible": True, "line": {"color": GRID}},
                "min": 0,
                "num_format": "0",
                "major_unit": max(1, -(-biggest // 8)),
            }
        )
        bar.set_legend({"position": "bottom"})
        bar.set_size({"width": 560, "height": 300})
        ws.insert_chart(lead_row + 2, 7, bar)

    if person_ref["last"] >= person_ref["first"]:
        load = wb.add_chart({"type": "column"})
        load.add_series(
            {
                "name": t("t_hours"),
                "categories": [person_ref["sheet"], person_ref["first"], 0, person_ref["last"], 0],
                "values": [person_ref["sheet"], person_ref["first"], 9, person_ref["last"], 9],
                "fill": {"color": accent},
                "gap": 60,
                "data_labels": {"value": True, "num_format": "0.0", "font": {"size": 8}},
            }
        )
        done = wb.add_chart({"type": "line"})
        done.add_series(
            {
                "name": t("t_pct_done"),
                "categories": [person_ref["sheet"], person_ref["first"], 0, person_ref["last"], 0],
                "values": [person_ref["sheet"], person_ref["first"], 7, person_ref["last"], 7],
                "y2_axis": True,
                "line": {"color": "#16a34a", "width": 2.25},
                "marker": {"type": "circle", "size": 6, "fill": {"color": "#16a34a"}, "border": {"color": "#16a34a"}},
            }
        )
        load.combine(done)
        load.set_title({"name": f"{t('k_load')} · {t('s_person')}", "name_font": {"size": 11, "bold": True}})
        load.set_legend({"position": "bottom"})
        load.set_y_axis({"major_gridlines": {"visible": True, "line": {"color": GRID}}, "name": "h"})
        done.set_y2_axis({"min": 0, "max": 1, "num_format": "0%"})
        load.set_size({"width": 1040, "height": 300})
        ws.insert_chart(lead_row + 18, 1, load)

    about = lead_row + 35
    ws.merge_range(about, 1, about, 12, t("s_about"), F(bold=True, font_color=mix(accent, "#000000", 0.25)))
    for i, key in enumerate(("about_1", "about_2", "about_3", "about_4")):
        ws.merge_range(
            about + 1 + i, 1, about + 1 + i, 12, t(key, zone=ds.zone_name), F(font_color=MUTED, text_wrap=True)
        )
        ws.set_row(about + 1 + i, 28)
    ws.merge_range(about + 6, 1, about + 6, 12, t("copyright"), F(font_color=MUTED, font_size=8))
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_paper(9)
