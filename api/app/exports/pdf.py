"""Dossier de pilotage en PDF (A4 paysage), pour un comité de validation ou de pilotage.

Même moteur que le rapport post-intervention (WeasyPrint, aucune ressource extérieure). Les
figures sont des SVG calculés côté serveur : nets à l'impression et sans navigateur.
"""

from datetime import datetime
from typing import Any

from .. import report
from .data import PRIORITIES, PRIORITY_COLORS, RISK_COLORS, STATUSES, Dataset, cell_text
from .figures import clip, donut, esc, gantt_frame, gantt_svg, map_svg, pill, risk_matrix_svg
from .themes import presets, resolve
from .xlsx import mix, on, safe_color

GANTT_ROWS_PER_PAGE = 30
TASK_ROWS_LIMIT = 2000

CSS = """
@page { size: A4 landscape; margin: 14mm 12mm 13mm 12mm;
  @bottom-left { content: "{footer}"; font-size: 7pt; color: {pagetext}; }
  @bottom-right { content: "{page} " counter(page) " {of} " counter(pages); font-size: 7pt; color: {pagetext}; } }
* { box-sizing: border-box; }
html { font-family: {font}; font-size: 8.6pt; color: #1f2933;
  line-height: 1.4; }
h1, h2, h3 { margin: 0; color: #111827; }
h2 { font-size: 14pt; margin: 0 0 6pt; padding-bottom: 3pt; border-bottom: 1.6pt solid var(--accent);
  break-after: avoid; }
h3 { font-size: 10pt; margin: 8pt 0 4pt; break-after: avoid; }
section { break-before: page; }
section.first { break-before: auto; }
.band { background: {cover}; color: {oncover}; border-radius: 8pt; padding: 12pt 16pt; margin-bottom: 10pt;
  display: flex; justify-content: space-between; align-items: center; }
.band h1 { color: {oncover}; font-size: 20pt; }
.band .kicker { font-size: 8pt; letter-spacing: .08em; text-transform: uppercase; opacity: .9; }
.band .sub { opacity: .92; font-size: 9pt; }
.band img { height: 28pt; max-width: 120pt; object-fit: contain; background: #fff; border-radius: 4pt; padding: 2pt; }
.scope { color: #6b7280; font-size: 8pt; margin: -4pt 0 8pt; }
.grid { display: flex; gap: 10pt; }
.grid > * { flex: 1; }
.kpis { display: flex; gap: 7pt; margin-bottom: 9pt; }
.kpi { flex: 1; background: var(--soft); border-radius: 6pt; padding: 7pt 9pt; }
.kpi b { display: block; font-size: 7pt; text-transform: uppercase; letter-spacing: .05em; color: #6b7280; }
.kpi .v { font-size: 19pt; font-weight: 700; color: var(--ink); line-height: 1.15; }
.kpi .v.hot { color: #b91c1c; }
.kpi .n { font-size: 7.5pt; color: #6b7280; }
.facts { width: 100%; border-collapse: collapse; }
.facts td { padding: 2.5pt 4pt; border-bottom: .5pt solid #e5e7eb; }
.facts td:first-child { color: #6b7280; width: 42%; }
table.t { width: 100%; border-collapse: collapse; font-size: 7.8pt; margin-bottom: 6pt; }
table.t thead { display: table-header-group; }
table.t th { background: var(--head); color: var(--on-head); text-align: left; font-weight: 600; padding: 3pt 4pt;
  font-size: 7.2pt; }
table.t td { padding: 2.5pt 4pt; border-bottom: .5pt solid #e5e7eb; vertical-align: top; }
table.t tr { break-inside: avoid; }
table.t tr.ph td { background: var(--soft); font-weight: 700; }
table.t tr.par td.title { font-weight: 600; }
td.num, th.num { text-align: right; white-space: nowrap; }
td.c, th.c { text-align: center; }
.pill { display: inline-block; border-radius: 7pt; padding: 0 5pt; font-size: 7pt; font-weight: 600;
  white-space: nowrap; }
.bar { height: 5pt; background: #e5e7eb; border-radius: 3pt; overflow: hidden; min-width: 40pt; }
.bar i { display: block; height: 100%; background: var(--accent); }
.pct { display: flex; align-items: center; gap: 4pt; }
.pct span { white-space: nowrap; text-align: right; min-width: 26pt; }
.late { color: #b91c1c; font-weight: 700; }
.muted { color: #6b7280; }
.legend { display: flex; flex-wrap: wrap; gap: 8pt; font-size: 7.5pt; color: #4b5563; margin: 3pt 0; }
.dot { display: inline-block; width: 7pt; height: 7pt; border-radius: 50%; margin-right: 3pt; vertical-align: -.5pt; }
.stack { display: flex; height: 9pt; border-radius: 3pt; overflow: hidden; background: #e5e7eb; min-width: 90pt; }
.stack i { display: block; height: 100%; }
.why { color: #92400e; }
.figure { text-align: center; margin: 4pt 0; }
.note { color: #6b7280; font-size: 7.5pt; }
.decide td { height: 22pt; }
.prio { display: inline-block; border-radius: 3pt; padding: 0 4pt; font-size: 7pt; font-weight: 600; }
"""


def _priority(ds: Dataset, p: str | None) -> str:
    if not p:
        return ""
    color = PRIORITY_COLORS[p]
    return (
        f'<span class="prio" style="background:{mix(color, "#ffffff", 0.82)};color:{mix(color, "#000000", 0.25)}">'
        f"{esc(ds.priority_label(p))}</span>"
    )


def _bar(pct: int) -> str:
    return (
        f'<div class="pct"><div class="bar" style="flex:1"><i style="width:{pct}%"></i></div><span>{pct} %</span></div>'
    )


def _stack(ds: Dataset, by_status: dict[str, int]) -> str:
    total = sum(by_status.values()) or 1
    parts = "".join(
        f'<i style="width:{100 * by_status[s] / total:.2f}%;background:{safe_color(ds.status_color(s))}"></i>'
        for s in STATUSES
        if by_status[s]
    )
    return f'<div class="stack">{parts}</div>'


def render(ds: Dataset) -> str:
    t = ds.t
    p = ds.project
    k = ds.kpi
    look = ds.look or resolve(presets()[0], safe_color(ds.accent))
    footer = f"{ds.app_name} · {p.code} · {t('dossier_title')} · {t('copyright')}"
    css = (
        CSS.replace("{footer}", footer.replace("\\", "").replace('"', "'"))
        .replace("{page}", t("page"))
        .replace("{of}", t("of"))
        .replace("{pagetext}", look.muted if look.plain else look.text_muted)
        .replace("{font}", look.font_css)
        .replace("{cover}", look.accent if look.style == "classique" else look.css_background(for_cover=True))
        .replace("{oncover}", look.text)
    ) + look.css_sheet()
    if look.style == "bandeau" and look.theme.band == "gauche":
        css += ".band { padding-left: 24pt; }"
    out: list[str] = []
    w = out.append
    w(
        f'<!DOCTYPE html><html lang="{esc(ds.lang)}"><head><meta charset="utf-8"><title>{esc(p.code)} · '
        f"{esc(t('dossier_title'))}</title>"
    )
    w(
        f"<style>:root{{--accent:{look.accent};--ink:{look.accent_ink};--on-head:{look.on_head};"
        f"--soft:{look.soft};--head:{look.head}}}{css}</style></head><body>"
    )

    # 1. Synthèse
    when = ds.now.astimezone(ds.tz).strftime("%d/%m/%Y %H:%M")
    logo = f'<img src="{esc(ds.logo)}" alt="">' if ds.logo and str(ds.logo).startswith("data:") else ""
    w('<section class="first">')
    w(
        f'<div class="band"><div><div class="kicker">{esc(t("dossier_title"))} · {esc(ds.app_name)}</div>'
        f"<h1>{esc(p.title)}</h1><div class='sub'>{esc(p.code)} · {esc(ds.kind_label)}</div></div>{logo}</div>"
    )
    w(f'<p class="scope">{esc(t("generated", date=when, zone=ds.zone_name))} · {esc(ds.scope_text())}</p>')
    tiles = [
        (t("k_progress"), f"{k['pct']} %", t("k_weighted"), False),
        (t("k_tasks"), k["tasks"], f"{k['done']} {t('k_done').lower()}", False),
        (t("k_doing"), k["doing"], "", False),
        (t("k_blocked"), k["blocked"], "", k["blocked"] > 0),
        (t("k_late"), k["late"], "", k["late"] > 0),
        (t("k_items"), f"{k['items_done']}/{k['items_total']}", "", False),
        (t("k_risks"), k["risks_open"], "", k["risks_open"] > 0),
    ]
    if k.get("acceptance_total"):
        ok = k["acceptance"].get("valide", 0) + k["acceptance"].get("reserves", 0)
        tiles.append(
            (
                t("k_acceptance"),
                f"{ok}/{k['acceptance_total']}",
                t("acc_open", n=k["reserves_open"]) if k["reserves_open"] else "",
                k["reserves_open"] > 0 or k["acceptance"].get("refuse", 0) > 0,
            )
        )
    w('<div class="kpis">')
    for label, value, note, hot in tiles:
        w(
            f'<div class="kpi"><b>{esc(label)}</b><div class="v{" hot" if hot else ""}">{esc(value)}</div>'
            f'<div class="n">{esc(note)}</div></div>'
        )
    w("</div>")
    w('<div class="grid"><div style="flex:0 0 175pt">')
    w(f'<div class="figure">{donut(ds)}</div><div class="legend">')
    for s in STATUSES:
        w(
            f'<span><span class="dot" style="background:{safe_color(ds.status_color(s))}"></span>'
            f"{esc(ds.status_label(s))} : {k['by_status'][s]}</span>"
        )
    w("</div></div><div>")
    w(f"<h3>{esc(t('s_progress'))} · {esc(t('t_phase'))}</h3>")
    w(
        f'<table class="t"><thead><tr><th>{esc(t("t_phase"))}</th><th class="num">{esc(t("t_tasks"))}</th>'
        f'<th style="width:28%">{esc(t("t_status"))}</th><th style="width:22%">{esc(t("k_progress"))}</th>'
        f'<th class="num">{esc(t("k_late"))}</th><th class="num">{esc(t("t_hours"))}</th></tr></thead><tbody>'
    )
    for g in ds.by_phase:
        w(
            f"<tr><td>{_swatch(g.color)}{esc(g.label)}</td><td class='num'>{g.tasks}</td>"
            f"<td>{_stack(ds, g.by_status)}</td>"
            f"<td>{_bar(g.pct)}</td><td class='num{' late' if g.late else ''}'>{g.late}</td>"
            f"<td class='num'>{g.minutes / 60:.1f}</td></tr>"
        )
    w("</tbody></table></div><div style='flex:0 0 205pt'>")
    facts = [
        (t("k_window"), " → ".join(x for x in (ds.fmt(k["window_start"]), ds.fmt(k["window_end"])) if x) or "—"),
        (t("k_end"), ds.fmt(k["end"]) or "—"),
        (t("k_rollback"), ds.fmt(k["no_return"]) or "—"),
        (t("k_overrun"), f"{k['overrun_min'] / 60:.1f} h" if k["overrun_min"] else "—"),
        (t("k_critical"), str(k["critical"])),
        (t("k_keypoints"), str(k["keypoints"])),
        (t("k_load"), f"{k['hours']} h"),
        ("Chef(s) de projet" if ds.lang == "fr" else "Project lead(s)", ", ".join(ds.leads) or "—"),
    ]
    w(f"<h3>{esc(t('s_summary'))}</h3><table class='facts'>")
    for label, value in facts:
        hot = label == t("k_overrun") and k["overrun_min"]
        w(f"<tr><td>{esc(label)}</td><td class='{'late' if hot else ''}'>{esc(value)}</td></tr>")
    w("</table></div></div>")
    w("</section>")

    # 2. Intervenants, équipes, priorités
    w(f"<section><h2>{esc(t('s_person'))} · {esc(t('s_team'))}</h2><div class='grid'><div>")
    _group_table(ds, w, ds.by_person, t("t_person"))
    w("</div><div>")
    _group_table(ds, w, ds.by_team, t("t_team"))
    w(f"<h3>{esc(t('s_cross'))}</h3>")
    w(f'<table class="t"><thead><tr><th>{esc(t("t_priority"))}</th>')
    for s in STATUSES:
        w(f'<th class="c">{esc(ds.status_label(s))}</th>')
    w(f'<th class="c">{esc(t("t_total"))}</th></tr></thead><tbody>')
    for pr in (*PRIORITIES, ""):
        row = ds.cross[pr]
        w(f"<tr><td>{_priority(ds, pr) if pr else esc(t('t_none_priority'))}</td>")
        for s in STATUSES:
            w(f"<td class='c'>{row[s] or ''}</td>")
        w(f"<td class='c'><b>{sum(row.values())}</b></td></tr>")
    w("</tbody></table></div></div></section>")

    # 3. Points d'attention et jalons
    w(f"<section><h2>{esc(t('s_attention'))}</h2>")
    if not ds.alerts:
        w(f"<p class='muted'>{esc(t('t_empty'))}</p>")
    else:
        w(
            f'<table class="t"><thead><tr><th>{esc(t("c_wbs"))}</th><th>{esc(t("c_title"))}</th>'
            f"<th>{esc(t('c_phase'))}</th><th>{esc(t('c_status'))}</th><th>{esc(t('c_due'))}</th>"
            f'<th class="num">{esc(t("c_late_days"))}</th><th>{esc(t("c_assignees"))}</th>'
            f"<th>{esc(t('t_reason'))}</th></tr></thead><tbody>"
        )
        for r, why in ds.alerts[:60]:
            late = f"{r.late_days:.1f}" if r.late else ""
            w(
                f"<tr><td>{esc(r.wbs)}</td><td>{_swatch(r.color)}<b>{esc(r.title)}</b></td>"
                f"<td>{esc(r.phase or '')}</td>"
                f"<td>{pill(ds, r.status)}</td><td>{esc(ds.fmt(r.due))}</td><td class='num late'>{late}</td>"
                f"<td>{esc(', '.join(r.assignees))}</td><td class='why'>{esc(' · '.join(why))}</td></tr>"
            )
        w("</tbody></table>")
        if len(ds.alerts) > 60:
            w(f"<p class='note'>{esc(t('t_more', n=len(ds.alerts) - 60))}</p>")
    if ds.milestones:
        w(f"<h3>{esc(t('s_milestones'))}</h3>")
        w(
            f'<table class="t"><thead><tr><th>{esc(t("c_wbs"))}</th><th>{esc(t("c_title"))}</th>'
            f"<th>{esc(t('c_start'))}</th><th>{esc(t('c_due'))}</th><th>{esc(t('c_status'))}</th>"
            f"<th>{esc(t('c_no_return'))}</th></tr></thead><tbody>"
        )
        for r in ds.milestones:
            w(
                f"<tr><td>{esc(r.wbs)}</td><td>{esc(r.title)}</td><td>{esc(ds.fmt(r.start))}</td>"
                f"<td>{esc(ds.fmt(r.due))}</td><td>{pill(ds, r.status)}</td>"
                f"<td>{esc(t('t_yes') if r.node.is_no_return else '')}</td></tr>"
            )
        w("</tbody></table>")
    w("</section>")

    # 3 bis. Procès-verbal de recette
    _acceptance(ds, w)

    # 4. Planning
    frame = gantt_frame(ds)
    if frame is not None:
        rows = frame.rows
        for i in range(0, len(rows), GANTT_ROWS_PER_PAGE):
            part = rows[i : i + GANTT_ROWS_PER_PAGE]
            w(
                f"<section><h2>{esc(t('s_gantt'))}"
                f"{f' ({i // GANTT_ROWS_PER_PAGE + 1})' if len(rows) > GANTT_ROWS_PER_PAGE else ''}</h2>"
            )
            w(f"<p class='note'>{esc(t('gantt_note'))}</p><div class='figure'>{gantt_svg(ds, frame, part)}</div>")
            w("</section>")

    if ds.costs:
        _costs(ds, w)

    # 5. Risques
    w(f"<section><h2>{esc(t('s_risks'))}</h2>")
    if not ds.risks:
        w(f"<p class='muted'>{esc(t('r_none'))}</p>")
    else:
        w(
            f"<div class='grid'><div style='flex:0 0 230pt'><div class='figure'>{risk_matrix_svg(ds, 300)}</div></div>"
            "<div>"
        )
        w(
            f'<table class="t"><thead><tr><th>{esc(t("r_title"))}</th><th>{esc(t("r_state"))}</th>'
            f'<th class="c">{esc(t("r_proba"))[:5]}.</th><th class="c">{esc(t("r_impact"))}</th>'
            f'<th class="c">{esc(t("r_level"))}</th><th>{esc(t("r_owner"))}</th><th>{esc(t("r_notes"))}</th>'
            "</tr></thead><tbody>"
        )
        for r in ds.risks[:40]:
            color = RISK_COLORS[r["level"]]
            w(
                f"<tr><td><b>{esc(r['title'])}</b><div class='note'>{esc(t('r_' + r['category']))}</div></td>"
                f"<td>{esc(t('r_' + r['state']))}</td><td class='c'>{r['p']}</td><td class='c'>{r['i']}</td>"
                f"<td class='c'><span class='pill' style='background:{color};color:{on(color)}'>"
                f"{esc(t('r_lvl' + str(r['level'])))}</span></td><td>{esc(r['owner'] or '')}</td>"
                f"<td>{esc(clip(r['notes'] or '', 220))}</td></tr>"
            )
        w("</tbody></table></div></div>")
    w("</section>")

    # 6. Carte
    svg = map_svg(ds)
    if svg:
        w(
            f"<section><h2>{esc(t('s_map'))}</h2><p class='note'>{esc(t('map_note'))}</p>"
            f"<div class='figure'>{svg}</div></section>"
        )

    # 7. Tâches (colonnes de la vue)
    cols = ds.columns
    w(f"<section><h2>{esc(t('s_tasks'))}</h2><p class='scope'>{esc(ds.scope_text())}</p>")
    w('<table class="t"><thead><tr>')
    for c in cols:
        cls = " class='num'" if c in ("n", "duration", "elapsed", "late_days", "slack", "weight", "blocking") else ""
        w(f"<th{cls}>{esc(t('c_' + c))}</th>")
    w("</tr></thead><tbody>")
    for r in ds.rows[:TASK_ROWS_LIMIT]:
        cls = "ph" if r.kind == "phase" else "par" if not r.leaf else ""
        w(f"<tr class='{cls}'>")
        for c in cols:
            w(_cell(ds, r, c))
        w("</tr>")
    w("</tbody></table>")
    if len(ds.rows) > TASK_ROWS_LIMIT:
        w(f"<p class='note'>{esc(t('t_more', n=len(ds.rows) - TASK_ROWS_LIMIT))}</p>")
    w("</section>")

    # 8. Décisions attendues
    w(f"<section><h2>{esc(t('s_decisions'))}</h2><p class='note'>{esc(t('decisions_hint'))}</p>")
    w(
        f'<table class="t decide"><thead><tr><th style="width:5%">#</th><th style="width:55%">{esc(t("t_decision"))}'
        f'</th><th style="width:20%">{esc(t("t_owner"))}</th><th>{esc(t("t_deadline"))}</th></tr></thead><tbody>'
    )
    for i in range(1, 9):
        w(f"<tr><td>{i}</td><td></td><td></td><td></td></tr>")
    w("</tbody></table></section></body></html>")
    return "".join(out)


ACC_COLORS = {"a_recetter": "#b45309", "valide": "#15803d", "reserves": "#a16207", "refuse": "#b91c1c"}


def _acceptance(ds: Dataset, w: Any) -> None:
    pv = ds.acceptance
    if not pv["items"]:
        return
    t = ds.t
    w(f"<section><h2>{esc(t('s_acceptance'))}</h2><p class='note'>{esc(t('acc_counts', **pv['counts']))}</p>")
    w(
        f'<table class="t"><thead><tr><th>{esc(t("acc_scope"))}</th><th>{esc(t("acc_state"))}</th>'
        f"<th>{esc(t('acc_requested'))}</th><th>{esc(t('acc_validators'))}</th><th>{esc(t('acc_decided'))}</th>"
        f"<th>{esc(t('acc_comment'))}</th></tr></thead><tbody>"
    )
    for it in pv["items"]:
        color = ACC_COLORS.get(it["state"], "#6b7280")
        rnd = f"<div class='note'>{esc(t('acc_round', n=it['round']))}</div>" if it["round"] > 1 else ""
        opened = sum(1 for r in it["reserves"] if not r["lifted_at"])
        extra = f"<div class='note late'>{esc(t('acc_open', n=opened))}</div>" if opened else ""
        req = esc(it["requested_by"] or "")
        if it["requested_at"]:
            req += f"<div class='note'>{esc(ds.fmt(datetime.fromisoformat(it['requested_at'])))}</div>"
        dec = esc(it["decided_by"] or "")
        if it["decided_at"]:
            dec += f"<div class='note'>{esc(ds.fmt(datetime.fromisoformat(it['decided_at'])))}</div>"
        w(
            f"<tr><td><b>{esc(it['scope'] or t('acc_whole'))}</b></td>"
            f"<td><span class='pill' style='background:{color};color:#fff'>{esc(t('acc_' + it['state']))}</span>"
            f"{rnd}{extra}</td><td>{req}</td>"
            f"<td>{esc(', '.join(it['validators']) or t('acc_validators_default'))}</td><td>{dec}</td>"
            f"<td>{esc(clip(it['decision_comment'] or it['request_note'] or '', 260))}</td></tr>"
        )
    w("</tbody></table>")
    reserves = [(it, r) for it in pv["items"] for r in it["reserves"]]
    if reserves:
        w(f"<h3>{esc(t('acc_reserves_title'))}</h3>")
        w(
            f'<table class="t"><thead><tr><th>{esc(t("acc_scope"))}</th><th>{esc(t("acc_reserve"))}</th>'
            f"<th>{esc(t('acc_severity'))}</th><th>{esc(t('acc_due'))}</th><th>{esc(t('acc_lifted'))}</th>"
            "</tr></thead><tbody>"
        )
        for it, r in reserves:
            lifted = "<span class='late'>○</span>"
            if r["lifted_at"]:
                lifted = esc(ds.fmt(datetime.fromisoformat(r["lifted_at"])))
                lifted += f"<div class='note'>{esc(r['lifted_by'] or '')}</div>"
            due = ds.fmt(datetime.fromisoformat(r["due_at"]), False) if r["due_at"] else ""
            w(
                f"<tr><td>{esc(it['scope'] or t('acc_whole'))}</td><td>{esc(r['label'])}</td>"
                f"<td>{esc(t('acc_' + r['severity']))}</td><td>{esc(due)}</td><td>{lifted}</td></tr>"
            )
        w("</tbody></table>")
    w("</section>")


def _group_table(ds: Dataset, w: Any, groups: list, label: str) -> None:
    t = ds.t
    w(
        f'<table class="t"><thead><tr><th>{esc(label)}</th><th class="num">{esc(t("t_tasks"))}</th>'
        f'<th style="width:26%">{esc(t("t_status"))}</th><th style="width:22%">{esc(t("t_pct_done"))}</th>'
        f'<th class="num">{esc(t("k_late"))}</th><th class="num">{esc(t("t_hours"))}</th></tr></thead><tbody>'
    )
    for g in groups:
        w(
            f"<tr><td>{esc(g.label)}</td><td class='num'>{g.tasks}</td><td>{_stack(ds, g.by_status)}</td>"
            f"<td>{_bar(g.done_pct)}</td><td class='num{' late' if g.late else ''}'>{g.late}</td>"
            f"<td class='num'>{g.minutes / 60:.1f}</td></tr>"
        )
    w("</tbody></table>")


def _swatch(color: str | None) -> str:
    """Pastille de la couleur de repérage, devant le nom de la tâche ou de la phase."""
    if not color:
        return ""
    return f"<span class='dot' style='background:{safe_color(color)}'></span>"


def _cell(ds: Dataset, r: Any, c: str) -> str:
    if c == "status":
        return f"<td>{pill(ds, r.status)}</td>"
    if c == "pct":
        return f"<td style='width:70pt'>{_bar(r.pct)}</td>"
    if c == "priority":
        return f"<td>{_priority(ds, r.priority)}</td>"
    if c == "title":
        pad = min(r.depth, 8) * 9
        return f"<td class='title' style='padding-left:{4 + pad}pt'>{_swatch(r.color)}{esc(r.title)}</td>"
    if c == "color":
        return f"<td>{_swatch(r.color)}{esc(r.color or '')}</td>"
    if c == "late_days":
        return f"<td class='num late'>{esc(cell_text(ds, r, c))}</td>"
    if c == "due" and r.late:
        return f"<td class='late'>{esc(cell_text(ds, r, c))}</td>"
    if c == "description":
        return f"<td>{esc(clip(r.node.description or '', 300))}</td>"
    num = c in ("n", "duration", "elapsed", "slack", "weight", "blocking")
    return f"<td{' class=num' if num else ''}>{esc(cell_text(ds, r, c))}</td>"


def _costs(ds: Dataset, w) -> None:
    """Module Coûts : chiffres clés, par phase et par personne."""
    from ..costs import fmt

    t, c = ds.t, ds.costs
    tot = c["totals"]

    def m(v):
        return esc(fmt(v, c["currency"], ds.lang))

    w(f"<section><h2>{esc(t('s_costs'))}</h2><p class='note'>{esc(t('co_note', cur=c['currency']))}</p>")
    facts = [
        (t("co_budget"), m(tot["budget"]) if tot["budget"] is not None else esc(t("co_state_sans_budget"))),
        (t("co_planned"), m(tot["planned"])),
        (t("co_actual"), m(tot["actual"])),
        (t("co_forecast"), m(tot["forecast"])),
        (t("co_variance"), m(tot["variance"])),
    ]
    if tot["consumed_pct"] is not None:
        facts.append((t("co_consumed"), f"{tot['consumed_pct']} %"))
    facts.append((t("co_state"), esc(t("co_state_" + tot["state"]))))
    w("<div class='grid'><div><table class='facts'>")
    for label, value in facts:
        hot = label == t("co_state") and tot["state"] == "depasse"
        w(f"<tr><td>{esc(label)}</td><td class='{'late' if hot else ''}'>{value}</td></tr>")
    w("</table></div><div>")
    if c["phases"]:
        w(
            f'<table class="t"><thead><tr><th>{esc(t("co_phase"))}</th><th class="c">{esc(t("co_planned"))}</th>'
            f'<th class="c">{esc(t("co_actual"))}</th><th class="c">{esc(t("co_variance"))}</th></tr></thead><tbody>'
        )
        for ph in c["phases"]:
            hot = "late" if ph["variance"] > 0.005 else ""
            w(
                f"<tr><td>{esc(ph['title'])}</td><td class='c'>{m(ph['planned'])}</td>"
                f"<td class='c'>{m(ph['actual'])}</td><td class='c {hot}'>{m(ph['variance'])}</td></tr>"
            )
        w("</tbody></table>")
    if c["people"]:
        w(
            f'<h3>{esc(t("co_by_person"))}</h3><table class="t"><thead><tr><th>{esc(t("co_person"))}</th>'
            f'<th class="c">{esc(t("co_hours_planned"))}</th><th class="c">{esc(t("co_hours_actual"))}</th>'
            f'<th class="c">{esc(t("co_planned"))}</th><th class="c">{esc(t("co_actual"))}</th></tr></thead><tbody>'
        )
        for p in c["people"][:20]:
            w(
                f"<tr><td>{esc(p['name'])}</td><td class='c'>{p['hours_planned']:g}</td>"
                f"<td class='c'>{p['hours_actual']:g}</td><td class='c'>{m(p['planned'])}</td>"
                f"<td class='c'>{m(p['actual'])}</td></tr>"
            )
        w("</tbody></table>")
    if c["missing_rates"]:
        w(f"<p class='note'>{esc(t('co_missing', names=', '.join(c['missing_rates'])))}</p>")
    w("</div></div></section>")


def build(ds: Dataset) -> bytes:
    return report.render_pdf(render(ds))
