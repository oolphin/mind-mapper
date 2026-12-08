// Couleurs de repérage des tâches, sous-tâches, jalons, phases et interventions.
//
// Une couleur est enregistrée telle quelle (#rrggbb). À l'écran, elle ne sert jamais de fond plein :
// elle est mélangée à la surface du thème (color-mix en CSS), ce qui garde le texte lisible en clair
// comme en sombre, quelle que soit la teinte choisie. Une tâche sans couleur prend celle de son
// parent le plus proche qui en a une, en plus discret : colorer une phase suffit à repérer toute
// sa branche.
//
// Ce fichier n'a pas de dépendance, pour être testé tel quel (tests/couleurs.test.ts).

/** Teintes proposées d'office. Les noms sont des phrases françaises, traduites à l'affichage. */
export const PALETTE: readonly { hex: string; name: string }[] = [
  { hex: "#dc2626", name: "Rouge" },
  { hex: "#ea580c", name: "Orange" },
  { hex: "#d97706", name: "Ambre" },
  { hex: "#65a30d", name: "Vert pomme" },
  { hex: "#16a34a", name: "Vert" },
  { hex: "#0d9488", name: "Sarcelle" },
  { hex: "#0891b2", name: "Cyan" },
  { hex: "#2563eb", name: "Bleu" },
  { hex: "#4f46e5", name: "Indigo" },
  { hex: "#9333ea", name: "Violet" },
  { hex: "#db2777", name: "Rose" },
  { hex: "#64748b", name: "Ardoise" },
];

const HEX = /^#[0-9a-f]{6}$/i;

/** Vrai pour une couleur que le serveur accepte (#rrggbb). */
export function isColor(v: unknown): v is string {
  return typeof v === "string" && HEX.test(v);
}

/** Couleur rangée comme le serveur la garde (minuscules), ou null si elle n'est pas valable. */
export function normalizeColor(v: string | null | undefined): string | null {
  const s = (v ?? "").trim().toLowerCase();
  if (HEX.test(s)) return s;
  // #abc → #aabbcc, pratique quand on colle une couleur courte
  if (/^#[0-9a-f]{3}$/.test(s)) return "#" + [...s.slice(1)].map((c) => c + c).join("");
  return null;
}

/** Nom de la teinte de la palette, ou null pour une couleur choisie librement. */
export function paletteName(hex: string | null | undefined): string | null {
  const h = normalizeColor(hex);
  return PALETTE.find((p) => p.hex === h)?.name ?? null;
}

export interface Tint {
  color: string;
  /** La couleur est celle de la tâche elle-même (false : elle vient d'un parent). */
  own: boolean;
  /** Tâche qui porte la couleur (elle-même ou le parent qui la donne). */
  from: string;
}

interface ColorNode { id: string; parent_id: string | null; color?: string | null }

/** Couleur affichée de chaque tâche : la sienne, sinon celle du parent le plus proche qui en a une. */
export function tints(nodes: readonly ColorNode[]): Map<string, Tint | null> {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const out = new Map<string, Tint | null>();
  for (const n of nodes) {
    if (out.has(n.id)) continue;
    // On monte jusqu'à une couleur (ou une tâche déjà résolue), puis on redescend en la donnant.
    // Montée bornée : une boucle dans les données ne doit pas figer la page.
    const chain: ColorNode[] = [];
    let cur: ColorNode | undefined = n;
    let found: Tint | null = null;
    for (let i = 0; cur && i < 200; i++) {
      if (out.has(cur.id)) {
        const done = out.get(cur.id) ?? null;
        found = done && { ...done, own: false };
        break;
      }
      const c = normalizeColor(cur.color);
      if (c) {
        out.set(cur.id, { color: c, own: true, from: cur.id });
        found = { color: c, own: false, from: cur.id };
        break;
      }
      chain.push(cur);
      cur = cur.parent_id ? byId.get(cur.parent_id) : undefined;
    }
    for (const c of chain) out.set(c.id, found);
  }
  return out;
}

/** Couleurs déjà utilisées dans l'intervention (hors palette), les plus fréquentes d'abord. */
export function usedColors(nodes: readonly ColorNode[], max = 6): string[] {
  const count = new Map<string, number>();
  const builtin = new Set(PALETTE.map((p) => p.hex));
  for (const n of nodes) {
    const c = normalizeColor(n.color);
    if (c && !builtin.has(c)) count.set(c, (count.get(c) ?? 0) + 1);
  }
  return [...count.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, max).map(([c]) => c);
}
