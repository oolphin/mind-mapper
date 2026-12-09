import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, Fragment, useEffect, useMemo, useState } from "react";
import {
  api, ApiError, type LogEntry, type LogQuery, type LogSettings, type LogSource, type SyslogConfig, type SystemUnit,
} from "../api";
import { fmtDateTime, t } from "../i18n";
import { SECURITY_LABELS } from "./Security";

const SOURCES: { id: LogSource; label: string; hint: string }[] = [
  { id: "audit", label: "Audit", hint: "Tout ce que les comptes ont fait dans l'application : créations, modifications, suppressions, réglages." },
  { id: "logins", label: "Connexions", hint: "Chaque tentative de connexion, réussie, refusée ou bloquée, avec l'adresse et le navigateur." },
  { id: "security", label: "Sécurité", hint: "Verrouillages, double authentification, mots de passe, certificats, RADIUS, SSO, accès de secours." },
  { id: "errors", label: "Erreurs serveur", hint: "Erreurs et avertissements de l'API, avec la route et la trace technique." },
  { id: "system", label: "Système", hint: "Journal systemd des services : API, proxy HTTPS, certificats, sauvegarde, PostgreSQL." },
];
const UNITS: { id: SystemUnit; label: string }[] = [
  { id: "api", label: "API (mind-mapper-api)" },
  { id: "proxy", label: "Proxy HTTPS (nginx ou Caddy)" },
  { id: "tls", label: "Certificats et port HTTPS" },
  { id: "backup", label: "Sauvegarde" },
  { id: "database", label: "PostgreSQL" },
];
const LOGIN_RESULTS: Record<string, string> = {
  ok: "Connexion réussie", failed: "Échec", blocked: "Refusée (bloqué)", reset: "Déblocage",
};
const LOGIN_SOURCES: Record<string, string> = {
  local: "mot de passe", radius: "RADIUS", sso: "SSO", portal: "portail client", reauth: "ressaisie", totp: "code TOTP",
};
const PERIODS: { id: string; label: string; hours: number | null }[] = [
  { id: "1h", label: "Dernière heure", hours: 1 },
  { id: "24h", label: "24 dernières heures", hours: 24 },
  { id: "7j", label: "7 derniers jours", hours: 24 * 7 },
  { id: "30j", label: "30 derniers jours", hours: 24 * 30 },
  { id: "tout", label: "Tout", hours: null },
  { id: "perso", label: "Période choisie", hours: null },
];
const STAMP: Intl.DateTimeFormatOptions = { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" };
const LEVELS: Record<string, string> = { error: "Erreur", warning: "Attention", info: "Info", debug: "Détail", critical: "Critique" };

function eventLabel(source: LogSource, e: LogEntry): string {
  if (source === "logins") return t(LOGIN_RESULTS[e.event] ?? e.event);
  if (source === "audit" || source === "security") return SECURITY_LABELS[e.event] ? t(SECURITY_LABELS[e.event]) : e.event;
  return e.event;
}

function messageOf(source: LogSource, e: LogEntry): string {
  if (source === "logins") return e.message ? t(LOGIN_SOURCES[e.message] ?? e.message) : "";
  return e.message;
}

/** Date locale saisie (datetime-local) en ISO UTC pour l'API. */
const toIso = (local: string) => (local ? new Date(local).toISOString() : undefined);

function Detail({ value }: { value: LogEntry["detail"] }) {
  if (value === null || value === undefined) return null;
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return <pre className="logdetail">{text}</pre>;
}

/** Conservation et envoi syslog / SIEM, avec ressaisie du mot de passe. */
function LogSettingsForm({ value, mfaActive }: { value: LogSettings; mfaActive: boolean }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<LogSettings>(value);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => setForm(value), [value]);
  const sl = form.syslog;
  const setSl = (patch: Partial<SyslogConfig>) => setForm((f) => ({ ...f, syslog: { ...f.syslog, ...patch } }));
  const save = useMutation({
    mutationFn: (v: { logs: LogSettings; password: string; otp: string | null }) => api.saveLogSettings(v.logs, v.password, v.otp),
    onSuccess: () => { setMsg({ ok: true, text: t("Réglages des journaux enregistrés.") }); qc.invalidateQueries({ queryKey: ["logsummary"] }); },
    onError: (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message }),
  });
  const tryIt = useMutation({
    mutationFn: () => api.testSyslog({ ...sl, enabled: true }),
    onSuccess: (r) => setTest({ ok: r.ok, text: r.message }),
    onError: (e: Error) => setTest({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message }),
  });
  const days = (k: "audit_days" | "logins_days" | "errors_days", min: number) => (
    <input type="number" min={min} max={3650} value={form[k]}
      onChange={(e) => setForm((f) => ({ ...f, [k]: Math.min(3650, Math.max(min, Number(e.target.value) || min)) }))} />
  );
  const toggleSource = (s: "audit" | "logins" | "errors", on: boolean) =>
    setSl({ sources: on ? [...new Set([...sl.sources, s])] : sl.sources.filter((x) => x !== s) });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    save.mutate({ logs: form, password: String(f.get("password") ?? ""), otp: mfaActive ? String(f.get("otp") ?? "") : null });
  }

  return (
    <form className="stackv" onSubmit={submit}>
      <h3>{t("Conservation")}</h3>
      <div className="row wrap">
        <label>{t("Journal d'audit (jours, 0 = tout garder)")}{days("audit_days", 0)}</label>
        <label>{t("Connexions (jours)")}{days("logins_days", 8)}</label>
        <label>{t("Erreurs serveur (jours)")}{days("errors_days", 1)}</label>
      </div>
      <p className="note">
        {t("Le compte de l'application ne peut rien effacer du journal d'audit : c'est la sauvegarde de la nuit qui élague, après avoir copié la base. Les connexions sont gardées au moins 8 jours, le verrouillage regarde les 7 derniers.")}
      </p>
      <h3>{t("Envoi vers un syslog ou un SIEM")}</h3>
      <label className="row">
        <input type="checkbox" checked={sl.enabled} onChange={(e) => setSl({ enabled: e.target.checked })} />
        {t("Envoyer les journaux au fil de l'eau")}
      </label>
      <div className="row wrap">
        <label>{t("Serveur")}<input value={sl.host} placeholder="siem.exemple.local" onChange={(e) => setSl({ host: e.target.value })} /></label>
        <label>{t("Port")}<input type="number" min={1} max={65535} value={sl.port} onChange={(e) => setSl({ port: Number(e.target.value) || 514 })} /></label>
        <label>{t("Transport")}
          <select value={sl.protocol} onChange={(e) => {
            const protocol = e.target.value as SyslogConfig["protocol"];
            setSl({ protocol, port: sl.port === 514 || sl.port === 6514 ? (protocol === "tls" ? 6514 : 514) : sl.port });
          }}>
            <option value="udp">UDP</option>
            <option value="tcp">TCP</option>
            <option value="tls">{t("TLS (chiffré)")}</option>
          </select>
        </label>
        <label>{t("Format")}
          <select value={sl.format} onChange={(e) => setSl({ format: e.target.value as SyslogConfig["format"] })}>
            <option value="rfc5424">{t("Syslog RFC 5424")}</option>
            <option value="cef">{t("CEF (ArcSight, QRadar, Sentinel…)")}</option>
            <option value="json">{t("JSON (Elastic, Graylog, Splunk…)")}</option>
          </select>
        </label>
        <label>{t("Facility")}
          <select value={sl.facility} onChange={(e) => setSl({ facility: Number(e.target.value) })}>
            <option value={4}>auth (4)</option>
            <option value={10}>authpriv (10)</option>
            {[16, 17, 18, 19, 20, 21, 22, 23].map((n) => <option key={n} value={n}>{`local${n - 16} (${n})`}</option>)}
          </select>
        </label>
      </div>
      <div className="row wrap">
        <span>{t("Sources envoyées :")}</span>
        {(["audit", "logins", "errors"] as const).map((s) => (
          <label key={s} className="row">
            <input type="checkbox" checked={sl.sources.includes(s)} onChange={(e) => toggleSource(s, e.target.checked)} />
            {t(s === "audit" ? "Audit et sécurité" : s === "logins" ? "Connexions" : "Erreurs serveur")}
          </label>
        ))}
      </div>
      {sl.protocol === "tls" && (
        <label>
          {t("Autorité du certificat du collecteur (PEM), si elle n'est pas reconnue par le système")}
          <textarea rows={4} value={sl.ca_pem} placeholder="-----BEGIN CERTIFICATE-----" onChange={(e) => setSl({ ca_pem: e.target.value })} />
        </label>
      )}
      <div className="row">
        <button type="button" className="btn ghost" disabled={!sl.host || tryIt.isPending} onClick={() => { setTest(null); tryIt.mutate(); }}>
          {tryIt.isPending ? t("Envoi…") : t("Envoyer un message de test")}
        </button>
        {test && <span className={test.ok ? "ok" : "err"} role="status">{test.text}</span>}
      </div>
      <p className="note">
        {t("Les nouvelles lignes partent toutes les 10 secondes. Si le collecteur ne répond pas, rien n'est perdu : l'envoi reprend là où il s'était arrêté.")}
      </p>
      <p className="note">{t("Confirmez avec votre mot de passe pour enregistrer.")}</p>
      <div className="row">
        <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>
        {mfaActive && (
          <label>{t("Code")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
        )}
      </div>
      {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
      <div><button className="btn" disabled={save.isPending}>{t("Enregistrer les réglages des journaux")}</button></div>
    </form>
  );
}

/** Onglet Journaux : audit, connexions, sécurité, erreurs du serveur et journaux système, avec filtres et export. */
export function Logs({ mfaActive = false }: { mfaActive?: boolean }) {
  const [source, setSource] = useState<LogSource>("security");
  const [period, setPeriod] = useState("24h");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [q, setQ] = useState("");
  const [who, setWho] = useState("");
  const [ip, setIp] = useState("");
  const [event, setEvent] = useState("");
  const [level, setLevel] = useState("");
  const [unit, setUnit] = useState<SystemUnit>("api");
  const [lines, setLines] = useState(500);
  const [live, setLive] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [exportErr, setExportErr] = useState("");
  // La recherche part un instant après la frappe, pas à chaque lettre
  const [qDelayed, setQDelayed] = useState("");
  useEffect(() => { const id = setTimeout(() => setQDelayed(q), 350); return () => clearTimeout(id); }, [q]);

  const summary = useQuery({ queryKey: ["logsummary"], queryFn: api.logSummary, refetchInterval: 60_000 });

  const filters: LogQuery = useMemo(() => {
    const p = PERIODS.find((x) => x.id === period);
    const since = period === "perso" ? toIso(from) : p?.hours ? new Date(Date.now() - p.hours * 3600_000).toISOString() : undefined;
    const until = period === "perso" ? toIso(to) : undefined;
    const f: LogQuery = { since, until, q: qDelayed, who, ip, event, level };
    if (source === "system") Object.assign(f, { unit, lines, who: undefined, ip: undefined, event: undefined });
    return f;
    // La période glissante est recalculée à chaque changement de filtre ou actualisation
  }, [period, from, to, qDelayed, who, ip, event, level, source, unit, lines]);

  const page = useInfiniteQuery({
    queryKey: ["logs", source, filters],
    queryFn: ({ pageParam }) => api.logs(source, { ...filters, before_id: pageParam ?? undefined }),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before,
    refetchInterval: live ? 15_000 : false,
  });
  const entries = page.data?.pages.flatMap((p) => p.entries) ?? [];

  const exporter = useMutation({
    mutationFn: (format: "csv" | "json") => api.exportLogs(source, format, filters),
    onMutate: () => setExportErr(""),
    onError: (e: Error) => setExportErr(e.message),
  });

  const switchSource = (s: LogSource) => { setSource(s); setEvent(""); setOpen(null); };
  const reset = () => { setQ(""); setWho(""); setIp(""); setEvent(""); setLevel(""); setPeriod("24h"); };
  const s24 = summary.data?.last_24h;
  const events = source === "logins" ? Object.keys(LOGIN_RESULTS) : (summary.data?.actions ?? []);
  const showAgent = source === "logins";
  const current = SOURCES.find((x) => x.id === source)!;

  return (
    <div className="stackv logs">
      <div className="card stackv">
        <div className="row between">
          <h2>{t("Journaux")}</h2>
          <label className="row">
            <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />
            {t("Suivre en direct")}
          </label>
        </div>
        {s24 && (
          <div className="kpis">
            <button className="kpi" onClick={() => { switchSource("logins"); setEvent("failed"); setPeriod("24h"); }}>
              <b>{s24.failed}</b><span>{t("échecs de connexion en 24 h")}</span>
            </button>
            <button className="kpi" onClick={() => { switchSource("logins"); setEvent("blocked"); setPeriod("24h"); }}>
              <b>{s24.blocked}</b><span>{t("connexions refusées (bloqué)")}</span>
            </button>
            <button className="kpi" onClick={() => { switchSource("security"); setLevel("error"); setPeriod("24h"); }}>
              <b className={s24.locks ? "err" : undefined}>{s24.locks}</b><span>{t("verrouillages")}</span>
            </button>
            <button className="kpi" onClick={() => { switchSource("errors"); setLevel("error"); setPeriod("24h"); }}>
              <b className={s24.errors ? "err" : undefined}>{s24.errors}</b><span>{t("erreurs du serveur")}</span>
            </button>
          </div>
        )}
        <div className="logtabs" role="tablist" aria-label={t("Source")}>
          {SOURCES.map((s) => (
            <button key={s.id} role="tab" aria-selected={source === s.id} className={source === s.id ? "on" : undefined}
              onClick={() => switchSource(s.id)} title={t(s.hint)}>
              {t(s.label)}
            </button>
          ))}
        </div>
        <p className="note">{t(current.hint)}</p>
        <div className="filterbar logfilters">
          <input className="fsearch" type="search" placeholder={t("Rechercher…")} value={q} onChange={(e) => setQ(e.target.value)}
            aria-label={t("Rechercher")} />
          <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label={t("Période")}>
            {PERIODS.map((p) => <option key={p.id} value={p.id}>{t(p.label)}</option>)}
          </select>
          {period === "perso" && (
            <>
              <input type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} aria-label={t("Du")} />
              <input type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} aria-label={t("Au")} />
            </>
          )}
          <select value={level} onChange={(e) => setLevel(e.target.value)} aria-label={t("Niveau")}>
            <option value="">{t("Tous les niveaux")}</option>
            <option value="warning">{t("Attention et erreurs")}</option>
            <option value="error">{t("Erreurs seulement")}</option>
          </select>
          {source === "system" ? (
            <>
              <select value={unit} onChange={(e) => setUnit(e.target.value as SystemUnit)} aria-label={t("Service")}>
                {UNITS.map((u) => <option key={u.id} value={u.id}>{t(u.label)}</option>)}
              </select>
              <select value={lines} onChange={(e) => setLines(Number(e.target.value))} aria-label={t("Lignes")}>
                {[100, 500, 2000, 5000].map((n) => <option key={n} value={n}>{t("{n} lignes", { n })}</option>)}
              </select>
            </>
          ) : (
            <>
              {source !== "errors" && (
                <input className="fsearch" placeholder={t("Compte")} value={who} onChange={(e) => setWho(e.target.value)} aria-label={t("Compte")} />
              )}
              <input className="fsearch" placeholder={t("Adresse IP")} value={ip} onChange={(e) => setIp(e.target.value.trim())} aria-label={t("Adresse IP")} />
              {source !== "errors" && (
                <select value={event} onChange={(e) => setEvent(e.target.value)} aria-label={t("Événement")}>
                  <option value="">{t("Tous les événements")}</option>
                  {events.map((a) => (
                    <option key={a} value={a}>
                      {source === "logins" ? t(LOGIN_RESULTS[a]) : SECURITY_LABELS[a] ? t(SECURITY_LABELS[a]) : a}
                    </option>
                  ))}
                </select>
              )}
            </>
          )}
          <button className="btn ghost sm" onClick={reset}>{t("Effacer les filtres")}</button>
        </div>
        <div className="row between">
          <span className="note">
            {page.data ? t("{n} lignes affichées", { n: entries.length }) + (page.hasNextPage ? " · " + t("il y en a d'autres plus anciennes") : "") : ""}
          </span>
          <div className="row">
            <button className="btn ghost sm" onClick={() => page.refetch()} disabled={page.isFetching}>{t("Actualiser")}</button>
            <button className="btn ghost sm" onClick={() => exporter.mutate("csv")} disabled={exporter.isPending}>{t("Exporter CSV")}</button>
            <button className="btn ghost sm" onClick={() => exporter.mutate("json")} disabled={exporter.isPending}>{t("Exporter JSON")}</button>
          </div>
        </div>
        {exportErr && <p className="err" role="alert">{exportErr}</p>}
        {page.isPending && <p>{t("Chargement…")}</p>}
        {page.error && <p className="err" role="alert">{page.error.message}</p>}
        {page.data && entries.length === 0 && <p className="empty">{t("Aucune ligne pour ces filtres.")}</p>}
        {entries.length > 0 && (
          <div className="scroll logscroll">
            <table className="logtable">
              <thead>
                <tr>
                  <th>{t("Date")}</th><th>{t("Niveau")}</th><th>{t("Événement")}</th>
                  {source !== "system" && source !== "errors" && <th>{t("Compte")}</th>}
                  {source !== "system" && <th>{t("Adresse")}</th>}
                  {showAgent && <th>{t("Navigateur")}</th>}
                  <th>{source === "logins" ? t("Voie") : t("Message")}</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => {
                  const key = String(e.id);
                  const hasDetail = e.detail !== null && e.detail !== undefined;
                  const cols = 4 + (source !== "system" && source !== "errors" ? 1 : 0) + (source !== "system" ? 1 : 0) + (showAgent ? 1 : 0);
                  return (
                    <Fragment key={key}>
                      <tr className={`lv-${e.level}${hasDetail ? " clickable" : ""}`} onClick={() => hasDetail && setOpen(open === key ? null : key)}
                        aria-expanded={hasDetail ? open === key : undefined}>
                        <td className="nowrap mono">{fmtDateTime(e.at, STAMP)}</td>
                        <td><span className={`lvl lvl-${e.level}`}>{t(LEVELS[e.level] ?? e.level)}</span></td>
                        <td>{eventLabel(source, e)}</td>
                        {source !== "system" && source !== "errors" && (
                          <td>{e.who ? <button className="linkbtn" onClick={(ev) => { ev.stopPropagation(); setWho(e.who ?? ""); }}>{e.who}</button> : "—"}</td>
                        )}
                        {source !== "system" && (
                          <td className="mono">{e.ip ? <button className="linkbtn" onClick={(ev) => { ev.stopPropagation(); setIp(e.ip ?? ""); }}>{e.ip}</button> : "—"}</td>
                        )}
                        {showAgent && <td className="logagent" title={e.agent ?? ""}>{e.agent ?? "—"}</td>}
                        <td className="logmsg">{messageOf(source, e)}{hasDetail && <span className="chev" aria-hidden="true">{open === key ? " ▾" : " ▸"}</span>}</td>
                      </tr>
                      {open === key && hasDetail && (
                        <tr className="logopen"><td colSpan={cols}><Detail value={e.detail} /></td></tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {page.hasNextPage && (
          <div><button className="btn ghost" onClick={() => page.fetchNextPage()} disabled={page.isFetchingNextPage}>{t("Charger la suite")}</button></div>
        )}
      </div>
      {summary.data && (
        <details className="card">
          <summary><b>{t("Conservation et envoi syslog / SIEM")}</b></summary>
          <LogSettingsForm value={summary.data.settings} mfaActive={mfaActive} />
        </details>
      )}
    </div>
  );
}
