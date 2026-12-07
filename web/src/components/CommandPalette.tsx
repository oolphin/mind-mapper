// Palette de commandes : Ctrl+K (ou Cmd+K) ouvre une liste filtrable de tout ce qu'on peut faire
// sans la souris. Flèches pour choisir, Entrée pour lancer, Échap pour fermer.
import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, type Project, STATUS_LABEL } from "../api";
import { t } from "../i18n";

export interface Command {
  id: string;
  label: string;
  group: string;
  hint?: string;
  keywords?: string;
  run: () => void;
}

// --- Aller à une tâche : la carte peut ne pas être affichée au moment du choix ----------------------

let pendingFocus: string | null = null;
const FOCUS = "mm:focus-node";

/** Demande à la carte de sélectionner et centrer une tâche, maintenant ou dès qu'elle s'affiche. */
export function focusNode(id: string) {
  pendingFocus = id;
  window.dispatchEvent(new CustomEvent(FOCUS, { detail: id }));
}

/** Côté carte : appelé avec l'identifiant à montrer. Renvoie la fonction de désabonnement. */
export function onFocusNode(handler: (id: string) => void): () => void {
  if (pendingFocus) { const id = pendingFocus; pendingFocus = null; window.setTimeout(() => handler(id), 0); }
  const listener = (e: Event) => { pendingFocus = null; handler((e as CustomEvent<string>).detail); };
  window.addEventListener(FOCUS, listener);
  return () => window.removeEventListener(FOCUS, listener);
}

// --- Recherche --------------------------------------------------------------------------------------

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Tous les mots tapés doivent se retrouver ; un libellé qui commence par la saisie passe devant. */
function score(c: Command, words: string[], raw: string): number {
  if (!words.length) return 1;
  const label = fold(c.label), all = `${label} ${fold(c.group)} ${fold(c.keywords ?? "")}`;
  if (!words.every((w) => all.includes(w))) return 0;
  if (label.startsWith(raw)) return 4;
  if (words.every((w) => label.includes(w))) return 3;
  return 2;
}

const MAX_SHOWN = 60;
const OPEN = "mm:palette";

/** Ouvre la palette sans le clavier (bouton de la barre du haut). */
export function openPalette() {
  window.dispatchEvent(new Event(OPEN));
}

export function CommandPalette({ commands, project }: { commands: Command[]; project: Project | null }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const before = useRef<Element | null>(null);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => {
          if (!o) before.current = document.activeElement;
          return !o;
        });
      }
    };
    const show = () => { before.current = document.activeElement; setOpen(true); };
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN, show);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener(OPEN, show); };
  }, []);
  useEffect(() => {
    if (open) { setQuery(""); setActive(0); window.setTimeout(() => input.current?.focus(), 0); }
    else if (before.current instanceof HTMLElement) before.current.focus();
  }, [open]);

  // Tâches de l'intervention ouverte : lues seulement quand la palette est affichée.
  const nodes = useQuery({
    queryKey: ["nodes", project?.id], queryFn: () => api.nodes(project!.id), enabled: open && !!project,
  });
  const all = useMemo<Command[]>(() => [
    ...commands,
    ...(nodes.data ?? []).map((n) => ({
      id: `node:${n.id}`, label: n.title, group: t("Tâches"), hint: STATUS_LABEL[n.status],
      keywords: n.checklist.map((c) => c.label).join(" "),
      run: () => focusNode(n.id),
    })),
  ], [commands, nodes.data]);

  const raw = fold(query.trim());
  const words = raw.split(/\s+/).filter(Boolean);
  const shown = useMemo(
    () => all.map((c, i) => ({ c, s: score(c, words, raw), i }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s || a.i - b.i)
      .slice(0, MAX_SHOWN)
      .map((x) => x.c),
    [all, raw],
  );
  useEffect(() => setActive(0), [raw]);
  useEffect(() => {
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  if (!open) return null;

  const launch = (c: Command | undefined) => {
    if (!c) return;
    before.current = null; // l'action choisie décide où va le focus
    setOpen(false);
    c.run();
  };
  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "PageDown") { e.preventDefault(); setActive((a) => Math.min(a + 8, shown.length - 1)); }
    else if (e.key === "PageUp") { e.preventDefault(); setActive((a) => Math.max(a - 8, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); launch(shown[active]); }
  }

  let lastGroup = "";
  return (
    <div className="palette-back" onMouseDown={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
      <div className="palette card" role="dialog" aria-modal="true" aria-label={t("Palette de commandes")}>
        <input ref={input} className="palette-input" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={onKeyDown}
          role="combobox" aria-expanded="true" aria-controls="palette-list" aria-autocomplete="list"
          aria-activedescendant={shown[active] ? `palette-${active}` : undefined}
          placeholder={t("Rechercher une commande, une tâche, une intervention…")} spellCheck={false} autoComplete="off" />
        <ul id="palette-list" ref={list} role="listbox" aria-label={t("Résultats")}>
          {shown.length === 0 && <li className="palette-empty">{t("Rien ne correspond à « {q} ».", { q: query })}</li>}
          {shown.map((c, i) => {
            const head = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            return (
              <li key={c.id} role="presentation">
                {head && <div className="palette-group" aria-hidden="true">{head}</div>}
                <div id={`palette-${i}`} data-index={i} role="option" aria-selected={i === active}
                  className={`palette-item${i === active ? " on" : ""}`}
                  onMouseMove={() => setActive(i)} onClick={() => launch(c)}>
                  <span className="grow">{c.label}</span>
                  {c.hint && <span className="note">{c.hint}</span>}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="palette-foot note">{t("↑↓ pour choisir · Entrée pour lancer · Échap pour fermer")}</div>
      </div>
    </div>
  );
}
