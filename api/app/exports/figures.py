"""Figures des exports : anneau des statuts, Gantt, matrice des risques et carte.

Le dossier PDF les reçoit en SVG (WeasyPrint les dessine en vectoriel). La présentation
PowerPoint réutilise les mêmes calculs de géométrie (map_layout, gantt_frame) pour poser des
formes natives, modifiables dans PowerPoint.
"""

import html
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from .data import RISK_COLORS, STATUSES, Dataset, Row
from .xlsx import mix, on, safe_color

TILE_W, TILE_H, GAP_X, GAP_Y = 220, 64, 120, 16


def esc(v: object) -> str:
    return html.escape(str(v), quote=True)


def clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# --- Anneau des statuts ------------------------------------------------------------------


def donut(ds: Dataset, size: int = 170) -> str:
    counts = ds.kpi["by_status"]
    total = sum(counts.values())
    r, w = size / 2 - 8, 26
    cx = cy = size / 2
    parts = []
    if total == 0:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r - w / 2}" fill="none" stroke="#e5e7eb" stroke-width="{w}"/>')
    else:
        start = -math.pi / 2
        for s in STATUSES:
            v = counts[s]
            if not v:
                continue
            ang = 2 * math.pi * v / total
            color = safe_color(ds.status_color(s))
            if v == total:
                parts.append(
                    f'<circle cx="{cx}" cy="{cy}" r="{r - w / 2}" fill="none" stroke="{color}" stroke-width="{w}"/>'
                )
                break
            rr = r - w / 2
            x1, y1 = cx + rr * math.cos(start), cy + rr * math.sin(start)
            x2, y2 = cx + rr * math.cos(start + ang), cy + rr * math.sin(start + ang)
            large = 1 if ang > math.pi else 0
            parts.append(
                f'<path d="M{x1:.2f},{y1:.2f} A{rr:.2f},{rr:.2f} 0 {large} 1 {x2:.2f},{y2:.2f}" fill="none" '
                f'stroke="{color}" stroke-width="{w}"/>'
            )
            start += ang
    pct = ds.kpi["pct"]
    parts.append(
        f'<text x="{cx}" y="{cy + 2}" text-anchor="middle" font-size="26" font-weight="700" '
        f'fill="#111827">{pct}%</text>'
        f'<text x="{cx}" y="{cy + 20}" text-anchor="middle" font-size="9" fill="#6b7280">{esc(ds.t("k_progress"))}'
        "</text>"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
        + "".join(parts)
        + "</svg>"
    )


# --- Gantt ---------------------------------------------------------------------------------


@dataclass
class GanttFrame:
    rows: list[Row]
    lo: datetime
    hi: datetime
    ticks: list[tuple[datetime, str]]

    def x(self, dt: datetime, width: float) -> float:
        span = (self.hi - self.lo).total_seconds() or 1
        return (dt - self.lo).total_seconds() / span * width


def gantt_frame(ds: Dataset, rows: list[Row] | None = None) -> GanttFrame | None:
    rows = [r for r in (rows if rows is not None else ds.rows) if r.start and r.end]
    if not rows:
        return None
    lo = min(r.start for r in rows)
    hi = max(r.end for r in rows)
    k = ds.kpi
    for extra in (k.get("window_start"), k.get("window_end")):
        if extra and lo - timedelta(days=3) <= extra <= hi + timedelta(days=3):
            lo, hi = min(lo, extra), max(hi, extra)
    span = hi - lo or timedelta(hours=1)
    pad = span * 0.02
    lo, hi = lo - pad, hi + pad
    # Graduations : heures, jours ou semaines selon la durée couverte
    total_h = (hi - lo).total_seconds() / 3600
    local_lo = lo.astimezone(ds.tz)
    if total_h <= 36:
        step, fmt = timedelta(hours=2 if total_h <= 18 else 4), "%H:%M"
        first = local_lo.replace(minute=0, second=0, microsecond=0)
    elif total_h <= 24 * 20:
        step, fmt = timedelta(days=1 if total_h <= 24 * 10 else 2), "%d/%m"
        first = local_lo.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        step, fmt = timedelta(days=7), "%d/%m"
        first = local_lo.replace(hour=0, minute=0, second=0, microsecond=0)
        first -= timedelta(days=first.weekday())
    ticks = []
    cur = first
    while cur <= hi and len(ticks) < 60:
        if cur >= lo:
            ticks.append((cur, cur.strftime(fmt)))
        cur += step
    return GanttFrame(rows=rows, lo=lo, hi=hi, ticks=ticks)


def gantt_svg(ds: Dataset, frame: GanttFrame, rows: list[Row], width: int = 1040, label_w: int = 300) -> str:
    row_h, head = 17, 24
    chart_w = width - label_w
    height = head + row_h * len(rows) + 6
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'font-family="DejaVu Sans, sans-serif">'
    ]
    k = ds.kpi
    ws_, we_ = k.get("window_start"), k.get("window_end")
    if ws_ and we_:
        a, b = max(ws_, frame.lo), min(we_, frame.hi)
        if b > a:
            xa, xb = label_w + frame.x(a, chart_w), label_w + frame.x(b, chart_w)
            out.append(
                f'<rect x="{xa:.1f}" y="{head}" width="{xb - xa:.1f}" height="{height - head}" '
                f'fill="{mix(safe_color(ds.accent), "#ffffff", 0.88)}"/>'
            )
            out.append(
                f'<text x="{xa + 3:.1f}" y="{head - 13}" font-size="8" fill="#6b7280">{esc(ds.t("t_window"))}</text>'
            )
    for when, text in frame.ticks:
        x = label_w + frame.x(when, chart_w)
        out.append(
            f'<line x1="{x:.1f}" y1="{head - 4}" x2="{x:.1f}" y2="{height}" stroke="#e5e7eb" stroke-width="0.6"/>'
        )
        out.append(f'<text x="{x + 2:.1f}" y="{head - 6}" font-size="8" fill="#6b7280">{esc(text)}</text>')
    for i, r in enumerate(rows):
        y = head + i * row_h
        if i % 2 == 0:
            out.append(f'<rect x="0" y="{y}" width="{width}" height="{row_h}" fill="#f9fafb"/>')
        weight = "700" if not r.leaf else "400"
        indent = 4 + min(r.depth, 6) * 9
        if r.color:
            out.append(f'<rect x="0" y="{y + 2}" width="3" height="{row_h - 4}" fill="{safe_color(r.color)}"/>')
        out.append(
            f'<text x="{indent}" y="{y + 12}" font-size="8.5" font-weight="{weight}" fill="#1f2933">'
            f"{esc(r.wbs)}  {esc(clip(r.title, 46 - min(r.depth, 6) * 2))}</text>"
        )
        xa = label_w + frame.x(r.start, chart_w)
        xb = label_w + frame.x(r.end, chart_w)
        if r.kind == "jalon" or xb - xa < 0.5:
            cx, cy = xa, y + row_h / 2
            out.append(
                f'<path d="M{cx:.1f},{cy - 5} L{cx + 5:.1f},{cy} L{cx:.1f},{cy + 5} L{cx - 5:.1f},{cy} Z" '
                f'fill="{"#dc2626" if r.critical else "#111827"}"/>'
            )
            continue
        if not r.leaf:
            out.append(f'<rect x="{xa:.1f}" y="{y + 6}" width="{max(xb - xa, 1):.1f}" height="5" fill="#475569"/>')
            continue
        color = safe_color(ds.status_color(r.status))
        out.append(
            f'<rect x="{xa:.1f}" y="{y + 3}" width="{max(xb - xa, 2):.1f}" height="{row_h - 6}" rx="2" '
            f'fill="{mix(color, "#ffffff", 0.55)}" stroke="{"#dc2626" if r.critical else color}" '
            f'stroke-width="{"1.4" if r.critical else "0.8"}"/>'
        )
        if r.pct:
            out.append(
                f'<rect x="{xa:.1f}" y="{y + 3}" width="{max((xb - xa) * r.pct / 100, 1):.1f}" '
                f'height="{row_h - 6}" rx="2" fill="{color}"/>'
            )
    now = ds.now
    if frame.lo <= now <= frame.hi:
        x = label_w + frame.x(now, chart_w)
        out.append(f'<line x1="{x:.1f}" y1="{head - 4}" x2="{x:.1f}" y2="{height}" stroke="#dc2626" stroke-width="1"/>')
        out.append(
            f'<text x="{x + 2:.1f}" y="{height - 3}" font-size="7.5" fill="#dc2626">{esc(ds.t("t_today"))}</text>'
        )
    out.append("</svg>")
    return "".join(out)


# --- Matrice des risques -------------------------------------------------------------------


def risk_matrix_svg(ds: Dataset, size: int = 300) -> str:
    cell = (size - 30) / 5
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}" '
        'font-family="DejaVu Sans, sans-serif">'
    ]
    for pv in range(1, 6):
        for iv in range(1, 6):
            score = pv * iv
            level = 3 if score >= 15 else 2 if score >= 10 else 1 if score >= 5 else 0
            x = 30 + (iv - 1) * cell
            y = (5 - pv) * cell
            out.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell - 2:.1f}" height="{cell - 2:.1f}" rx="3" '
                f'fill="{mix(RISK_COLORS[level], "#ffffff", 0.55)}"/>'
            )
            n = sum(1 for r in ds.risks if r["p"] == pv and r["i"] == iv and r["state"] != "clos")
            if n:
                out.append(f'<circle cx="{x + cell / 2 - 1:.1f}" cy="{y + cell / 2 - 1:.1f}" r="12" fill="#111827"/>')
                out.append(
                    f'<text x="{x + cell / 2 - 1:.1f}" y="{y + cell / 2 + 3:.1f}" font-size="11" '
                    f'font-weight="700" text-anchor="middle" fill="#ffffff">{n}</text>'
                )
    for i in range(1, 6):
        out.append(
            f'<text x="{30 + (i - 0.5) * cell:.1f}" y="{size - 14}" font-size="9" text-anchor="middle" '
            f'fill="#4b5563">{i}</text>'
        )
        out.append(
            f'<text x="18" y="{(5 - i + 0.5) * cell + 3:.1f}" font-size="9" text-anchor="middle" '
            f'fill="#4b5563">{i}</text>'
        )
    out.append(
        f'<text x="{30 + 2.5 * cell:.1f}" y="{size - 2}" font-size="9" text-anchor="middle" fill="#111827">'
        f"{esc(ds.t('r_impact'))} →</text>"
    )
    out.append(
        f'<text x="7" y="{2.5 * cell:.1f}" font-size="9" text-anchor="middle" fill="#111827" '
        f'transform="rotate(-90 7 {2.5 * cell:.1f})">{esc(ds.t("r_proba"))} →</text>'
    )
    out.append("</svg>")
    return "".join(out)


# --- Carte ---------------------------------------------------------------------------------


def map_layout(ds: Dataset) -> dict[uuid.UUID, tuple[float, float, float, float]]:
    """Position de chaque tuile (x, y, largeur, hauteur), celle de l'application si elle est connue."""
    rows = ds.rows
    if rows and all(r.node.x is not None and r.node.y is not None for r in rows):
        return {r.id: (float(r.node.x), float(r.node.y), TILE_W, TILE_H) for r in rows}
    # Sinon : arbre horizontal, une colonne par niveau, comme « Réorganiser ».
    ids = {r.id for r in rows}
    kids: dict[uuid.UUID | None, list[Row]] = {}
    for r in rows:
        parent = r.node.parent_id if r.node.parent_id in ids else None
        kids.setdefault(parent, []).append(r)
    pos: dict[uuid.UUID, tuple[float, float, float, float]] = {}
    cursor = [0.0]

    def place(r: Row, depth: int) -> float:
        children = kids.get(r.id, [])
        x = depth * (TILE_W + GAP_X)
        if not children:
            y = cursor[0]
            cursor[0] += TILE_H + GAP_Y
        else:
            ys = [place(k, depth + 1) for k in children]
            y = (ys[0] + ys[-1]) / 2
        pos[r.id] = (x, y, TILE_W, TILE_H)
        return y

    for r in kids.get(None, []):
        place(r, 0)
        cursor[0] += GAP_Y
    return pos


def map_svg(ds: Dataset, max_w: int = 1040, max_h: int = 600) -> str:
    pos = map_layout(ds)
    if not pos:
        return ""
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    x0, y0 = min(xs) - 20, min(ys) - 20
    w = max(p[0] + p[2] for p in pos.values()) - x0 + 20
    h = max(p[1] + p[3] for p in pos.values()) - y0 + 20
    scale = min(max_w / w, max_h / h, 1.4)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale:.0f}" height="{h * scale:.0f}" '
        f'viewBox="{x0:.0f} {y0:.0f} {w:.0f} {h:.0f}" font-family="DejaVu Sans, sans-serif">'
    ]
    by_id = {r.id: r for r in ds.rows}
    for a, b, kind in ds.links:
        if a not in pos or b not in pos:
            continue
        ax, ay, aw, ah = pos[a]
        bx, by, bw, bh = pos[b]
        if kind == "tree":
            x1, y1, x2, y2 = ax + aw, ay + ah / 2, bx, by + bh / 2
            mid = (x1 + x2) / 2
            out.append(
                f'<path d="M{x1:.1f},{y1:.1f} C{mid:.1f},{y1:.1f} {mid:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" '
                'fill="none" stroke="#94a3b8" stroke-width="1.6"/>'
            )
        else:
            x1, y1, x2, y2 = ax + aw / 2, ay + ah, bx + bw / 2, by
            out.append(
                f'<path d="M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}" fill="none" stroke="#f59e0b" '
                'stroke-width="1.3" stroke-dasharray="5 4"/>'
            )
    accent = safe_color(ds.accent)
    for nid, (x, y, tw, th) in pos.items():
        r = by_id[nid]
        color = safe_color(ds.status_color(r.state))
        fill = mix(accent, "#ffffff", 0.82) if r.kind == "phase" else "#ffffff"
        if r.color:
            # Couleur de repérage : fond teinté, plus léger quand elle vient du parent.
            fill = mix(safe_color(r.color), "#ffffff", 0.8 if r.own_color else 0.9)
        out.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{tw}" height="{th}" rx="9" fill="{fill}" '
            f'stroke="{color}" stroke-width="{2.2 if r.critical and r.leaf else 1.4}"/>'
        )
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="6" height="{th}" rx="3" fill="{color}"/>')
        weight = "700" if r.kind == "phase" or not r.leaf else "600"
        out.append(
            f'<text x="{x + 14:.1f}" y="{y + 22:.1f}" font-size="12" font-weight="{weight}" fill="#111827">'
            f"{esc(clip(r.title, 28))}</text>"
        )
        sub = f"{ds.status_label(r.state)} · {r.pct} %"
        if r.assignees:
            sub += " · " + clip(", ".join(r.assignees), 18)
        out.append(f'<text x="{x + 14:.1f}" y="{y + 40:.1f}" font-size="9.5" fill="#4b5563">{esc(sub)}</text>')
        out.append(f'<rect x="{x + 14:.1f}" y="{y + th - 12:.1f}" width="{tw - 28}" height="4" rx="2" fill="#e5e7eb"/>')
        if r.pct:
            out.append(
                f'<rect x="{x + 14:.1f}" y="{y + th - 12:.1f}" width="{(tw - 28) * r.pct / 100:.1f}" height="4" '
                f'rx="2" fill="{color}"/>'
            )
    out.append("</svg>")
    return "".join(out)


def pill(ds: Dataset, status: str) -> str:
    color = safe_color(ds.status_color(status))
    return f'<span class="pill" style="background:{color};color:{on(color)}">{esc(ds.status_label(status))}</span>'
