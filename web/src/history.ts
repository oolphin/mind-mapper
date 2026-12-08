// Historique annuler / rétablir de la carte.
//
// Chaque action faite sur la carte enregistre une étape : ce qu'il faut faire pour revenir en
// arrière, et pour la refaire. L'historique est propre à chaque intervention et dure le temps
// de la page (un rechargement le vide ; les suppressions restent récupérables par la corbeille).
//
// Plusieurs personnes peuvent travailler sur la même carte. Avant d'annuler, chaque étape relit
// la carte et vérifie que l'élément est toujours dans l'état qu'on lui a donné. Si quelqu'un
// l'a modifié depuis, on n'écrase pas son travail : l'étape est abandonnée avec un message.
import { useSyncExternalStore } from "react";
import { ApiError } from "./api";
import { t } from "./i18n";

export interface Step {
  /** Ce que fait l'étape, en minuscules : « supprimer « Bascule » ». */
  label: string;
  undo: () => Promise<void>;
  redo: () => Promise<void>;
}

/** L'élément a changé entre-temps : on ne touche à rien. */
export class UndoConflict extends Error {}

const LIMIT = 100;

export class History {
  past: Step[] = [];
  future: Step[] = [];
  busy = false;
  private version = 0;
  private listeners = new Set<() => void>();
  private noticeListeners = new Set<(n: { message: string; step: Step }) => void>();

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  snapshot = () => this.version;
  private emit() { this.version++; this.listeners.forEach((f) => f()); }

  /** Annonce une action importante (une suppression) avec un bouton Annuler. */
  onNotice(f: (n: { message: string; step: Step }) => void) {
    this.noticeListeners.add(f);
    return () => { this.noticeListeners.delete(f); };
  }

  record(step: Step, notice?: string) {
    this.past.push(step);
    if (this.past.length > LIMIT) this.past.shift();
    this.future = [];
    this.emit();
    if (notice) this.noticeListeners.forEach((f) => f({ message: notice, step }));
  }

  get canUndo() { return !this.busy && this.past.length > 0; }
  get canRedo() { return !this.busy && this.future.length > 0; }
  get nextUndo(): Step | undefined { return this.past[this.past.length - 1]; }
  get nextRedo(): Step | undefined { return this.future[this.future.length - 1]; }

  /** Annule la dernière étape. Renvoie un message d'erreur à afficher, ou null. */
  undo(): Promise<string | null> { return this.run(this.past, this.future, "undo"); }
  redo(): Promise<string | null> { return this.run(this.future, this.past, "redo"); }

  private async run(from: Step[], to: Step[], how: "undo" | "redo"): Promise<string | null> {
    if (this.busy || from.length === 0) return null;
    const step = from.pop() as Step;
    this.busy = true;
    this.emit();
    try {
      await step[how]();
      to.push(step);
      return null;
    } catch (e) {
      const what = how === "undo" ? t("Impossible d'annuler « {label} »", { label: step.label })
        : t("Impossible de rétablir « {label} »", { label: step.label });
      if (e instanceof UndoConflict) return `${what} : ${e.message}`;
      if (e instanceof ApiError && (e.status === 404 || e.status === 409 || e.status === 422)) {
        return `${what} : ${t("la carte a été modifiée entre-temps, par vous ou par quelqu'un d'autre.")}`;
      }
      // Erreur réseau ou serveur : l'étape est gardée, on pourra réessayer.
      from.push(step);
      return `${what} : ${e instanceof Error ? e.message : String(e)}`;
    } finally {
      this.busy = false;
      this.emit();
    }
  }

  clear() { this.past = []; this.future = []; this.emit(); }
}

const stores = new Map<string, History>();

export function historyFor(projectId: string): History {
  let h = stores.get(projectId);
  if (!h) { h = new History(); stores.set(projectId, h); }
  return h;
}

/** Historique de l'intervention, avec un nouveau rendu à chaque changement. */
export function useHistory(projectId: string): History {
  const h = historyFor(projectId);
  useSyncExternalStore(h.subscribe, h.snapshot);
  return h;
}

/** Vrai si la touche vient d'un champ de saisie : on laisse alors le navigateur annuler la frappe. */
export function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  // Une case qu'on vient de cocher garde le focus : Ctrl+Z doit quand même annuler la coche.
  if (target instanceof HTMLInputElement && ["checkbox", "radio", "button", "submit", "reset"].includes(target.type)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}
