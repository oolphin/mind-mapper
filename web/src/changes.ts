// Demandes de changement et livrables : libellés et calculs sans dépendance, testés tels quels
// (tests/changements.test.ts). Les textes sont en français ; l'écran les passe à t().

export type ChangeState = "brouillon" | "soumis" | "approuve" | "refuse" | "en_cours" | "termine" | "annule";
export type ChangeCategory = "standard" | "normal" | "urgent";
export type ChangeOutcome = "succes" | "partiel" | "echec" | "retour_arriere";
export type RiskLevel = "faible" | "moyen" | "eleve" | "critique";
export type WindowKind = "maintenance" | "gel";

export const CHANGE_STATES: ChangeState[] = ["brouillon", "soumis", "approuve", "refuse", "en_cours", "termine", "annule"];

export const STATE_LABEL: Record<ChangeState, string> = {
  brouillon: "Brouillon",
  soumis: "Soumis au CAB",
  approuve: "Approuvé",
  refuse: "Refusé",
  en_cours: "En cours",
  termine: "Terminé",
  annule: "Annulé",
};

export const CATEGORY_LABEL: Record<ChangeCategory, string> = {
  standard: "Standard (pré-approuvé)",
  normal: "Normal",
  urgent: "Urgent",
};

export const CATEGORY_TIP: Record<ChangeCategory, string> = {
  standard: "Changement courant et maîtrisé : il est approuvé dès sa soumission",
  normal: "Passe devant les approbateurs avant d'avoir lieu",
  urgent: "Un seul avis favorable suffit, et il peut passer pendant un gel",
};

export const OUTCOME_LABEL: Record<ChangeOutcome, string> = {
  succes: "Réussi",
  partiel: "Réussi en partie",
  echec: "Échec",
  retour_arriere: "Retour arrière effectué",
};

export const RISK_LABEL: Record<RiskLevel, string> = {
  faible: "Faible",
  moyen: "Moyen",
  eleve: "Élevé",
  critique: "Critique",
};

export const ISSUE_LABEL: Record<string, string> = {
  dates: "Le début et la fin prévus manquent ou sont dans le désordre.",
  gel: "Le créneau tombe pendant une période de gel : {detail}.",
  hors_fenetre: "Le créneau sort des fenêtres de maintenance.",
  chevauchement: "Un autre changement occupe le même créneau{detail}.",
  prevenance: "Le délai de prévenance de {detail} jour(s) n'est pas respecté.",
};

export const STEP_LABEL: Record<string, string> = {
  create: "Demande créée",
  submit: "Soumise",
  preapproved: "Pré-approuvée (changement standard)",
  approuve: "Avis favorable",
  refuse: "Avis défavorable",
  decided_approuve: "Changement approuvé",
  decided_refuse: "Changement refusé",
  revise: "Repassée en brouillon",
  cancel: "Annulée",
  start: "Changement commencé",
  finish: "Changement terminé",
};

export const DOC_STATUS_LABEL: Record<string, string> = {
  brouillon: "Brouillon",
  relecture: "En relecture",
  valide: "Validé",
  livre: "Livré",
};

/** Niveau de risque d'après la matrice 5 × 5 (même calcul que le serveur). */
export function riskLevel(probability: number, impact: number): RiskLevel {
  const score = probability * impact;
  if (score >= 15) return "critique";
  if (score >= 9) return "eleve";
  if (score >= 4) return "moyen";
  return "faible";
}

/** Une demande attend quelque chose de quelqu'un (un avis, une mise en route, un bilan). */
export function isOpen(state: ChangeState): boolean {
  return state === "soumis" || state === "approuve" || state === "en_cours";
}

/** Avancement des avis : « 1 / 2 ». */
export function tally(approvals: { decision: string }[], needed: number): { yes: number; no: number; label: string } {
  const yes = approvals.filter((a) => a.decision === "approuve").length;
  const no = approvals.filter((a) => a.decision === "refuse").length;
  return { yes, no, label: `${yes} / ${Math.max(1, needed)}` };
}

// --- Dates ---------------------------------------------------------------------------------------

/** ISO -> valeur d'un champ datetime-local (heure locale du navigateur). */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Valeur d'un champ datetime-local -> ISO (vide : null). */
export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/** Clé de jour locale « 2027-03-06 ». */
export function dayKey(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Semaines d'un mois, du lundi au dimanche, avec les jours débordants des mois voisins. */
export function monthGrid(year: number, month: number): Date[][] {
  const shift = (new Date(year, month, 1).getDay() + 6) % 7; // lundi = 0
  const weeks: Date[][] = [];
  for (let w = 0; w < 6; w++) {
    const week: Date[] = [];
    for (let d = 0; d < 7; d++) week.push(new Date(year, month, 1 - shift + w * 7 + d));
    if (week.some((x) => x.getMonth() === month)) weeks.push(week);
  }
  return weeks;
}

/** Range des créneaux [début, fin] sur chaque jour qu'ils touchent. */
export function spreadByDay<T extends { start: string; end: string }>(items: T[]): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const it of items) {
    const s = new Date(it.start), e = new Date(it.end);
    if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime()) || e < s) continue;
    const cur = new Date(s.getFullYear(), s.getMonth(), s.getDate());
    // Un créneau qui finit pile à minuit ne déborde pas sur le lendemain
    const last = new Date(e.getTime() - 1);
    let guard = 0;
    while (cur <= last && guard++ < 400) {
      const k = dayKey(cur);
      out.set(k, [...(out.get(k) ?? []), it]);
      cur.setDate(cur.getDate() + 1);
    }
    if (guard === 0) out.set(dayKey(s), [...(out.get(dayKey(s)) ?? []), it]);
  }
  return out;
}

// --- Livrables : champs du texte -------------------------------------------------------------------

const FIELD = /\{\{\s*([a-z_:.]{1,60})\s*\}\}/g;

/** Champs {{…}} cités dans un texte, dans l'ordre, sans doublon. */
export function fieldsIn(body: string): string[] {
  const out: string[] = [];
  for (const m of body.matchAll(FIELD)) if (!out.includes(m[1])) out.push(m[1]);
  return out;
}

/** Insère un champ à la position du curseur. Un bloc va sur sa propre ligne. */
export function insertField(body: string, pos: number, key: string, block: boolean): { body: string; cursor: number } {
  const at = Math.max(0, Math.min(pos, body.length));
  let text = `{{${key}}}`;
  if (block) {
    const before = body.slice(0, at), after = body.slice(at);
    const lead = before === "" || before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n";
    const tail = after.startsWith("\n\n") ? "" : after.startsWith("\n") ? "\n" : "\n\n";
    text = `${lead}${text}${tail}`;
  }
  return { body: body.slice(0, at) + text + body.slice(at), cursor: at + text.length };
}

/** Découpe du texte d'un bloc en morceaux (gras, italique, code), comme le serveur. */
export function inlineRuns(text: string): { kind: "" | "b" | "i" | "c"; text: string }[] {
  const out: { kind: "" | "b" | "i" | "c"; text: string }[] = [];
  const re = /(\*\*[^*]+?\*\*|\*[^*\s][^*]*?\*|`[^`]+`)/g;
  let pos = 0;
  for (const m of text.matchAll(re)) {
    const i = m.index ?? 0;
    if (i > pos) out.push({ kind: "", text: text.slice(pos, i) });
    const tok = m[0];
    if (tok.startsWith("**")) out.push({ kind: "b", text: tok.slice(2, -2) });
    else if (tok.startsWith("`")) out.push({ kind: "c", text: tok.slice(1, -1) });
    else out.push({ kind: "i", text: tok.slice(1, -1) });
    pos = i + tok.length;
  }
  if (pos < text.length) out.push({ kind: "", text: text.slice(pos) });
  return out;
}

/** Version suivante proposée à la livraison : 0.3 -> 1.0, 1.0 -> 1.1, 2 -> 3. */
export function nextVersion(current: string, major: boolean): string {
  const m = /^(\d+)(?:\.(\d+))?$/.exec(current.trim());
  if (!m) return current;
  const a = Number(m[1]), b = Number(m[2] ?? 0);
  if (major || a === 0) return `${a + 1}.0`;
  return m[2] === undefined ? String(a + 1) : `${a}.${b + 1}`;
}

/** Libellé d'une période de gel dans le calendrier, sans répéter « Gel » quand le titre le dit déjà. */
export function slotFreezeLabel(title: string, gel: string): string {
  return title.trim().toLowerCase().startsWith(gel.toLowerCase()) ? title : `${gel} · ${title}`;
}
