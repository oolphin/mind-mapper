// Portail client : la page ouverte par le lien /portail#<jeton>. Lecture seule, sauf la
// signature de la recette pour un accès qui en a le droit.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import { ACCEPTANCE_LABEL } from "../acceptance";
import { api, ApiError, applySettings, BRAND, STATUS_LABEL } from "../api";
import { BrandMark, LangSwitch, ModeSwitch } from "../components/ModeSwitch";
import { ProgressRing } from "../components/ProgressRing";
import { fmtDate, fmtDateTime as fmtFull, t } from "../i18n";

const fmtDateTime = (d: string) => fmtFull(d, { dateStyle: "short", timeStyle: "short" });
import { type PortalAcceptance, portalGuest, type SignIn } from "../portal";

type Gate = { step: "opening" } | { step: "password"; token: string; wrong: boolean } | { step: "ready" } | { step: "closed"; why: string };

function takeToken(): string | null {
  const raw = location.hash.replace(/^#/, "").trim();
  if (raw) history.replaceState(null, "", location.pathname);
  return /^[A-Za-z0-9_-]{20,128}$/.test(raw) ? raw : null;
}

export function Portal() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.publicSettings, staleTime: 60_000 });
  useMemo(() => { if (settings.data) applySettings(settings.data); }, [settings.data]);
  const [gate, setGate] = useState<Gate>({ step: "opening" });

  useEffect(() => {
    const token = takeToken();
    if (!token) { setGate({ step: "ready" }); return; }
    portalGuest.open(token)
      .then(() => setGate({ step: "ready" }))
      .catch((e) => {
        const d = e instanceof ApiError ? (e.detail as { code?: string } | null) : null;
        if (d && typeof d === "object" && d.code === "password_required") setGate({ step: "password", token, wrong: false });
        else setGate({ step: "closed", why: e instanceof ApiError && e.status === 429 ? t("Trop de tentatives. Réessayez dans quelques minutes.") : t("Ce lien n'est plus valable. Demandez un nouveau lien à votre chef de projet.") });
      });
  }, []);

  async function unlock(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (gate.step !== "password") return;
    const password = String(new FormData(e.currentTarget).get("password") ?? "");
    try {
      await portalGuest.open(gate.token, password);
      setGate({ step: "ready" });
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setGate({ step: "closed", why: t("Trop de tentatives. Réessayez dans quelques minutes.") });
      else setGate({ ...gate, wrong: true });
    }
  }

  return (
    <div className="portal">
      <header className="portal-top">
        <div className="brand">{BRAND.logo ? <img className="logo" src={BRAND.logo} alt="" /> : <BrandMark />}<span>{BRAND.name}</span></div>
        <span className="grow" />
        <span className="note small">{t("Portail client")}</span>
        <LangSwitch signedIn={false} />
        <ModeSwitch signedIn={false} />
      </header>
      <main className="portal-main">
        {gate.step === "opening" && <p>{t("Chargement…")}</p>}
        {gate.step === "closed" && <section className="card narrow"><h1>{t("Accès indisponible")}</h1><p>{gate.why}</p></section>}
        {gate.step === "password" && (
          <form className="login card narrow" onSubmit={unlock}>
            <h1>{t("Portail client")}</h1>
            <p className="note">{t("Saisissez le mot de passe transmis par votre chef de projet.")}</p>
            <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required autoFocus /></label>
            {gate.wrong && <p className="err" role="alert">{t("Mot de passe incorrect.")}</p>}
            <button className="btn">{t("Ouvrir")}</button>
          </form>
        )}
        {gate.step === "ready" && <Overview onClosed={(why) => setGate({ step: "closed", why })} />}
      </main>
      <footer>© 2026 Guy SOW / LAB-INF0 · contact@thetekitpro.fr</footer>
    </div>
  );
}

function Overview({ onClosed }: { onClosed: (why: string) => void }) {
  const q = useQuery({ queryKey: ["portal-overview"], queryFn: portalGuest.overview, refetchInterval: 60_000, retry: false });
  const [error, setError] = useState("");
  useEffect(() => {
    if (q.error instanceof ApiError && q.error.status === 401) onClosed(t("Ce lien n'est plus valable. Demandez un nouveau lien à votre chef de projet."));
  }, [q.error, onClosed]);
  if (!q.data) return q.isError ? null : <p>{t("Chargement…")}</p>;
  const o = q.data;
  const download = (fn: () => Promise<void>) => fn().catch((e: Error) => setError(e instanceof ApiError ? e.message : t("Échec du téléchargement")));

  return (
    <div className="stackv">
      <section className="card portal-head">
        <ProgressRing pct={o.pct} state={o.pct >= 100 ? "termine" : o.counts.bloque ? "bloque" : o.pct > 0 ? "en_cours" : "a_faire"} size={96} />
        <div className="stackv grow">
          <span className="note small">{o.me.project_code}</span>
          <h1>{o.me.project_title}</h1>
          <p className="note">
            {o.window_start && t("Fenêtre d'intervention : du {start} au {end}", { start: fmtDateTime(o.window_start), end: o.window_end ? fmtDateTime(o.window_end) : "?" })}
          </p>
          <p className="note small">{t("{done} tâches terminées sur {total}", { done: o.counts.termine, total: o.counts.total })}
            {o.counts.bloque > 0 && <> · <span className="err">{t("{n} bloquée(s)", { n: o.counts.bloque })}</span></>}</p>
        </div>
        <div className="stackv">
          <span className="note small">{t("Bonjour {name}", { name: o.me.name })}</span>
          <span className="note small">{t("Accès valable jusqu'au {date}", { date: fmtDate(o.me.expires_at) })}</span>
          <button type="button" className="btn ghost sm" onClick={() => void portalGuest.logout().then(() => onClosed(t("Vous êtes déconnecté. Rouvrez le lien reçu pour revenir.")))}>{t("Se déconnecter")}</button>
        </div>
      </section>
      {error && <p className="err" role="alert">{error}</p>}

      {o.phases.length > 0 && (
        <section className="card stackv">
          <h2>{t("Phases")}</h2>
          <ul className="portal-phases">
            {o.phases.map((p) => (
              <li key={p.id}>
                <span className="grow">{p.title}</span>
                <span className={`ptag s-${p.status}`}>{t(STATUS_LABEL[p.status] ?? p.status)}</span>
                <span className="portal-bar" aria-hidden="true"><span className={`fill s-${p.status}`} data-pct={p.pct} ref={(el) => { if (el) el.style.width = `${p.pct}%`; }} /></span>
                <span className="note small">{t("{pct} %", { pct: p.pct })}</span>
                {p.end_at && <span className="note small">{fmtDate(p.end_at)}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {o.milestones.length > 0 && (
        <section className="card stackv">
          <h2>{t("Jalons")}</h2>
          <ol className="portal-milestones">
            {o.milestones.map((m) => (
              <li key={m.id} className={`s-${m.status}`}>
                <strong>{m.title}</strong>
                <span className="note small">{m.end_at ? fmtDateTime(m.end_at) : m.start_at ? fmtDateTime(m.start_at) : t("date à venir")}</span>
                <span className={`ptag s-${m.status}`}>{t(STATUS_LABEL[m.status] ?? m.status)}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      <section className="card stackv">
        <div className="row">
          <h2 className="grow">{t("Recette")}</h2>
          <button type="button" className="btn ghost sm" onClick={() => download(portalGuest.pv)}>{t("Procès-verbal (PDF)")}</button>
        </div>
        {o.acceptances.length === 0 && <p className="note">{t("Aucune recette demandée pour l'instant.")}</p>}
        {o.acceptances.map((a) => <AcceptanceCard key={a.id} a={a} signer={o.me.can_sign} />)}
      </section>

      <section className="card stackv">
        <h2>{t("Documents")}</h2>
        {o.documents.length === 0 && <p className="note">{t("Aucun document publié pour l'instant.")}</p>}
        <ul className="portal-docs">
          {o.documents.map((d) => (
            <li key={d.id} className="row">
              <button type="button" className="btn ghost sm" onClick={() => download(() => portalGuest.document(d))}>{d.title}</button>
              <span className="note small">{d.filename}{d.created_at && <> · {fmtDate(d.created_at)}</>}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

const KIND: Record<string, string> = { projet: "Intervention entière", phase: "Phase", jalon: "Jalon", tache: "Tâche" };

function AcceptanceCard({ a, signer }: { a: PortalAcceptance; signer: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [decision, setDecision] = useState<SignIn["decision"]>("valide");
  const [reserves, setReserves] = useState<SignIn["reserves"]>([]);
  const [error, setError] = useState("");
  const sign = useMutation({
    mutationFn: (body: SignIn) => portalGuest.sign(a.id, body),
    onSuccess: () => { setOpen(false); void qc.invalidateQueries({ queryKey: ["portal-overview"] }); },
    onError: (e: Error) => setError(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError("");
    sign.mutate({
      decision,
      signed_name: String(f.get("signed_name") ?? "").trim(),
      comment: String(f.get("comment") ?? "").trim() || null,
      reserves: decision === "reserves" ? reserves.filter((r) => r.label.trim()) : [],
      confirm: f.get("confirm") === "on",
    });
  }

  return (
    <article className="portal-acc">
      <div className="row">
        <strong className="grow">{t(KIND[a.kind] ?? a.kind)}{a.scope && <> · {a.scope}</>}</strong>
        <span className={`accbadge acc-${a.state}`}>{t(ACCEPTANCE_LABEL[a.state])}</span>
        {a.round > 1 && <span className="note small">{t("passage {n}", { n: a.round })}</span>}
      </div>
      {a.request_note && <p className="note">{a.request_note}</p>}
      {a.decided_at && (
        <p className="note small">{t("Tranchée par {who} le {date}", { who: a.decided_by ?? "?", date: fmtDateTime(a.decided_at) })}</p>
      )}
      {a.decision_comment && <blockquote className="accnote">{a.decision_comment}</blockquote>}
      {a.reserves.length > 0 && (
        <ul className="small">
          {a.reserves.map((r, i) => (
            <li key={i}>{r.lifted ? "✔" : "○"} {r.label} <span className="note">({t(r.severity === "majeure" ? "majeure" : "mineure")}{r.due_at && <>, {t("avant le {date}", { date: fmtDate(r.due_at) })}</>})</span></li>
          ))}
        </ul>
      )}
      {signer && a.can_sign && !open && <button type="button" className="btn sm" onClick={() => setOpen(true)}>{t("Signer la recette")}</button>}
      {open && (
        <form className="stackv portal-sign" onSubmit={submit}>
          <fieldset className="row">
            <legend>{t("Votre décision")}</legend>
            {(["valide", "reserves", "refuse"] as const).map((d) => (
              <label key={d} className="inline"><input type="radio" name="decision" checked={decision === d} onChange={() => setDecision(d)} /> {t(ACCEPTANCE_LABEL[d])}</label>
            ))}
          </fieldset>
          {decision === "reserves" && (
            <div className="stackv">
              {reserves.map((r, i) => (
                <div className="row" key={i}>
                  <input className="grow" value={r.label} maxLength={300} placeholder={t("Point à corriger")} aria-label={t("Point à corriger")}
                    onChange={(e) => setReserves((l) => l.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
                  <select value={r.severity} aria-label={t("Gravité")} onChange={(e) => setReserves((l) => l.map((x, j) => (j === i ? { ...x, severity: e.target.value as "mineure" | "majeure" } : x)))}>
                    <option value="mineure">{t("mineure")}</option>
                    <option value="majeure">{t("majeure")}</option>
                  </select>
                  <button type="button" className="btn ghost sm" onClick={() => setReserves((l) => l.filter((_, j) => j !== i))}>{t("Retirer")}</button>
                </div>
              ))}
              <button type="button" className="btn ghost sm" onClick={() => setReserves((l) => [...l, { label: "", severity: "mineure" }])}>{t("Ajouter une réserve")}</button>
            </div>
          )}
          <label>{decision === "refuse" ? t("Pourquoi la recette est refusée") : t("Commentaire (facultatif)")}
            <textarea name="comment" rows={3} maxLength={4000} required={decision === "refuse"} />
          </label>
          <label>{t("Nom et fonction du signataire")}<input name="signed_name" required minLength={2} maxLength={160} placeholder={t("Claire Martin, DSI")} /></label>
          <label className="inline"><input type="checkbox" name="confirm" required /> {t("Je signe cette décision au nom de ma société, elle figurera au procès-verbal.")}</label>
          {error && <p className="err" role="alert">{error}</p>}
          <div className="row">
            <button className="btn" disabled={sign.isPending}>{t("Signer")}</button>
            <button type="button" className="btn ghost" onClick={() => setOpen(false)}>{t("Annuler")}</button>
          </div>
        </form>
      )}
    </article>
  );
}
