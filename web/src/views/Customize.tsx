import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, useEffect, useState } from "react";
import { setSiteTheme } from "../theme";
import { ThemeEditor } from "./ThemeEditor";
import { type AllSettings, api, ApiError, type Branding, type ChecklistTemplate, type KindDef, type Status, type Statuses } from "../api";

const MAX_LOGO = 300 * 1024;
const STATUS_ORDER: Status[] = ["a_faire", "en_cours", "termine", "bloque"];

/** Carte de départ en texte : une phase par ligne, ses tâches dessous précédées de « - », « * » à la fin = point clé. */
export function treeToText(tree: KindDef["tree"]): string {
  return tree.map((p) => [p.title, ...p.tasks.map((t) => `- ${t.title}${t.key_point ? " *" : ""}`)].join("\n")).join("\n");
}

export function textToTree(text: string): KindDef["tree"] {
  const tree: KindDef["tree"] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("-")) {
      let title = line.slice(1).trim();
      const key = title.endsWith("*");
      if (key) title = title.slice(0, -1).trim();
      if (!title) continue;
      if (!tree.length) tree.push({ title: "Phase", tasks: [] });
      tree[tree.length - 1].tasks.push({ title, key_point: key });
    } else tree.push({ title: line, tasks: [] });
  }
  return tree;
}

const problemsOf = (e: Error) => {
  if (!(e instanceof ApiError)) return e.message;
  const d = e.detail as { msg?: string; loc?: string[] }[] | null;
  return Array.isArray(d) && d.length ? d.map((x) => x.msg).join(", ") : e.message;
};

function Section({ title, custom, onReset, children }: {
  title: string; custom: boolean; onReset: () => void; children: React.ReactNode;
}) {
  return (
    <section className="card stackv">
      <div className="row between">
        <h2>{title}</h2>
        {custom && (
          <button className="btn ghost small" onClick={() => { if (confirm(`Revenir aux réglages d'origine pour « ${title} » ?`)) onReset(); }}>
            Revenir à l'origine
          </button>
        )}
      </div>
      {children}
    </section>
  );
}

function BrandingForm({ value, save }: { value: Branding; save: (b: Branding) => void }) {
  const [b, setB] = useState(value);
  const [err, setErr] = useState("");
  useEffect(() => setB(value), [value]);
  function readLogo(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (f.size > MAX_LOGO) { setErr("Logo trop lourd : 300 Ko au plus."); return; }
    const r = new FileReader();
    r.onload = () => { setErr(""); setB({ ...b, logo: String(r.result) }); };
    r.readAsDataURL(f);
  }
  return (
    <>
      <label>Nom de l'application<input value={b.app_name} maxLength={60} onChange={(e) => setB({ ...b, app_name: e.target.value })} /></label>
      <label>Logo (PNG, JPEG, WebP ou SVG, 300 Ko au plus)
        <input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" onChange={readLogo} />
      </label>
      {b.logo && (
        <div className="row">
          <img className="logo big" src={b.logo} alt="Aperçu du logo" />
          <button className="linkish" onClick={() => setB({ ...b, logo: null })}>Retirer le logo</button>
        </div>
      )}
      {err && <p className="err">{err}</p>}
      <div className="row"><button className="btn" disabled={!b.app_name.trim()} onClick={() => save({ ...b, app_name: b.app_name.trim() })}>Enregistrer</button></div>
    </>
  );
}

function StatusForm({ value, save }: { value: Statuses; save: (s: Statuses) => void }) {
  const [s, setS] = useState(value);
  useEffect(() => setS(value), [value]);
  return (
    <>
      <p className="note">Les quatre états restent les mêmes pour le suivi ; vous choisissez leur nom et leur couleur.</p>
      {STATUS_ORDER.map((k) => (
        <div key={k} className="row">
          <input type="color" aria-label={`Couleur de ${s[k].label}`} value={s[k].color}
            onChange={(e) => setS({ ...s, [k]: { ...s[k], color: e.target.value } })} />
          <input aria-label={`Nom de l'état ${k}`} value={s[k].label} maxLength={40}
            onChange={(e) => setS({ ...s, [k]: { ...s[k], label: e.target.value } })} />
        </div>
      ))}
      <div className="row"><button className="btn" disabled={STATUS_ORDER.some((k) => !s[k].label.trim())} onClick={() => save(s)}>Enregistrer</button></div>
    </>
  );
}

function KindsForm({ value, save }: { value: KindDef[]; save: (k: KindDef[]) => void }) {
  const [items, setItems] = useState(value);
  const [sel, setSel] = useState(0);
  const [text, setText] = useState("");
  useEffect(() => { setItems(value); setSel((i) => Math.min(i, value.length - 1)); }, [value]);
  const cur = items[sel];
  useEffect(() => { if (cur) setText(treeToText(cur.tree)); }, [sel, cur?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (patch: Partial<KindDef>) => setItems(items.map((k, i) => (i === sel ? { ...k, ...patch } : k)));
  function addKind() {
    let n = 1;
    while (items.some((k) => k.key === `type-${n}`)) n++;
    const next = [...items, { key: `type-${n}`, label: "Nouveau type", tree: [{ title: "Cadrage", tasks: [] }] }];
    setItems(next);
    setSel(next.length - 1);
  }
  function removeKind() {
    if (items.length <= 1) return;
    if (!confirm(`Supprimer le type « ${cur.label} » ? Les interventions déjà créées avec ce type sont gardées.`)) return;
    setItems(items.filter((_, i) => i !== sel));
    setSel(0);
  }
  const isNew = cur && !value.some((k) => k.key === cur.key);
  return (
    <div className="kinds">
      <ul className="kindlist">
        {items.map((k, i) => (
          <li key={k.key + i}><button className={i === sel ? "on" : ""} onClick={() => setSel(i)}>{k.label}</button></li>
        ))}
        <li><button className="linkish" onClick={addKind}>+ Ajouter un type</button></li>
      </ul>
      {cur && (
        <div className="stackv">
          <label>Nom<input value={cur.label} maxLength={80} onChange={(e) => update({ label: e.target.value })} /></label>
          {isNew && (
            <label>Code (lettres minuscules, chiffres, tirets)
              <input value={cur.key} maxLength={32} pattern="[a-z0-9_\-]{2,32}" onChange={(e) => update({ key: e.target.value.toLowerCase() })} />
            </label>
          )}
          <label>Carte de départ
            <textarea rows={14} spellCheck={false} value={text}
              onChange={(e) => { setText(e.target.value); update({ tree: textToTree(e.target.value) }); }} />
          </label>
          <p className="note">Une phase par ligne, ses tâches en dessous précédées de « - ». Ajoutez « * » en fin de ligne pour un point clé.</p>
          <div className="row">
            <button className="btn" onClick={() => save(items)}>Enregistrer les types</button>
            <button className="btn danger" disabled={items.length <= 1} onClick={removeKind}>Supprimer ce type</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Modèle en texte : un élément par ligne, « ! » à la fin = élément bloquant. */
const itemsToText = (items: ChecklistTemplate["items"]) => items.map((i) => i.label + (i.is_blocking ? " !" : "")).join("\n");
const textToItems = (text: string): ChecklistTemplate["items"] =>
  text.split("\n").map((l) => l.trim().replace(/^-\s*/, "")).filter(Boolean).map((l) => {
    const blocking = l.endsWith("!");
    return { label: blocking ? l.slice(0, -1).trim() : l, is_blocking: blocking };
  }).filter((i) => i.label);

function ChecklistsForm({ value, save }: { value: ChecklistTemplate[]; save: (t: ChecklistTemplate[]) => void }) {
  const [items, setItems] = useState(value);
  const [sel, setSel] = useState(0);
  const [text, setText] = useState("");
  useEffect(() => { setItems(value); setSel((i) => Math.max(0, Math.min(i, value.length - 1))); }, [value]);
  const cur = items[sel];
  useEffect(() => { setText(cur ? itemsToText(cur.items) : ""); }, [sel, cur?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const update = (patch: Partial<ChecklistTemplate>) => setItems(items.map((k, i) => (i === sel ? { ...k, ...patch } : k)));
  function addOne() {
    let n = 1;
    while (items.some((k) => k.key === `modele-${n}`)) n++;
    const next = [...items, { key: `modele-${n}`, label: "Nouveau modèle", items: [] }];
    setItems(next);
    setSel(next.length - 1);
  }
  function removeOne() {
    if (!confirm(`Supprimer le modèle « ${cur.label} » ? Les check-lists déjà créées à partir de lui sont gardées.`)) return;
    setItems(items.filter((_, i) => i !== sel));
    setSel(0);
  }
  return (
    <div className="kinds">
      <ul className="kindlist">
        {items.map((k, i) => (
          <li key={k.key + i}><button className={i === sel ? "on" : ""} onClick={() => setSel(i)}>{k.label} <span className="note">({k.items.length})</span></button></li>
        ))}
        <li><button className="linkish" onClick={addOne}>+ Ajouter un modèle</button></li>
      </ul>
      {cur ? (
        <div className="stackv">
          <label>Nom du modèle<input value={cur.label} maxLength={80} onChange={(e) => update({ label: e.target.value })} /></label>
          <label>Éléments
            <textarea rows={10} spellCheck={false} value={text}
              onChange={(e) => { setText(e.target.value); update({ items: textToItems(e.target.value) }); }} />
          </label>
          <p className="note">Un élément par ligne. Ajoutez « ! » en fin de ligne pour un élément bloquant.</p>
          <div className="row">
            <button className="btn" onClick={() => save(items)}>Enregistrer les modèles</button>
            <button className="btn danger" onClick={removeOne}>Supprimer ce modèle</button>
          </div>
        </div>
      ) : (
        <div className="stackv">
          <p className="note">Aucun modèle.</p>
          <div className="row"><button className="btn" onClick={() => save(items)}>Enregistrer</button></div>
        </div>
      )}
    </div>
  );
}

export function Customize() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-settings"], queryFn: api.settings });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const done = (s: AllSettings) => {
    qc.setQueryData(["admin-settings"], s);
    setSiteTheme(s.theme, s.statuses);
    qc.invalidateQueries({ queryKey: ["settings"] });
    setMsg({ ok: true, text: "Enregistré. La personnalisation s'applique à tous les utilisateurs." });
  };
  const onError = (e: Error) => setMsg({ ok: false, text: problemsOf(e) });
  const save = useMutation({ mutationFn: api.saveSettings, onSuccess: done, onError });
  const reset = useMutation({ mutationFn: api.resetSettings, onSuccess: done, onError });

  if (q.isPending) return <p>Chargement…</p>;
  if (q.error) return <p className="err">{q.error.message}</p>;
  const s = q.data;
  const custom = (k: string) => s.customized.includes(k);
  return (
    <div className="stackv narrow wide">
      {msg && <p role="status" className={msg.ok ? "ok" : "err"}>{msg.text}</p>}
      <Section title="Identité" custom={custom("branding")} onReset={() => reset.mutate("branding")}>
        <BrandingForm value={s.branding} save={(branding) => save.mutate({ branding })} />
      </Section>
      <Section title="Thème et apparence" custom={custom("theme")} onReset={() => reset.mutate("theme")}>
        <p className="note">Palette, couleur principale, arrondis, densité et polices, pour les modes clair et sombre. L'aperçu se met à jour à chaque réglage.</p>
        <ThemeEditor value={s.theme} statuses={s.statuses} busy={save.isPending} save={(theme) => save.mutate({ theme })} />
      </Section>
      <Section title="États des tâches" custom={custom("statuses")} onReset={() => reset.mutate("statuses")}>
        <StatusForm value={s.statuses} save={(statuses) => save.mutate({ statuses })} />
      </Section>
      <Section title="Modèles de check-lists" custom={custom("checklists")} onReset={() => reset.mutate("checklists")}>
        <ChecklistsForm value={s.checklists.items} save={(items) => save.mutate({ checklists: { items } })} />
      </Section>
      <Section title="Types d'intervention et cartes de départ" custom={custom("kinds")} onReset={() => reset.mutate("kinds")}>
        <KindsForm value={s.kinds.items} save={(items) => save.mutate({ kinds: { items } })} />
      </Section>
    </div>
  );
}
