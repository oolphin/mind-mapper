// Aide extérieure pour lire les dessins : le moteur de l'installation (administrateur) et le
// service personnel de chaque utilisateur (son propre compte). Coupés par défaut : sans eux,
// tout le dessin est analysé dans le navigateur, hors ligne.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type PointerEvent as RPointerEvent, useEffect, useRef, useState } from "react";
import { api, type InkEngineInput, type InkEngineKind, type InkReadMode, type InkTestResult } from "../../api";
import { fmtDateTime, t } from "../../i18n";
import { renderDrawing, renderPng } from "../../ink/engines";
import type { Stroke } from "../../ink/geometry";

/** Services proposés ; adresse fixe pour les services en ligne. */
const KINDS: { kind: InkEngineKind; label: () => string; model: string; fixed: boolean; site: string }[] = [
  { kind: "openai", label: () => t("OpenAI ou compatible"), model: "gpt-4o", fixed: false, site: "platform.openai.com" },
  { kind: "anthropic", label: () => "Anthropic (Claude)", model: "claude-sonnet-5-5", fixed: true, site: "console.anthropic.com" },
  { kind: "gemini", label: () => "Google Gemini", model: "gemini-2.5-flash", fixed: true, site: "aistudio.google.com" },
  { kind: "mistral", label: () => "Mistral AI", model: "pixtral-large-latest", fixed: true, site: "console.mistral.ai" },
  { kind: "openrouter", label: () => "OpenRouter", model: "openai/gpt-4o", fixed: true, site: "openrouter.ai" },
  { kind: "ollama", label: () => t("Ollama (hébergé chez vous)"), model: "qwen2.5vl", fixed: false, site: "" },
];

interface FormProps {
  initial: InkEngineInput;
  hasKey: boolean;
  canStoreKey: boolean;
  /** Adresse libre permise (Ollama, serveur compatible OpenAI). */
  urlAllowed: boolean;
  enableLabel: string;
  extra?: (f: InkEngineInput, set: (f: InkEngineInput) => void) => React.ReactNode;
  onSave: (body: InkEngineInput) => Promise<unknown>;
  onTest: (body: InkEngineInput & { image?: string | null; mode?: InkReadMode }) => Promise<InkTestResult>;
  onForget?: () => Promise<unknown>;
}

export function EngineForm(p: FormProps) {
  const [f, setF] = useState<InkEngineInput>(p.initial);
  const [key, setKey] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [mode, setMode] = useState<InkReadMode>("text");
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const cur = useRef<Stroke | null>(null);
  const pad = useRef<SVGSVGElement>(null);
  useEffect(() => { setF(p.initial); }, [p.initial]);
  const info = KINDS.find((k) => k.kind === f.kind) ?? KINDS[0];
  const showUrl = !info.fixed && (p.urlAllowed || f.kind === "openai");
  const body = (): InkEngineInput => ({ ...f, url: showUrl ? f.url : "", ...(key !== null ? { api_key: key } : {}) });
  const save = useMutation({
    mutationFn: () => p.onSave(body()),
    onSuccess: () => { setKey(null); setMsg({ ok: true, text: t("Enregistré.") }); },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const test = useMutation({
    mutationFn: () => {
      const image = !strokes.length ? null : mode === "drawing" ? renderDrawing(strokes)?.png ?? null : renderPng(strokes, 40);
      return p.onTest({ ...body(), image, mode });
    },
    onSuccess: (r) => {
      const read = r.lines.length ? ` : « ${r.lines.join(" / ")} »`
        : r.drawing ? ` : ${r.drawing.elements.map((e) => `${e.type}${e.title ? ` « ${e.title} »` : ""}`).join(", ") || t("rien reconnu")}` : "";
      setMsg({ ok: r.ok, text: `${r.message}${read} (${fmtDateTime(r.at, { timeStyle: "medium" })})` });
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const forget = useMutation({
    mutationFn: () => p.onForget!(),
    onSuccess: () => { setKey(null); setMsg({ ok: true, text: t("Service et clé oubliés.") }); },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const at = (e: RPointerEvent<SVGSVGElement>) => {
    const r = pad.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const ready = !!f.model && (info.fixed || f.kind === "openai" || !!f.url);
  return (
    <div className="stackv">
      <label className="row"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />{p.enableLabel}</label>
      <div className="stackv">
        <label>{t("Service")}
          <select value={f.kind} onChange={(e) => {
            const k = e.target.value as InkEngineKind;
            setF({ ...f, kind: k, url: "", model: "" });
            setKey(null);
          }}>
            {KINDS.filter((k) => p.urlAllowed || k.kind !== "ollama").map((k) => <option key={k.kind} value={k.kind}>{k.label()}</option>)}
          </select>
        </label>
        {info.site && <span className="note small">{t("La clé d'API se crée sur {site}. Les appels sont facturés par ce service, sur votre compte.", { site: info.site })}</span>}
        {showUrl && (
          <label>{f.kind === "openai" ? t("Adresse (vide pour OpenAI lui-même)") : t("Adresse")}
            <input value={f.url} placeholder={f.kind === "ollama" ? "http://10.0.0.5:11434" : "https://api.openai.com/v1"}
              onChange={(e) => setF({ ...f, url: e.target.value.trim() })} />
          </label>
        )}
        <label>{t("Modèle (il doit savoir lire une image)")}
          <input value={f.model} placeholder={info.model} onChange={(e) => setF({ ...f, model: e.target.value.trim() })} />
        </label>
        <label>{t("Délai d'attente (secondes)")}
          <input type="number" min={3} max={180} value={f.timeout} onChange={(e) => setF({ ...f, timeout: Number(e.target.value) || 30 })} />
        </label>
        <label>{f.kind === "ollama" ? t("Clé d'API (facultative)") : t("Clé d'API")}
          <input type="password" autoComplete="new-password" value={key ?? ""}
            placeholder={p.hasKey && p.initial.kind === f.kind ? t("enregistrée, laisser vide pour la garder") : ""}
            disabled={!p.canStoreKey} onChange={(e) => setKey(e.target.value)} />
        </label>
        {!p.canStoreKey && <span className="note small">{t("Clé de chiffrement du serveur absente : aucune clé ne peut être enregistrée.")}</span>}
        {p.hasKey && <button className="link" onClick={() => setKey("")}>{t("Retirer la clé enregistrée")}</button>}
        {p.extra?.(f, setF)}
      </div>
      <div className="stackv">
        <div className="row small">
          <span className="note">{t("Pour un essai complet, tracez ci-dessous (facultatif) :")}</span>
          <select value={mode} onChange={(e) => setMode(e.target.value as InkReadMode)} aria-label={t("Type d'essai")}>
            <option value="text">{t("un mot écrit")}</option>
            <option value="drawing">{t("un petit plan (formes, flèches, texte)")}</option>
          </select>
        </div>
        <svg ref={pad} className={`inkpad wide${mode === "drawing" ? " tall" : ""}`} role="img" aria-label={t("Case d'essai d'écriture")}
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); cur.current = { id: String(strokes.length), pts: [at(e)] }; setStrokes((s) => [...s, cur.current!]); }}
          onPointerMove={(e) => { if (!cur.current) return; cur.current = { ...cur.current, pts: [...cur.current.pts, at(e)] }; const c = cur.current; setStrokes((s) => [...s.slice(0, -1), c]); }}
          onPointerUp={() => { cur.current = null; }}>
          {strokes.map((s) => <polyline key={s.id} className="ink" fill="none" strokeWidth={3} strokeLinecap="round" points={s.pts.map((q) => `${q.x},${q.y}`).join(" ")} />)}
        </svg>
        {strokes.length > 0 && <button className="link" onClick={() => setStrokes([])}>{t("Effacer l'essai")}</button>}
      </div>
      {msg && <p role="status" className={msg.ok ? "ok" : "err"}>{msg.text}</p>}
      <div className="row wrap">
        <button className="btn ghost" disabled={test.isPending || !ready} onClick={() => test.mutate()}>{test.isPending ? t("Essai en cours…") : t("Tester")}</button>
        <button className="btn" disabled={save.isPending} onClick={() => save.mutate()}>{t("Enregistrer")}</button>
        {p.onForget && p.hasKey !== undefined && (
          <button className="btn ghost" disabled={forget.isPending} onClick={() => { if (confirm(t("Oublier ce service et sa clé ?"))) forget.mutate(); }}>{t("Oublier ce service")}</button>
        )}
      </div>
    </div>
  );
}

export function InkEngineAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-ink-engine"], queryFn: api.inkEngine });
  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{q.error.message}</p>;
  const d = q.data;
  return (
    <div className="stackv">
      <p className="note">{t("Sans aide extérieure, tout le dessin est analysé dans le navigateur, hors ligne, sans rien envoyer. Vous pouvez brancher ici un moteur pour toute l'installation : de préférence un modèle de vision que vous hébergez (Ollama, vLLM, LM Studio), ou un service en ligne. Il ne reçoit que l'image des traits, quand l'utilisateur le choisit dans l'aperçu.")}</p>
      <p className="note">{t("Un service en ligne fait sortir les dessins de vos utilisateurs de votre réseau : c'est votre choix, faites-le en connaissance de cause.")}</p>
      <EngineForm
        initial={{ enabled: d.enabled, kind: d.kind, url: d.url, model: d.model, timeout: d.timeout, allow_personal: d.allow_personal, allow_personal_url: d.allow_personal_url }}
        hasKey={d.has_key} canStoreKey={d.can_store_key} urlAllowed enableLabel={t("Activer le moteur de l'installation")}
        extra={(f, set) => (
          <fieldset className="stackv">
            <legend>{t("Services personnels des utilisateurs")}</legend>
            <label className="row"><input type="checkbox" checked={f.allow_personal ?? true} onChange={(e) => set({ ...f, allow_personal: e.target.checked })} />
              {t("Chacun peut brancher son propre compte (OpenAI, Claude, Gemini, Mistral, OpenRouter)")}</label>
            <label className="row"><input type="checkbox" checked={f.allow_personal_url ?? false} disabled={!(f.allow_personal ?? true)}
              onChange={(e) => set({ ...f, allow_personal_url: e.target.checked })} />
              {t("Autoriser aussi une adresse libre (Ollama, serveur compatible) : le serveur l'appellera, même dans votre réseau interne")}</label>
          </fieldset>
        )}
        onSave={async (b) => { const r = await api.saveInkEngine(b); qc.setQueryData(["admin-ink-engine"], r); await qc.invalidateQueries({ queryKey: ["ink-engine"] }); }}
        onTest={(b) => api.testInkEngine(b)}
      />
    </div>
  );
}

/** Mon compte : mon propre service de reconnaissance, avec ma clé. */
export function InkEnginePersonal() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["personal-ink-engine"], queryFn: api.personalInkEngine });
  if (q.isPending || q.error) return null;
  const d = q.data;
  if (!d.allowed) return null;
  const refresh = async () => { await qc.invalidateQueries({ queryKey: ["personal-ink-engine"] }); await qc.invalidateQueries({ queryKey: ["ink-engine"] }); };
  return (
    <section className="card stackv" aria-label={t("Mon service de reconnaissance")}>
      <h3>{t("Mon service de reconnaissance")}</h3>
      <p className="note">{t("Pour les dessins sur la carte, vous pouvez brancher votre propre compte d'IA : il lira l'écriture ou tout le dessin quand vous le choisissez dans l'aperçu. Coupé tant que vous ne l'activez pas. Seule l'image des traits est envoyée ; votre clé est chiffrée sur le serveur et ne se relit pas.")}</p>
      <EngineForm
        initial={{ enabled: d.enabled, kind: d.kind, url: d.url, model: d.model, timeout: d.timeout }}
        hasKey={d.has_key} canStoreKey={d.can_store_key} urlAllowed={d.url_allowed} enableLabel={t("Activer mon service")}
        onSave={async (b) => { await api.savePersonalInkEngine(b); await refresh(); }}
        onTest={(b) => api.testPersonalInkEngine(b)}
        onForget={async () => { await api.forgetPersonalInkEngine(); await refresh(); }}
      />
    </section>
  );
}
