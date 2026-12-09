// Réglage du moteur renforcé de lecture de l'écriture (administrateur).
// Désactivé par défaut : sans lui, toute l'analyse du dessin se fait dans le navigateur.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type PointerEvent as RPointerEvent, useEffect, useRef, useState } from "react";
import { api, type InkEngineInput } from "../../api";
import { fmtDateTime, t } from "../../i18n";
import { renderPng } from "../../ink/engines";
import type { Stroke } from "../../ink/geometry";

export function InkEngineAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-ink-engine"], queryFn: api.inkEngine });
  const [f, setF] = useState<InkEngineInput>({ enabled: false, kind: "ollama", url: "", model: "", timeout: 30 });
  const [key, setKey] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const cur = useRef<Stroke | null>(null);
  const pad = useRef<SVGSVGElement>(null);
  useEffect(() => {
    if (q.data) setF({ enabled: q.data.enabled, kind: q.data.kind, url: q.data.url, model: q.data.model, timeout: q.data.timeout });
  }, [q.data]);
  const body = (): InkEngineInput => ({ ...f, ...(key !== null ? { api_key: key } : {}) });
  const save = useMutation({
    mutationFn: () => api.saveInkEngine(body()),
    onSuccess: (r) => { qc.setQueryData(["admin-ink-engine"], r); qc.invalidateQueries({ queryKey: ["ink-engine"] }); setKey(null); setMsg({ ok: true, text: t("Enregistré.") }); },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const test = useMutation({
    mutationFn: () => api.testInkEngine({ ...body(), image: strokes.length ? renderPng(strokes, 40) : null }),
    onSuccess: (r) => setMsg({
      ok: r.ok,
      text: `${r.message}${r.lines.length ? ` : « ${r.lines.join(" / ")} »` : ""} (${fmtDateTime(r.at, { timeStyle: "medium" })})`,
    }),
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const at = (e: RPointerEvent<SVGSVGElement>) => {
    const r = pad.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{q.error.message}</p>;
  return (
    <div className="stackv">
      <p className="note">{t("Sans ce moteur, tout le dessin est analysé dans le navigateur, hors ligne, sans rien envoyer. Pour une écriture difficile (cursive liée, mots rares), vous pouvez brancher un modèle de vision que vous hébergez : Ollama (llama3.2-vision, qwen2.5vl, minicpm-v…) ou un serveur au format OpenAI (vLLM, LocalAI, LM Studio). Seule l'image des traits d'écriture lui est envoyée, à la demande de l'utilisateur.")}</p>
      <p className="note">{t("Une adresse hors de votre réseau ferait sortir l'écriture de vos utilisateurs vers un service externe : c'est votre choix, faites-le en connaissance de cause.")}</p>
      <label className="row"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />{t("Activer le moteur renforcé")}</label>
      <div className="stackv">
        <label>{t("Type de serveur")}
          <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as InkEngineInput["kind"] })}>
            <option value="ollama">Ollama</option>
            <option value="openai">{t("Compatible OpenAI (vLLM, LocalAI, LM Studio…)")}</option>
          </select>
        </label>
        <label>{t("Adresse")}
          <input value={f.url} placeholder={f.kind === "ollama" ? "http://10.0.0.5:11434" : "http://10.0.0.5:8000/v1"} onChange={(e) => setF({ ...f, url: e.target.value.trim() })} />
        </label>
        <label>{t("Modèle")}
          <input value={f.model} placeholder="llama3.2-vision" onChange={(e) => setF({ ...f, model: e.target.value.trim() })} />
        </label>
        <label>{t("Délai d'attente (secondes)")}
          <input type="number" min={3} max={180} value={f.timeout} onChange={(e) => setF({ ...f, timeout: Number(e.target.value) || 30 })} />
        </label>
        <label>{t("Clé d'API (facultative)")}
          <input type="password" autoComplete="new-password" value={key ?? ""}
            placeholder={q.data.has_key ? t("enregistrée, laisser vide pour la garder") : ""}
            disabled={!q.data.can_store_key} onChange={(e) => setKey(e.target.value)} />
        </label>
        {q.data.has_key && <button className="link" onClick={() => setKey("")}>{t("Retirer la clé enregistrée")}</button>}
      </div>
      <div className="stackv">
        <span className="note small">{t("Pour un essai complet, écrivez un mot ci-dessous (facultatif) :")}</span>
        <svg ref={pad} className="inkpad wide" role="img" aria-label={t("Case d'essai d'écriture")}
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); cur.current = { id: String(strokes.length), pts: [at(e)] }; setStrokes((s) => [...s, cur.current!]); }}
          onPointerMove={(e) => { if (!cur.current) return; cur.current = { ...cur.current, pts: [...cur.current.pts, at(e)] }; const c = cur.current; setStrokes((s) => [...s.slice(0, -1), c]); }}
          onPointerUp={() => { cur.current = null; }}>
          {strokes.map((s) => <polyline key={s.id} className="ink" fill="none" strokeWidth={3} strokeLinecap="round" points={s.pts.map((p) => `${p.x},${p.y}`).join(" ")} />)}
        </svg>
        {strokes.length > 0 && <button className="link" onClick={() => setStrokes([])}>{t("Effacer l'essai")}</button>}
      </div>
      {msg && <p role="status" className={msg.ok ? "ok" : "err"}>{msg.text}</p>}
      <div className="row wrap">
        <button className="btn ghost" disabled={test.isPending || !f.url || !f.model} onClick={() => test.mutate()}>{t("Tester")}</button>
        <button className="btn" disabled={save.isPending} onClick={() => save.mutate()}>{t("Enregistrer")}</button>
      </div>
    </div>
  );
}
