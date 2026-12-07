import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, useEffect, useState } from "react";
import { setSiteTheme } from "../theme";
import { ThemeEditor } from "./ThemeEditor";
import { type AllSettings, api, ApiError, type Branding, type ChecklistTemplate, type ChecksSettings, type KindDef, type MapMove, type Status, type Statuses } from "../api";
import { t } from "../i18n";

const MAX_LOGO = 300 * 1024;
const STATUS_ORDER: Status[] = ["a_faire", "en_cours", "termine", "bloque"];

/** Carte de départ en texte : une phase par ligne, ses tâches dessous précédées de « - », « * » à la fin = point clé. */
export function treeToText(tree: KindDef["tree"]): string {
  return tree.map((p) => [p.title, ...p.tasks.map((k) => `- ${k.title}${k.key_point ? " *" : ""}`)].join("\n")).join("\n");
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
      if (!tree.length) tree.push({ title: t("Phase"), tasks: [] });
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
          <button className="btn ghost small" onClick={() => { if (confirm(t("Revenir aux réglages d'origine pour « {title} » ?", { title }))) onReset(); }}>
            {t("Revenir à l'origine")}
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
    if (f.size > MAX_LOGO) { setErr(t("Logo trop lourd : 300 Ko au plus.")); return; }
    const r = new FileReader();
    r.onload = () => { setErr(""); setB({ ...b, logo: String(r.result) }); };
    r.readAsDataURL(f);
  }
  return (
    <>
      <label>{t("Nom de l'application")}<input value={b.app_name} maxLength={60} onChange={(e) => setB({ ...b, app_name: e.target.value })} /></label>
      <label>{t("Logo (PNG, JPEG, WebP ou SVG, 300 Ko au plus)")}
        <input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" onChange={readLogo} />
      </label>
      {b.logo && (
        <div className="row">
          <img className="logo big" src={b.logo} alt={t("Aperçu du logo")} />
          <button className="linkish" onClick={() => setB({ ...b, logo: null })}>{t("Retirer le logo")}</button>
        </div>
      )}
      {err && <p className="err">{err}</p>}
      <div className="row"><button className="btn" disabled={!b.app_name.trim()} onClick={() => save({ ...b, app_name: b.app_name.trim() })}>{t("Enregistrer")}</button></div>
    </>
  );
}

function StatusForm({ value, save }: { value: Statuses; save: (s: Statuses) => void }) {
  const [s, setS] = useState(value);
  useEffect(() => setS(value), [value]);
  return (
    <>
      <p className="note">{t("Les quatre états restent les mêmes pour le suivi ; vous choisissez leur nom et leur couleur.")}</p>
      <p className="note">{t("Le nom anglais est facultatif : laissé vide, le nom français s'affiche aussi en anglais.")}</p>
      {STATUS_ORDER.map((k) => (
        <div key={k} className="row">
          <input type="color" aria-label={t("Couleur de {name}", { name: s[k].label })} value={s[k].color}
            onChange={(e) => setS({ ...s, [k]: { ...s[k], color: e.target.value } })} />
          <input aria-label={t("Nom de l'état {key}", { key: k })} value={s[k].label} maxLength={40}
            onChange={(e) => setS({ ...s, [k]: { ...s[k], label: e.target.value } })} />
          <input aria-label={t("Nom anglais de l'état {key}", { key: k })} placeholder={t("En anglais (facultatif)")} lang="en"
            value={s[k].label_en ?? ""} maxLength={40}
            onChange={(e) => setS({ ...s, [k]: { ...s[k], label_en: e.target.value || null } })} />
        </div>
      ))}
      <div className="row"><button className="btn" disabled={STATUS_ORDER.some((k) => !s[k].label.trim())} onClick={() => save(s)}>{t("Enregistrer")}</button></div>
    </>
  );
}

function KindsForm({ value, save }: { value: KindDef[]; save: (k: KindDef[]) => void }) {
  const [items, setItems] = useState(value);
  const [sel, setSel] = useState(0);
  const [text, setText] = useState("");
  const [textEn, setTextEn] = useState("");
  useEffect(() => { setItems(value); setSel((i) => Math.min(i, value.length - 1)); }, [value]);
  const cur = items[sel];
  useEffect(() => {
    if (cur) { setText(treeToText(cur.tree)); setTextEn(treeToText(cur.tree_en ?? [])); }
  }, [sel, cur?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (patch: Partial<KindDef>) => setItems(items.map((k, i) => (i === sel ? { ...k, ...patch } : k)));
  function addKind() {
    let n = 1;
    while (items.some((k) => k.key === `type-${n}`)) n++;
    const next = [...items, { key: `type-${n}`, label: t("Nouveau type"), tree: [{ title: t("Cadrage"), tasks: [] }] }];
    setItems(next);
    setSel(next.length - 1);
  }
  function removeKind() {
    if (items.length <= 1) return;
    if (!confirm(t("Supprimer le type « {label} » ? Les interventions déjà créées avec ce type sont gardées.", { label: cur.label }))) return;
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
        <li><button className="linkish" onClick={addKind}>{t("+ Ajouter un type")}</button></li>
      </ul>
      {cur && (
        <div className="stackv">
          <label>{t("Nom")}<input value={cur.label} maxLength={80} onChange={(e) => update({ label: e.target.value })} /></label>
          <label>{t("Nom en anglais (facultatif)")}
            <input lang="en" value={cur.label_en ?? ""} maxLength={80} onChange={(e) => update({ label_en: e.target.value || null })} />
          </label>
          {isNew && (
            <label>{t("Code (lettres minuscules, chiffres, tirets)")}
              <input value={cur.key} maxLength={32} pattern="[a-z0-9_\-]{2,32}" onChange={(e) => update({ key: e.target.value.toLowerCase() })} />
            </label>
          )}
          <label>{t("Carte de départ")}
            <textarea rows={14} spellCheck={false} value={text}
              onChange={(e) => { setText(e.target.value); update({ tree: textToTree(e.target.value) }); }} />
          </label>
          <p className="note">{t("Une phase par ligne, ses tâches en dessous précédées de « - ». Ajoutez « * » en fin de ligne pour un point clé.")}</p>
          <label>{t("Carte de départ en anglais (facultatif)")}
            <textarea rows={8} spellCheck={false} lang="en" value={textEn}
              onChange={(e) => { setTextEn(e.target.value); update({ tree_en: textToTree(e.target.value) }); }} />
          </label>
          <p className="note">{t("Proposée à qui utilise l'application en anglais. Laissée vide, la carte française sert dans les deux langues.")}</p>
          <div className="row">
            <button className="btn" onClick={() => save(items)}>{t("Enregistrer les types")}</button>
            <button className="btn danger" disabled={items.length <= 1} onClick={removeKind}>{t("Supprimer ce type")}</button>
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

function ChecklistsForm({ value, save }: { value: ChecklistTemplate[]; save: (c: ChecklistTemplate[]) => void }) {
  const [items, setItems] = useState(value);
  const [sel, setSel] = useState(0);
  const [text, setText] = useState("");
  const [textEn, setTextEn] = useState("");
  useEffect(() => { setItems(value); setSel((i) => Math.max(0, Math.min(i, value.length - 1))); }, [value]);
  const cur = items[sel];
  useEffect(() => {
    setText(cur ? itemsToText(cur.items) : "");
    setTextEn(cur ? itemsToText(cur.items_en ?? []) : "");
  }, [sel, cur?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const update = (patch: Partial<ChecklistTemplate>) => setItems(items.map((k, i) => (i === sel ? { ...k, ...patch } : k)));
  function addOne() {
    let n = 1;
    while (items.some((k) => k.key === `modele-${n}`)) n++;
    const next = [...items, { key: `modele-${n}`, label: t("Nouveau modèle"), items: [] }];
    setItems(next);
    setSel(next.length - 1);
  }
  function removeOne() {
    if (!confirm(t("Supprimer le modèle « {label} » ? Les check-lists déjà créées à partir de lui sont gardées.", { label: cur.label }))) return;
    setItems(items.filter((_, i) => i !== sel));
    setSel(0);
  }
  return (
    <div className="kinds">
      <ul className="kindlist">
        {items.map((k, i) => (
          <li key={k.key + i}><button className={i === sel ? "on" : ""} onClick={() => setSel(i)}>{k.label} <span className="note">({k.items.length})</span></button></li>
        ))}
        <li><button className="linkish" onClick={addOne}>{t("+ Ajouter un modèle")}</button></li>
      </ul>
      {cur ? (
        <div className="stackv">
          <label>{t("Nom du modèle")}<input value={cur.label} maxLength={80} onChange={(e) => update({ label: e.target.value })} /></label>
          <label>{t("Nom en anglais (facultatif)")}
            <input lang="en" value={cur.label_en ?? ""} maxLength={80} onChange={(e) => update({ label_en: e.target.value || null })} />
          </label>
          <label>{t("Éléments")}
            <textarea rows={10} spellCheck={false} value={text}
              onChange={(e) => { setText(e.target.value); update({ items: textToItems(e.target.value) }); }} />
          </label>
          <p className="note">{t("Un élément par ligne. Ajoutez « ! » en fin de ligne pour un élément bloquant.")}</p>
          <label>{t("Éléments en anglais (facultatif)")}
            <textarea rows={6} spellCheck={false} lang="en" value={textEn}
              onChange={(e) => { setTextEn(e.target.value); update({ items_en: textToItems(e.target.value) }); }} />
          </label>
          <div className="row">
            <button className="btn" onClick={() => save(items)}>{t("Enregistrer les modèles")}</button>
            <button className="btn danger" onClick={removeOne}>{t("Supprimer ce modèle")}</button>
          </div>
        </div>
      ) : (
        <div className="stackv">
          <p className="note">{t("Aucun modèle.")}</p>
          <div className="row"><button className="btn" onClick={() => save(items)}>{t("Enregistrer")}</button></div>
        </div>
      )}
    </div>
  );
}

/** Délai de conservation de la corbeille, en jours. */
function TrashForm({ value, busy, save }: { value: number; busy: boolean; save: (days: number) => void }) {
  const [days, setDays] = useState(String(value));
  useEffect(() => setDays(String(value)), [value]);
  const n = Number(days);
  const valid = Number.isInteger(n) && n >= 1 && n <= 365;
  return (
    <form className="row" onSubmit={(e) => { e.preventDefault(); if (valid) save(n); }}>
      <label>{t("Jours de conservation (1 à 365)")}
        <input type="number" min={1} max={365} step={1} value={days} onChange={(e) => setDays(e.target.value)} />
      </label>
      <button className="btn sm" disabled={!valid || busy || n === value}>{t("Enregistrer")}</button>
    </form>
  );
}

/** Vérifications automatiques : activation, réseaux joignables, débit et délai. */
function ChecksForm({ value, busy, save }: { value: ChecksSettings; busy: boolean; save: (c: ChecksSettings) => void }) {
  const [c, setC] = useState(value);
  const [nets, setNets] = useState(value.extra_networks.join("\n"));
  useEffect(() => { setC(value); setNets(value.extra_networks.join("\n")); }, [value]);
  const perMinute = Number(c.per_minute), timeout = Number(c.timeout);
  const valid = Number.isInteger(perMinute) && perMinute >= 1 && perMinute <= 600 && timeout >= 0.5 && timeout <= 15;
  return (
    <form className="stackv" onSubmit={(e) => {
      e.preventDefault();
      if (valid) save({ ...c, per_minute: perMinute, timeout, extra_networks: nets.split(/[\s,;]+/).filter(Boolean) });
    }}>
      <label className="inline">
        <input type="checkbox" checked={c.enabled} onChange={(e) => setC({ ...c, enabled: e.target.checked })} />
        {t("Vérifications automatiques activées")}
      </label>
      <label className="inline">
        <input type="checkbox" checked={c.project_networks} onChange={(e) => setC({ ...c, project_networks: e.target.checked })} />
        {t("Autoriser les réseaux du plan d'adressage de chaque intervention (ancien et nouveau)")}
      </label>
      <label>{t("Réseaux autorisés en plus, pour toutes les interventions (un CIDR par ligne)")}
        <textarea rows={4} value={nets} onChange={(e) => setNets(e.target.value)} placeholder={"10.0.0.0/8\n192.168.50.0/24\n2001:db8:10::/48"} />
      </label>
      <div className="row">
        <label>{t("Vérifications par personne et par minute")}
          <input type="number" min={1} max={600} step={1} value={c.per_minute} onChange={(e) => setC({ ...c, per_minute: Number(e.target.value) })} />
        </label>
        <label>{t("Délai d'attente (secondes)")}
          <input type="number" min={0.5} max={15} step={0.5} value={c.timeout} onChange={(e) => setC({ ...c, timeout: Number(e.target.value) })} />
        </label>
      </div>
      <div><button className="btn sm" disabled={!valid || busy}>{t("Enregistrer")}</button></div>
    </form>
  );
}

/** Déplacement sur la carte : comportement par défaut et animation de la grappe. */
function MapMoveForm({ value, busy, save }: { value: MapMove; busy: boolean; save: (v: MapMove) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const same = v.drag === value.drag && v.animation === value.animation;
  return (
    <form className="stackv" onSubmit={(e) => { e.preventDefault(); save(v); }}>
      <fieldset className="stackv plain">
        <legend>{t("Quand on déplace une tâche qui a des sous-tâches")}</legend>
        <label className="inline"><input type="radio" name="drag" checked={v.drag === "bloc"} onChange={() => setV({ ...v, drag: "bloc" })} />
          {t("Elle emporte ses sous-tâches (déplacement en bloc)")}</label>
        <label className="inline"><input type="radio" name="drag" checked={v.drag === "tuile"} onChange={() => setV({ ...v, drag: "tuile" })} />
          {t("Seule la tuile saisie bouge")}</label>
      </fieldset>
      <label className="inline"><input type="checkbox" checked={v.animation} onChange={(e) => setV({ ...v, animation: e.target.checked })} />
        {t("Animer le déplacement en bloc : les sous-tâches suivent avec un petit retard et les liens ondulent")}</label>
      <div><button className="btn sm" disabled={busy || same}>{t("Enregistrer")}</button></div>
    </form>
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
    setMsg({ ok: true, text: t("Enregistré. La personnalisation s'applique à tous les utilisateurs.") });
  };
  const onError = (e: Error) => setMsg({ ok: false, text: problemsOf(e) });
  const save = useMutation({ mutationFn: api.saveSettings, onSuccess: done, onError });
  const reset = useMutation({ mutationFn: api.resetSettings, onSuccess: done, onError });

  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{q.error.message}</p>;
  const s = q.data;
  const custom = (k: string) => s.customized.includes(k);
  return (
    <div className="stackv narrow wide">
      {msg && <p role="status" className={msg.ok ? "ok" : "err"}>{msg.text}</p>}
      <Section title={t("Identité")} custom={custom("branding")} onReset={() => reset.mutate("branding")}>
        <BrandingForm value={s.branding} save={(branding) => save.mutate({ branding })} />
      </Section>
      <Section title={t("Thème et apparence")} custom={custom("theme")} onReset={() => reset.mutate("theme")}>
        <p className="note">{t("Palette, couleur principale, arrondis, densité et polices, pour les modes clair et sombre. L'aperçu se met à jour à chaque réglage.")}</p>
        <ThemeEditor value={s.theme} statuses={s.statuses} busy={save.isPending} save={(theme) => save.mutate({ theme })} />
      </Section>
      <Section title={t("États des tâches")} custom={custom("statuses")} onReset={() => reset.mutate("statuses")}>
        <StatusForm value={s.statuses} save={(statuses) => save.mutate({ statuses })} />
      </Section>
      <Section title={t("Modèles de check-lists")} custom={custom("checklists")} onReset={() => reset.mutate("checklists")}>
        <ChecklistsForm value={s.checklists.items} save={(items) => save.mutate({ checklists: { items } })} />
      </Section>
      <Section title={t("Corbeille")} custom={custom("trash")} onReset={() => reset.mutate("trash")}>
        <p className="note">{t("Une intervention ou une tâche supprimée reste restaurable pendant ce délai, puis elle est effacée pour de bon. Pendant la session, Ctrl+Z annule aussi les suppressions sur la carte.")}</p>
        <TrashForm value={s.trash.days} busy={save.isPending} save={(days) => save.mutate({ trash: { days } })} />
      </Section>
      <Section title={t("Vérifications automatiques")} custom={custom("checks")} onReset={() => reset.mutate("checks")}>
        <p className="note">{t("Ping, port TCP, page web ou DNS lancés depuis les check-lists, depuis ce serveur. Boucle locale, lien local (dont 169.254.169.254), multicast et adresses réservées sont toujours refusés. Chaque lancement est inscrit au journal d'audit.")}</p>
        <ChecksForm value={s.checks} busy={save.isPending} save={(checks) => save.mutate({ checks })} />
      </Section>
      <Section title={t("Déplacement sur la carte")} custom={custom("map")} onReset={() => reset.mutate("map")}>
        <p className="note">{t("Réglage par défaut pour tout le monde. Chacun peut choisir autrement pour lui-même depuis la carte, et la touche Alt inverse le choix le temps d'un glisser.")}</p>
        <MapMoveForm value={s.map ?? { drag: "bloc", animation: true }} busy={save.isPending} save={(map) => save.mutate({ map })} />
      </Section>
      <Section title={t("Types d'intervention et cartes de départ")} custom={custom("kinds")} onReset={() => reset.mutate("kinds")}>
        <KindsForm value={s.kinds.items} save={(items) => save.mutate({ kinds: { items } })} />
      </Section>
    </div>
  );
}
