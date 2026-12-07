/**
 * Liste collée sur une tâche : transforme un copier-coller (cellules Excel ou LibreOffice,
 * CSV, tableau Markdown, simple texte) en éléments de check-list.
 *
 * Une ligne = un élément. Les puces, numéros et cases « [ ] » / « [x] » sont retirés ; une
 * case cochée, ou une colonne « Fait » remplie, donne un élément déjà coché. Aucune dépendance,
 * pour être testé directement par node (tests/liste-collee.test.ts).
 */

export interface Sheet { name: string; rows: string[][] }
export interface Line { label: string; done: boolean; heading?: boolean }
/** Ce qu'on a trouvé dans le texte collé ou dans le fichier lu par le serveur. */
export interface Source { sheets: Sheet[]; lines: Line[] }
export interface Picked { label: string; done: boolean; blocking: boolean; heading?: boolean; cells?: string[] }
/**
 * column : colonne qui donne le libellé ; header : 1re ligne = en-têtes ; doneCol / blockCol : colonnes
 * « fait » et « bloquant » ; table : garder toutes les autres colonnes pour les afficher en tableau.
 */
export interface TableChoice { column: number; header: boolean; doneCol: number | null; blockCol: number | null; table: boolean }

export const MAX_LABEL = 300;
export const MAX_ITEMS = 500;

const BULLET = /^(?:[-*+•·▪▫◦‣⁃–—>»→]|\d{1,3}[.)](?=\s)|[a-zA-Z][.)](?=\s))\s*/;
const BOX = /^(?:\[( |x|X|v|V|✓|✔)\]|(☐|☑|☒|✅|□|■|✓|✔))\s*/;
const DONE_WORD = /^(x|v|✓|✔|☑|☒|✅|oui|yes|y|o|ok|fait|faite|done|termine|terminee|vrai|true|1)$/;

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

/** Valeur de cellule qui veut dire « fait » (x, oui, OK, ✓, terminé…). */
export function isDoneValue(v: string): boolean {
  return DONE_WORD.test(fold(v));
}

/** Retire puces, numéros et case à cocher d'une ligne ; done vaut null si la ligne n'avait pas de case. */
export function cleanLabel(raw: string): { label: string; done: boolean | null } {
  let s = raw.replace(/\s+/g, " ").trim();
  let done: boolean | null = null;
  for (let i = 0; i < 3; i++) {
    const before = s;
    const box = BOX.exec(s);
    if (box) {
      const mark = box[1] ?? box[2];
      done = mark !== " " && mark !== "☐" && mark !== "□";
      s = s.slice(box[0].length);
    } else if (BULLET.test(s)) {
      s = s.replace(BULLET, "");
    }
    if (s === before) break;
  }
  return { label: s.trim().slice(0, MAX_LABEL), done };
}

/** Découpe un texte délimité en lignes et cellules, guillemets compris (cellule Excel sur plusieurs lignes). */
export function splitDelimited(text: string, sep: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false, start = true;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
      continue;
    }
    if (c === '"' && start) { quoted = true; start = false; continue; }
    if (c === sep) { row.push(cell); cell = ""; start = true; continue; }
    if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = ""; start = true;
      continue;
    }
    cell += c;
    start = false;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows.map((r) => r.map((x) => x.trim())).filter((r) => r.some(Boolean));
}

function markdownTable(lines: string[]): string[][] | null {
  if (lines.length < 2 || !lines.every((l) => /^\|.*\|$/.test(l))) return null;
  return lines
    .filter((l) => !/^\|[\s:|-]+\|$/.test(l))
    .map((l) => l.slice(1, -1).split("|").map((c) => c.trim()));
}

/** Analyse un texte collé : tableau (tabulations, points-virgules, Markdown) ou liste de lignes. */
export function parsePasted(text: string): Source {
  const norm = text.replace(/\r\n?/g, "\n");
  const filled = norm.split("\n").map((l) => l.trim()).filter(Boolean);
  if (!filled.length) return { sheets: [], lines: [] };
  const md = markdownTable(filled);
  if (md) return { sheets: [{ name: "", rows: md }], lines: [] };
  const tabbed = filled.filter((l) => l.includes("\t")).length;
  if (tabbed && tabbed >= 0.8 * filled.length) {
    let rows = splitDelimited(norm, "\t");
    // Une seule ligne de cellules (sélection horizontale) : une cellule = un élément.
    if (rows.length === 1) rows = rows[0].filter(Boolean).map((c) => [c]);
    return { sheets: [{ name: "", rows }], lines: [] };
  }
  const semis = filled.map((l) => (l.match(/;/g) ?? []).length);
  if (filled.length >= 2 && semis[0] > 0 && semis.every((n) => n === semis[0])) {
    return { sheets: [{ name: "", rows: splitDelimited(norm, ";") }], lines: [] };
  }
  const lines: Line[] = [];
  for (const raw of filled) {
    const heading = /^#{1,6}\s/.test(raw) || (raw.endsWith(":") && raw.length <= 80);
    const { label, done } = cleanLabel(heading ? raw.replace(/^#{1,6}\s+/, "").replace(/:$/, "") : raw);
    if (label) lines.push({ label, done: !!done, heading: heading || undefined });
  }
  return { sheets: [], lines };
}

const LABEL_HEAD = /^(element|elements|item|items|tache|taches|task|tasks|action|actions|libelle|label|description|etape|etapes|step|steps|point|points|controle|controles|check|checks|verification|verifications|todo|a faire|intitule|titre|title|nom|name|operation|operations)$/;
const DONE_HEAD = /^(fait|faite|done|statut|status|etat|ok|coche|cochee|checked|termine|realise|valide)$/;
const BLOCK_HEAD = /^(bloquant|bloquante|blocking|critique|critical|obligatoire|mandatory)$/;
const OTHER_HEAD = /^(n°|no|num|numero|#|id|ref|responsable|owner|qui|who|date|echeance|due|duree|commentaire|comment|remarque|notes?)$/;

/** Devine la colonne à prendre, la ligne d'en-tête et les colonnes « fait » et « bloquant ». */
export function guessTable(rows: string[][]): TableChoice {
  const width = Math.max(0, ...rows.map((r) => r.length));
  const head = (rows[0] ?? []).map(fold);
  const known = (re: RegExp) => head.findIndex((h) => re.test(h));
  const header = rows.length > 1
    && (head.some((h) => LABEL_HEAD.test(h) || DONE_HEAD.test(h) || BLOCK_HEAD.test(h) || OTHER_HEAD.test(h)) || looksLikeHeader(rows));
  const body = header ? rows.slice(1) : rows;
  const doneLike = (c: number) => {
    const vals = body.map((r) => r[c] ?? "").filter(Boolean);
    return vals.length > 0 && vals.every(isDoneValue);
  };
  let doneCol: number | null = header && known(DONE_HEAD) >= 0 ? known(DONE_HEAD) : null;
  let blockCol: number | null = header && known(BLOCK_HEAD) >= 0 ? known(BLOCK_HEAD) : null;
  let column = header ? known(LABEL_HEAD) : -1;
  if (column < 0) {
    // Sinon la colonne au texte le plus long, hors numéros et colonnes de coches.
    let best = -1;
    for (let c = 0; c < width; c++) {
      if (c === doneCol || c === blockCol || (width > 1 && doneLike(c))) continue;
      const vals = body.map((r) => r[c] ?? "").filter(Boolean);
      const text = vals.filter((v) => !/^[\d\s.,:/#-]+$/.test(v));
      const score = text.reduce((n, v) => n + v.length, 0) / Math.max(1, body.length);
      if (score > best) { best = score; column = c; }
    }
  }
  if (column < 0) column = 0;
  if (doneCol === null && width > 1) {
    for (let c = 0; c < width; c++) if (c !== column && c !== blockCol && doneLike(c)) { doneCol = c; break; }
  }
  if (doneCol === column) doneCol = null;
  if (blockCol === column) blockCol = null;
  return { column, header, doneCol, blockCol, table: width > 1 };
}

/** Une cellule « de données » : chiffres, adresse IP, nom de machine avec un numéro… */
const hasDigit = (v: string) => /\d/.test(v);

/**
 * En-tête sans mot connu (« Server Name », « IP ») : une 1re ligne pleine, sans chiffre, alors que
 * dans au moins une colonne la plupart des lignes suivantes en ont (SRV-01, 10.1.0.12…).
 */
function looksLikeHeader(rows: string[][]): boolean {
  const [first, ...body] = rows;
  if (!first?.length || first.some((c) => !c || hasDigit(c) || c.length > 60)) return false;
  const width = Math.max(...rows.map((r) => r.length));
  for (let c = 0; c < width; c++) {
    const vals = body.map((r) => r[c] ?? "").filter(Boolean);
    if (vals.length && vals.filter(hasDigit).length >= 0.6 * vals.length) return true;
  }
  return false;
}

/** Colonnes gardées dans le tableau (toutes sauf « fait » et « bloquant ») et leur nom. */
export function tableColumns(rows: string[][], choice: TableChoice): { idx: number[]; names: string[] } {
  const width = Math.max(0, ...rows.map((r) => r.length));
  const idx: number[] = [];
  for (let c = 0; c < width; c++) {
    if (c === choice.doneCol || c === choice.blockCol) continue;
    // Colonne vide partout : inutile sur la tuile.
    if (!(choice.header ? rows.slice(1) : rows).some((r) => (r[c] ?? "").trim())) continue;
    idx.push(c);
  }
  const names = idx.map((c) => (choice.header && rows[0]?.[c]?.trim()) || String.fromCharCode(65 + (c % 26)));
  return { idx, names: names.map((n) => n.slice(0, 80)) };
}

/** Éléments d'un tableau selon le choix de colonne (et d'en-tête). */
export function fromTable(rows: string[][], choice: TableChoice): Picked[] {
  const out: Picked[] = [];
  const keep = choice.table ? tableColumns(rows, choice).idx : null;
  for (const r of choice.header ? rows.slice(1) : rows) {
    const { label, done } = cleanLabel(r[choice.column] ?? "");
    if (!label) continue;
    out.push({
      label,
      done: choice.doneCol !== null ? isDoneValue(r[choice.doneCol] ?? "") : !!done,
      blocking: choice.blockCol !== null && isDoneValue(r[choice.blockCol] ?? ""),
      ...(keep ? { cells: keep.map((c) => (r[c] ?? "").replace(/\s+/g, " ").trim().slice(0, MAX_LABEL)) } : {}),
    });
  }
  return out;
}

/** Éléments d'une liste de lignes ; les intertitres sont gardés à part (non retenus par défaut). */
export function fromLines(lines: Line[]): Picked[] {
  return lines.map((l) => ({ label: l.label.slice(0, MAX_LABEL), done: l.done, blocking: false, heading: l.heading }));
}

/** Clé de comparaison des libellés, comme le serveur : casse et espaces ignorés. */
export const labelKey = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();

/** Marque ce qui est déjà dans la check-list ou répété plus haut dans la liste collée. */
export function duplicates(items: Picked[], existing: string[]): boolean[] {
  const seen = new Set(existing.map(labelKey));
  return items.map((it) => {
    const k = labelKey(it.label);
    if (!k || seen.has(k)) return true;
    seen.add(k);
    return false;
  });
}

/** Libellé d'une colonne : en-tête s'il y en a un, sinon la lettre du tableur (A, B…). */
export function columnName(rows: string[][], c: number, header: boolean): string {
  const letter = String.fromCharCode(65 + (c % 26));
  const h = header ? rows[0]?.[c] : "";
  return h ? `${letter} · ${h}` : letter;
}

/**
 * Tâches dont la check-list vient d'être entièrement cochée, entre deux lectures de la carte.
 * La première lecture (before null) ne fête rien : ce qui était déjà fini l'était avant.
 */
export function newlyCleared(
  before: Map<string, boolean> | null,
  nodes: { id: string; checklist: { is_done: boolean }[] }[],
): { now: Map<string, boolean>; ids: string[] } {
  const now = new Map(nodes.map((n) => [n.id, n.checklist.length > 0 && n.checklist.every((c) => c.is_done)]));
  if (!before) return { now, ids: [] };
  return { now, ids: [...now].filter(([id, done]) => done && before.get(id) === false).map(([id]) => id) };
}
