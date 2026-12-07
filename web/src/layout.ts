// Disposition automatique de la carte, sans React : testée par `npm test` (tests/disposition.test.ts).
//
// Arbre horizontal : une colonne par niveau, les sous-tâches d'un parent les unes sous les autres
// dans l'ordre de la carte, le parent centré sur elles. Chaque grappe occupe sa propre bande de
// hauteur, sans chevaucher la voisine : avec le tracé en tronc commun (edgeRoute.ts), aucun lien
// parent → sous-tâche ne croise un autre.

export type Pos = { x: number; y: number };
export type LayoutNode = { id: string; parent_id: string | null; position: number; x: number | null; y: number | null };

/** Largeur d'une colonne (tuile repliée) et écarts entre tuiles. L'écart horizontal laisse aux liens la place de se courber en douceur. */
export const COL = 220, GAP_X = 150, GAP_Y = 18;

/**
 * Place toutes les tuiles. heightOf donne la hauteur affichée de chaque tuile (tuile agrandie,
 * personnes affectées…) et widthOf sa largeur, pour que rien ne se recouvre.
 */
export function autoLayout<N extends LayoutNode>(
  all: N[], heightOf: (n: N) => number, widthOf: (n: N) => number = () => COL,
): Map<string, Pos> {
  const kids = new Map<string | null, N[]>();
  const ids = new Set(all.map((n) => n.id));
  for (const n of all) {
    const p = n.parent_id && ids.has(n.parent_id) ? n.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), n]);
  }
  for (const list of kids.values()) list.sort((a, b) => a.position - b.position);

  // Abscisse de chaque niveau : la colonne est aussi large que sa tuile la plus large.
  const depthOf = new Map<string, number>();
  const widest: number[] = [];
  const walk = (n: N, d: number, seen: Set<string>) => {
    if (seen.has(n.id)) return;
    seen.add(n.id);
    depthOf.set(n.id, d);
    widest[d] = Math.max(widest[d] ?? 0, widthOf(n));
    for (const k of kids.get(n.id) ?? []) walk(k, d + 1, seen);
  };
  const seen = new Set<string>();
  for (const r of kids.get(null) ?? []) walk(r, 0, seen);
  const colX: number[] = [];
  widest.forEach((_w, d) => { colX[d] = d === 0 ? 0 : colX[d - 1] + widest[d - 1] + GAP_X; });

  const pos = new Map<string, Pos>();
  let cursor = 0;
  /** Place une grappe à partir de cursor ; rend le milieu vertical de sa tuile de tête. */
  const place = (n: N): number => {
    const h = heightOf(n), top0 = cursor;
    const list = (kids.get(n.id) ?? []).filter((k) => depthOf.has(k.id));
    let mid: number;
    if (!list.length) {
      mid = cursor + h / 2;
      cursor += h + GAP_Y;
    } else {
      const mids = list.map(place);
      mid = (mids[0] + mids[mids.length - 1]) / 2;
      // Parent plus haut que ses sous-tâches : on descend la grappe pour qu'il ne déborde pas au-dessus.
      const over = top0 - (mid - h / 2);
      if (over > 0) {
        for (const id of subtree(n.id)) {
          if (id === n.id) continue;
          const p = pos.get(id);
          if (p) p.y += over;
        }
        mid += over;
        cursor += over;
      }
      cursor = Math.max(cursor, mid + h / 2 + GAP_Y);
    }
    pos.set(n.id, { x: colX[depthOf.get(n.id) ?? 0] ?? 0, y: Math.round(mid - h / 2) });
    return mid;
  };
  const subtree = (id: string): string[] => [id, ...(kids.get(id) ?? []).flatMap((k) => subtree(k.id))];
  for (const r of kids.get(null) ?? []) place(r);
  for (const p of pos.values()) p.y = Math.round(p.y);
  return pos;
}

/**
 * Une tuile déplacée à la main garde sa place. Les autres suivent leur parent : elles gardent
 * par rapport à lui le même décalage que dans la disposition automatique.
 */
export function placeAll<N extends LayoutNode>(
  all: N[], heightOf: (n: N) => number, widthOf?: (n: N) => number,
): Map<string, Pos> {
  const auto = autoLayout(all, heightOf, widthOf);
  const byId = new Map(all.map((n) => [n.id, n]));
  const out = new Map<string, Pos>();
  const resolving = new Set<string>();
  const resolve = (n: N): Pos => {
    const known = out.get(n.id);
    if (known) return known;
    let p: Pos;
    if (n.x !== null && n.y !== null) p = { x: n.x, y: n.y };
    else {
      const a = auto.get(n.id) ?? { x: 0, y: 0 };
      const parent = n.parent_id ? byId.get(n.parent_id) : undefined;
      if (!parent || resolving.has(parent.id)) p = a;
      else {
        resolving.add(n.id);
        const pp = resolve(parent), pa = auto.get(parent.id) ?? { x: 0, y: 0 };
        resolving.delete(n.id);
        p = { x: pp.x + a.x - pa.x, y: pp.y + a.y - pa.y };
      }
    }
    out.set(n.id, p);
    return p;
  };
  all.forEach(resolve);
  return out;
}
