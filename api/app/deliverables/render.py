"""Du modèle au document : champs remplis, puis Markdown simple découpé en blocs.

Le Markdown reconnu est volontairement réduit, pour que le même document sorte à l'identique en
PDF et en Word :
- titres « # », « ## », « ### » ;
- paragraphes (lignes qui se suivent), listes « - » ou « 1. » (deux espaces par niveau) ;
- citation « > », qui sert d'encadré ;
- tableaux « | a | b | » avec leur ligne « |---|---| » ;
- « --- » pour un filet ;
- dans le texte : **gras**, *italique*, `code`.

Les champs {{…}} sont remplacés en une seule passe : un texte saisi qui contient lui-même « {{ »
n'est jamais relu comme un champ. Un champ inconnu reste visible entre crochets, et la liste des
champs inconnus est renvoyée pour que l'éditeur la signale.

Un document rendu est une liste de blocs JSON. C'est ce qu'on fige à la livraison.
"""

import re
from dataclasses import dataclass, field

from .context import Ctx, tr

MAX_BODY = 100_000
FIELD = re.compile(r"\{\{\s*([a-z_:.]{1,60})\s*\}\}")
BLOCK_LINE = re.compile(r"^\s*\{\{\s*(carte|saut_de_page|tableau:[a-z_]{1,40})\s*\}\}\s*$")
SENTINEL = re.compile(r"^\x00B(\d+)\x00$")
HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
BULLET = re.compile(r"^(\s*)[-*•]\s+(.*)$")
NUMBERED = re.compile(r"^(\s*)\d{1,3}[.)]\s+(.*)$")
TABLE_SEP = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
INLINE = re.compile(r"(\*\*[^*]+?\*\*|\*[^*\s][^*]*?\*|`[^`]+`)")


@dataclass
class Rendered:
    blocks: list[dict]
    unknown: list[str] = field(default_factory=list)


def _cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def fill(body: str, ctx: Ctx) -> tuple[str, list[dict], list[str]]:
    """Remplace les champs. Les blocs (tableaux, carte, saut de page) deviennent des repères."""
    blocks: list[dict] = []
    unknown: list[str] = []
    none = tr(ctx.lang)["none"]
    lines = []
    for line in body[:MAX_BODY].replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = BLOCK_LINE.match(line)
        if m:
            key = m.group(1)
            if key == "saut_de_page":
                blocks.append({"t": "page"})
            elif key == "carte":
                blocks.append({"t": "outline", "items": [list(x) for x in ctx.outline]})
            elif key in ctx.tables:
                tb = ctx.tables[key]
                blocks.append({"t": "table", "h": tb.headers, "r": tb.rows, "w": tb.widths})
            else:
                unknown.append(key)
                blocks.append({"t": "p", "x": f"[{key} ?]"})
            lines.append(f"\x00B{len(blocks) - 1}\x00")
            continue
        lines.append(line)

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key in ctx.values:
            return ctx.values[key] or none
        if key in ctx.texts:
            return ctx.texts[key].strip() or none
        if key not in unknown:
            unknown.append(key)
        return f"[{key} ?]"

    text = FIELD.sub(sub, "\n".join(lines))
    return text, blocks, unknown


def parse(text: str, prepared: list[dict] | None = None) -> list[dict]:
    """Découpe le texte (champs déjà remplis) en blocs."""
    prepared = prepared or []
    out: list[dict] = []
    para: list[str] = []
    items: list[list] = []
    kind = ""

    def flush_para() -> None:
        if para:
            out.append({"t": "p", "x": " ".join(s.strip() for s in para)})
            para.clear()

    def flush_list() -> None:
        nonlocal kind
        if items:
            out.append({"t": kind, "items": [list(i) for i in items]})
            items.clear()
        kind = ""

    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        raw = line.rstrip()
        s = raw.strip()
        m = SENTINEL.match(s)
        if m:
            flush_para()
            flush_list()
            out.append(prepared[int(m.group(1))])
            i += 1
            continue
        if not s:
            flush_para()
            flush_list()
            i += 1
            continue
        h = HEADING.match(s)
        if h:
            flush_para()
            flush_list()
            out.append({"t": "h", "l": len(h.group(1)), "x": h.group(2).strip()})
            i += 1
            continue
        if s in ("---", "***", "___"):
            flush_para()
            flush_list()
            out.append({"t": "hr"})
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1].strip()):
            flush_para()
            flush_list()
            head = _cells(s)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = _cells(lines[i])
                rows.append((cells + [""] * len(head))[: len(head)])
                i += 1
            out.append({"t": "table", "h": head, "r": rows, "w": None})
            continue
        if s.startswith(">"):
            flush_para()
            flush_list()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append({"t": "quote", "x": " ".join(q for q in quote if q)})
            continue
        b = BULLET.match(raw)
        n = NUMBERED.match(raw) if not b else None
        if b or n:
            flush_para()
            wanted = "ul" if b else "ol"
            if kind and kind != wanted:
                flush_list()
            kind = wanted
            mm = b or n
            level = min(len(mm.group(1).replace("\t", "  ")) // 2, 4)
            items.append([level, mm.group(2).strip()])
            i += 1
            continue
        if items:
            # Ligne qui suit un élément de liste sans tiret : elle le continue
            items[-1][1] += " " + s
            i += 1
            continue
        para.append(s)
        i += 1
    flush_para()
    flush_list()
    return out


def render(body: str, ctx: Ctx) -> Rendered:
    text, prepared, unknown = fill(body, ctx)
    return Rendered(parse(text, prepared), unknown)


def runs(text: str) -> list[tuple[str, str]]:
    """Texte d'un bloc découpé en morceaux : ("", texte), ("b", gras), ("i", italique), ("c", code)."""
    out: list[tuple[str, str]] = []
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            out.append(("", text[pos : m.start()]))
        tok = m.group(0)
        if tok.startswith("**"):
            out.append(("b", tok[2:-2]))
        elif tok.startswith("`"):
            out.append(("c", tok[1:-1]))
        else:
            out.append(("i", tok[1:-1]))
        pos = m.end()
    if pos < len(text):
        out.append(("", text[pos:]))
    return out


def headings(blocks: list[dict]) -> list[tuple[int, str]]:
    return [(b["l"], b["x"]) for b in blocks if b.get("t") == "h"]
