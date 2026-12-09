// Logique sans écran des commentaires (mentions @), des rapports planifiés et de l'agenda.
// Gardée à part pour être testée avec node --test (tests/collab.test.ts).

export interface Mentionable { id: string; name: string }

/**
 * Mention en cours de saisie juste avant le curseur : « @Cam » -> { start, query: "Cam" }.
 * Le @ doit ouvrir le texte ou suivre une espace (pas une adresse mail). Les noms ont des
 * espaces (« Camille Durand ») : on accepte jusqu'à trois mots après le @.
 */
export function mentionQuery(text: string, caret: number): { start: number; query: string } | null {
  const before = text.slice(0, caret);
  const at = before.lastIndexOf("@");
  if (at < 0) return null;
  if (at > 0 && !/\s/.test(before[at - 1])) return null;
  const query = before.slice(at + 1);
  if (query.length > 40 || /\n/.test(query) || query.split(" ").length > 3) return null;
  return { start: at, query };
}

const fold = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

/** Personnes proposées pour une saisie : début du nom ou d'un mot du nom, sans accents ni casse. */
export function suggest(people: Mentionable[], query: string, limit = 6): Mentionable[] {
  const q = fold(query.trim());
  if (!q) return people.slice(0, limit);
  const starts = people.filter((p) => fold(p.name).startsWith(q));
  const words = people.filter((p) => !starts.includes(p) && fold(p.name).split(/\s+/).some((w) => w.startsWith(q)));
  return [...starts, ...words].slice(0, limit);
}

/** Remplace la saisie « @Cam » par « @Camille Durand  » et renvoie le texte et la nouvelle place du curseur. */
export function insertMention(text: string, caret: number, start: number, person: Mentionable): { text: string; caret: number } {
  const insert = `@${person.name} `;
  const out = text.slice(0, start) + insert + text.slice(caret).replace(/^ /, "");
  return { text: out, caret: start + insert.length };
}

/**
 * Personnes réellement citées dans le texte final : « @Nom » encore présent. Une mention
 * choisie puis effacée du texte n'est pas envoyée. Les noms les plus longs sont cherchés
 * d'abord (« @Camille Durand » ne doit pas compter aussi pour « Camille »).
 */
export function mentionsIn(text: string, people: Mentionable[]): string[] {
  const found: string[] = [];
  let rest = text;
  for (const p of [...people].sort((a, b) => b.name.length - a.name.length)) {
    const token = `@${p.name}`;
    let i = rest.indexOf(token);
    let hit = false;
    while (i >= 0) {
      const after = rest[i + token.length];
      if (after === undefined || !/[\p{L}\p{N}]/u.test(after)) {
        hit = true;
        rest = rest.slice(0, i) + " ".repeat(token.length) + rest.slice(i + token.length);
      }
      i = rest.indexOf(token, i + 1);
    }
    if (hit) found.push(p.id);
  }
  return found;
}

/** Découpe le texte pour l'affichage : morceaux de texte et mentions (mises en valeur). */
export function splitMentions(text: string, names: string[]): { text: string; mention: boolean }[] {
  const sorted = [...new Set(names)].filter(Boolean).sort((a, b) => b.length - a.length);
  if (!sorted.length) return [{ text, mention: false }];
  // Pas d'expression régulière construite à partir des noms : on teste chaque « @ » à la main,
  // le nom le plus long d'abord, et on exige qu'il ne soit pas suivi d'une lettre ou d'un chiffre.
  const word = /[\p{L}\p{N}]/u;
  const out: { text: string; mention: boolean }[] = [];
  let last = 0;
  let at = text.indexOf("@");
  while (at !== -1) {
    const name = sorted.find((n) => text.startsWith(n, at + 1) && !word.test(text.charAt(at + 1 + n.length)));
    if (name) {
      if (at > last) out.push({ text: text.slice(last, at), mention: false });
      out.push({ text: "@" + name, mention: true });
      last = at + 1 + name.length;
    }
    at = text.indexOf("@", name ? last : at + 1);
  }
  if (last < text.length) out.push({ text: text.slice(last), mention: false });
  return out;
}

/** Taille lisible : 512 o, 12 Ko, 3,4 Mo. */
export function fileSize(bytes: number, lang: "fr" | "en" = "fr"): string {
  const u = lang === "fr" ? ["o", "Ko", "Mo"] : ["B", "KB", "MB"];
  if (bytes < 1024) return `${bytes} ${u[0]}`;
  const k = bytes / 1024;
  const n = k < 1024 ? k : k / 1024;
  const txt = n >= 10 ? String(Math.round(n)) : n.toFixed(1);
  return `${lang === "fr" ? txt.replace(".", ",") : txt} ${k < 1024 ? u[1] : u[2]}`;
}

/** Vérification côté navigateur avant envoi (le serveur refait tout le contrôle). */
export function fileProblem(file: { name: string; size: number }, accept: string[], maxBytes: number): "type" | "size" | "empty" | null {
  const ext = file.name.includes(".") ? "." + file.name.split(".").pop()!.toLowerCase() : "";
  if (!accept.includes(ext)) return "type";
  if (file.size === 0) return "empty";
  if (file.size > maxBytes) return "size";
  return null;
}

// --- Rapports planifiés ---------------------------------------------------------------------

export type Frequency = "daily" | "weekly" | "monthly";
export interface When { frequency: Frequency; weekday: number; monthday: number; hour: number; minute: number; workdays: boolean }

const DAYS = {
  fr: ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
  en: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
};
export const weekdayName = (i: number, lang: "fr" | "en") => DAYS[lang][i] ?? "?";

/** « Chaque lundi à 08:00 », « Every working day at 07:30 », « Le 1er de chaque mois à 09:00 ». */
export function describe(w: When, lang: "fr" | "en"): string {
  const hm = `${String(w.hour).padStart(2, "0")}:${String(w.minute).padStart(2, "0")}`;
  if (lang === "en") {
    if (w.frequency === "daily") return `${w.workdays ? "Every working day" : "Every day"} at ${hm}`;
    if (w.frequency === "weekly") return `Every ${DAYS.en[w.weekday]} at ${hm}`;
    const n = w.monthday;
    const suffix = n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th";
    return `On the ${n}${suffix} of every month at ${hm}`;
  }
  if (w.frequency === "daily") return `${w.workdays ? "Chaque jour ouvré" : "Chaque jour"} à ${hm}`;
  if (w.frequency === "weekly") return `Chaque ${DAYS.fr[w.weekday]} à ${hm}`;
  return `Le ${w.monthday === 1 ? "1er" : w.monthday} de chaque mois à ${hm}`;
}

/** Adresses saisies à la suite (virgules, points-virgules, retours à la ligne), sans doublon. */
export function parseEmails(raw: string): { ok: string[]; bad: string[] } {
  const ok: string[] = [], bad: string[] = [];
  for (const part of raw.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean)) {
    if (/^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$/.test(part)) {
      if (!ok.some((x) => x.toLowerCase() === part.toLowerCase())) ok.push(part);
    } else bad.push(part);
  }
  return { ok, bad };
}

// --- Agenda ---------------------------------------------------------------------------------

/** Adresses à donner à l'agenda : https pour Outlook web et Google, webcal pour s'abonner d'un clic. */
export function feedUrls(path: string, origin: string, publicUrl = ""): { https: string; webcal: string; google: string } {
  const base = (publicUrl || origin).replace(/\/+$/, "");
  const https = base + path;
  const webcal = https.replace(/^https?:/, "webcal:");
  return { https, webcal, google: `https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal)}` };
}
