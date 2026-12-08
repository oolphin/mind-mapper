// Modèles PowerPoint de la société : petites règles partagées par la Personnalisation et le
// bouton Exporter. Sans React, pour être testées seules.
import type { CompanyTemplate } from "./api";

export const TEMPLATE_PREFIX = "modele:";
/** Taille maximale d'un modèle (le serveur refuse au-delà). */
export const TEMPLATE_MAX_BYTES = 20 * 1024 * 1024;

/** Clé de choix d'un modèle (« modele:<id> »), utilisée comme un thème. */
export const templateKey = (id: string) => `${TEMPLATE_PREFIX}${id}`;

/** Identifiant du modèle désigné par une clé de choix, ou null pour un thème ordinaire. */
export function templateIdOf(key: string | null | undefined): string | null {
  if (!key || !key.startsWith(TEMPLATE_PREFIX)) return null;
  const id = key.slice(TEMPLATE_PREFIX.length);
  return /^[0-9a-f-]{36}$/i.test(id) ? id : null;
}

/** Le choix pointe-t-il un modèle qui existe encore ? Sinon le serveur retombe sur le défaut. */
export function knownTemplate(key: string | null | undefined, list: CompanyTemplate[]): CompanyTemplate | null {
  const id = templateIdOf(key);
  return id ? list.find((x) => x.id === id) ?? null : null;
}

/** Contrôle fait avant l'envoi, pour un message immédiat ; le serveur refait tout, en plus strict. */
export function fileProblem(name: string, size: number): string | null {
  if (/\.(pptm|potm|ppsm)$/i.test(name)) return "Les fichiers avec macros (.pptm, .potm) sont refusés : enregistrez le modèle en .potx";
  if (!/\.(potx|pptx)$/i.test(name)) return "Choisissez un fichier .potx ou .pptx";
  if (size <= 0) return "Ce fichier est vide";
  if (size > TEMPLATE_MAX_BYTES) return "Ce modèle dépasse 20 Mo";
  return null;
}

/** Nom proposé d'après le fichier : sans extension, tirets et soulignés en espaces. */
export function nameFromFile(name: string): string {
  const base = name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  const label = base ? base[0].toLocaleUpperCase() + base.slice(1) : "Modèle";
  return label.slice(0, 80);
}

/** Disposition effectivement utilisée pour un rôle : celle choisie, sinon celle proposée d'office. */
export function layoutIndex(tpl: CompanyTemplate, role: "cover" | "content"): number {
  const chosen = role === "cover" ? tpl.cover_layout : tpl.content_layout;
  const count = tpl.info.layouts.length;
  if (chosen != null && chosen >= 0 && chosen < count) return chosen;
  return role === "cover" ? tpl.info.cover : tpl.info.content;
}

/** Couleurs du thème du modèle, dans l'ordre où PowerPoint les montre. */
export function templateSwatches(tpl: CompanyTemplate): string[] {
  const order = ["dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"];
  return order.map((k) => tpl.info.colors[k]).filter((c): c is string => !!c && /^#[0-9a-f]{6}$/i.test(c));
}

/** Taille lisible d'un fichier : le nombre et la clé de traduction de l'unité. */
export function humanSize(bytes: number): { n: string; unit: "{n} o" | "{n} Ko" | "{n} Mo" } {
  if (bytes < 1024) return { n: String(bytes), unit: "{n} o" };
  if (bytes < 1024 * 1024) return { n: String(Math.round(bytes / 1024)), unit: "{n} Ko" };
  return { n: (bytes / 1024 / 1024).toFixed(1), unit: "{n} Mo" };
}
