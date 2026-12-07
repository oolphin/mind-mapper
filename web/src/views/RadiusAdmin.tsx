// Onglet administrateur « RADIUS » : comptes du domaine vérifiés par un ou plusieurs serveurs
// RADIUS (NPS, FreeRADIUS, privacyIDEA…), et essai en direct avec affichage des attributs reçus.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import {
  api, ApiError, type RadiusConfig, type RadiusConfigIn, type RadiusGroupRule, type RadiusMethod, type RadiusTestIn,
  type RadiusTestResult,
} from "../api";
import { t } from "../i18n";

const METHODS: [RadiusMethod, string][] = [
  ["pap", "PAP : mot de passe masqué par le secret partagé (OTP, privacyIDEA, LDAP derrière FreeRADIUS)"],
  ["chap", "CHAP : défi MD5, le serveur doit connaître le mot de passe en clair"],
  ["mschap", "MS-CHAP v1 : ancien protocole Windows, à éviter"],
  ["mschapv2", "MS-CHAPv2 : Windows NPS avec Active Directory (recommandé avec NPS)"],
  ["eap-md5", "EAP-MD5 : défi MD5 transporté dans EAP"],
  ["eap-mschapv2", "EAP-MSCHAPv2 : MS-CHAPv2 transporté dans EAP"],
];

const SHORT: Record<RadiusMethod, string> = {
  pap: "PAP", chap: "CHAP", mschap: "MS-CHAP v1", mschapv2: "MS-CHAPv2", "eap-md5": "EAP-MD5", "eap-mschapv2": "EAP-MSCHAPv2",
};

interface ServerRow { host: string; port: number; label: string; has_secret: boolean; secret: string }

const lines = (v: string) => v.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);

export function RadiusAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["radius-admin"], queryFn: api.radiusAdmin });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [servers, setServers] = useState<ServerRow[]>([]);
  const [rules, setRules] = useState<RadiusGroupRule[]>([]);
  const [format, setFormat] = useState<RadiusConfig["user_format"]>("as_typed");

  useEffect(() => {
    if (!q.data) return;
    setServers(q.data.servers.map((s) => ({ ...s, secret: "" })));
    setRules(q.data.group_rules);
    setFormat(q.data.user_format);
  }, [q.data]);

  const fail = (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message });
  const save = useMutation({
    mutationFn: api.saveRadius,
    onSuccess: (data) => {
      qc.setQueryData(["radius-admin"], data);
      qc.invalidateQueries({ queryKey: ["settings"] });
      setMsg({ ok: true, text: t("Réglages enregistrés.") });
    },
    onError: fail,
  });

  if (!q.data) return <section className="card"><p>{t("Chargement…")}</p></section>;
  const c = q.data;

  function setServer(i: number, patch: Partial<ServerRow>) {
    setServers((list) => list.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  }
  function move(i: number, d: -1 | 1) {
    setServers((list) => {
      const next = [...list];
      const [s] = next.splice(i, 1);
      next.splice(i + d, 0, s);
      return next;
    });
  }

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: RadiusConfigIn = {
      enabled: f.get("enabled") === "on",
      // Un secret vide garde celui enregistré : le serveur ne renvoie jamais les secrets.
      servers: servers.filter((s) => s.host.trim()).map((s) => ({
        host: s.host.trim(), port: Number(s.port) || 1812, label: s.label.trim(), ...(s.secret ? { secret: s.secret } : {}),
      })),
      method: String(f.get("method")) as RadiusMethod,
      timeout: Number(f.get("timeout") || 3),
      retries: Number(f.get("retries") || 0),
      nas_identifier: String(f.get("nas_identifier") ?? "").trim(),
      nas_ip: String(f.get("nas_ip") ?? "").trim(),
      require_message_authenticator: f.get("require_ma") === "on",
      domains: lines(String(f.get("domains") ?? "")),
      user_format: format,
      netbios: String(f.get("netbios") ?? "").trim(),
      auto_create: f.get("auto_create") === "on",
      default_admin: f.get("default_admin") === "on",
      group_attribute: String(f.get("group_attribute")) as RadiusConfig["group_attribute"],
      group_rules: rules.filter((r) => r.value.trim()).map((r) => ({ value: r.value.trim(), admin: r.admin })),
      required_groups: lines(String(f.get("required_groups") ?? "")),
      require_app_totp: f.get("require_app_totp") === "on",
    };
    setMsg(null);
    save.mutate(body);
  }

  return (
    <div className="stackv">
      <form className="card stackv narrow" onSubmit={submit}>
        <h2>{t("Comptes du domaine (RADIUS)")}</h2>
        <p className="note">{t("Les personnes de l'entreprise se connectent avec leur compte habituel, vérifié par votre serveur RADIUS (Windows NPS, FreeRADIUS, privacyIDEA…). Les comptes locaux continuent de fonctionner, même si le serveur ne répond plus.")}</p>
        {c.local_admins === 0 && (
          <p className="err" role="alert">{t("Aucun administrateur local actif : gardez au moins un compte administrateur local, c'est votre accès de secours si le serveur RADIUS tombe.")}</p>
        )}
        {!c.can_store_secret && (
          <p className="err" role="alert">{t("Clé de chiffrement des secrets absente : relancez l'installation pour la créer")}</p>
        )}
        <label className="chk"><input type="checkbox" name="enabled" defaultChecked={c.enabled} /> {t("Activer la connexion des comptes du domaine")}</label>
        {c.radius_accounts > 0 && <p className="note small">{t("{n} compte(s) du domaine déjà créé(s).", { n: c.radius_accounts })}</p>}

        <fieldset className="stackv">
          <legend>{t("Serveurs")}</legend>
          <p className="note small">{t("Essayés dans l'ordre : le suivant n'est interrogé que si le précédent ne répond pas. Un refus du premier serveur est définitif.")}</p>
          {servers.map((s, i) => (
            <div className="stackv radius-server" key={i}>
              <div className="row">
                <strong>{i === 0 ? t("Serveur principal") : t("Secours {n}", { n: i })}</strong>
                <span className="grow" />
                {i > 0 && <button type="button" className="btn ghost sm" onClick={() => move(i, -1)} aria-label={t("Monter")}>↑</button>}
                {i < servers.length - 1 && <button type="button" className="btn ghost sm" onClick={() => move(i, 1)} aria-label={t("Descendre")}>↓</button>}
                <button type="button" className="btn ghost sm" onClick={() => setServers((l) => l.filter((_, j) => j !== i))}>{t("Retirer")}</button>
              </div>
              <div className="row">
                <label className="grow">{t("Adresse")}<input value={s.host} onChange={(e) => setServer(i, { host: e.target.value })} placeholder="10.0.0.10" required /></label>
                <label>{t("Port")}<input type="number" min={1} max={65535} value={s.port} onChange={(e) => setServer(i, { port: Number(e.target.value) })} /></label>
                <label>{t("Nom")}<input value={s.label} onChange={(e) => setServer(i, { label: e.target.value })} placeholder="dc1" maxLength={60} /></label>
              </div>
              <label>{t("Secret partagé")}
                <input type="password" autoComplete="new-password" value={s.secret} maxLength={128}
                  onChange={(e) => setServer(i, { secret: e.target.value })}
                  placeholder={s.has_secret ? t("enregistré, laissez vide pour le garder") : ""} />
              </label>
            </div>
          ))}
          {servers.length < 4 && (
            <div className="row">
              <button type="button" className="btn ghost sm"
                onClick={() => setServers((l) => [...l, { host: "", port: 1812, label: "", has_secret: false, secret: "" }])}>
                {t("Ajouter un serveur")}
              </button>
            </div>
          )}
          <p className="note small">{t("Le secret est chiffré en base et n'est jamais réaffiché. Côté serveur, déclarez cette application comme client RADIUS avec son adresse IP.")}</p>
        </fieldset>

        <fieldset className="stackv">
          <legend>{t("Protocole")}</legend>
          <label>{t("Méthode d'authentification")}
            <select name="method" defaultValue={c.method}>
              {METHODS.map(([m, label]) => <option key={m} value={m}>{t(label)}</option>)}
            </select>
          </label>
          <div className="row">
            <label>{t("Délai d'attente (s)")}<input name="timeout" type="number" min={1} max={30} defaultValue={c.timeout} /></label>
            <label>{t("Nouvelles tentatives")}<input name="retries" type="number" min={0} max={5} defaultValue={c.retries} /></label>
          </div>
          <div className="row">
            <label className="grow">{t("NAS-Identifier")}<input name="nas_identifier" defaultValue={c.nas_identifier} maxLength={64} /></label>
            <label className="grow">{t("NAS-IP-Address (facultatif)")}<input name="nas_ip" defaultValue={c.nas_ip} placeholder="10.0.0.5" maxLength={15} /></label>
          </div>
          <label className="chk"><input type="checkbox" name="require_ma" defaultChecked={c.require_message_authenticator} /> {t("Exiger le Message-Authenticator dans les réponses")}</label>
          <p className="note small">{t("Protection contre l'attaque BlastRADIUS (CVE-2024-3596). À ne décocher que pour un ancien serveur qui ne l'envoie pas : le test ci-dessous vous le dira.")}</p>
        </fieldset>

        <fieldset className="stackv">
          <legend>{t("Comptes concernés")}</legend>
          <label>{t("Domaines routés vers RADIUS (un par ligne)")}
            <textarea name="domains" rows={2} defaultValue={c.domains.join("\n")} placeholder="corp.local" />
            <span className="note small">{t("Une personne qui saisit jdupont@corp.local passe par RADIUS. Liste vide : tout identifiant sans compte local. Un compte local garde toujours la priorité.")}</span>
          </label>
          <label>{t("Nom envoyé au serveur")}
            <select value={format} onChange={(e) => setFormat(e.target.value as RadiusConfig["user_format"])}>
              <option value="as_typed">{t("Tel que saisi (jdupont@corp.local)")}</option>
              <option value="strip">{t("Sans le domaine (jdupont)")}</option>
              <option value="netbios">{t("Format Windows (CORP\\jdupont)")}</option>
            </select>
          </label>
          {format === "netbios" && (
            <label>{t("Nom NetBIOS du domaine")}<input name="netbios" defaultValue={c.netbios} placeholder="CORP" maxLength={15} required /></label>
          )}
          <label className="chk"><input type="checkbox" name="auto_create" defaultChecked={c.auto_create} /> {t("Créer le compte à la première connexion réussie")}</label>
          <p className="note small">{t("Décoché : seuls les comptes du domaine créés à l'avance dans l'onglet Comptes peuvent entrer.")}</p>
          <label className="chk"><input type="checkbox" name="default_admin" defaultChecked={c.default_admin} /> {t("Les comptes créés sont administrateurs")}</label>
        </fieldset>

        <fieldset className="stackv">
          <legend>{t("Groupes")}</legend>
          <label>{t("Attribut lu dans la réponse")}
            <select name="group_attribute" defaultValue={c.group_attribute}>
              <option value="class">{t("Class (25), le plus courant avec NPS")}</option>
              <option value="filter_id">{t("Filter-Id (11)")}</option>
            </select>
          </label>
          <p className="note small">{t("Si des règles existent, le rôle administrateur est recalculé à chaque connexion d'après la valeur reçue.")}</p>
          {rules.map((r, i) => (
            <div className="row" key={i}>
              <label className="grow">{t("Valeur reçue")}
                <input value={r.value} maxLength={200} onChange={(e) => setRules((l) => l.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
              </label>
              <label className="inline"><input type="checkbox" checked={r.admin}
                onChange={(e) => setRules((l) => l.map((x, j) => (j === i ? { ...x, admin: e.target.checked } : x)))} /> {t("Administrateur")}</label>
              <button type="button" className="btn ghost sm" onClick={() => setRules((l) => l.filter((_, j) => j !== i))}>{t("Retirer")}</button>
            </div>
          ))}
          <div className="row">
            <button type="button" className="btn ghost sm" onClick={() => setRules((l) => [...l, { value: "", admin: true }])}>{t("Ajouter une règle")}</button>
          </div>
          <label>{t("Valeurs exigées pour entrer (une par ligne, facultatif)")}
            <textarea name="required_groups" rows={2} defaultValue={c.required_groups.join("\n")} placeholder="mm-users" />
          </label>
        </fieldset>

        <fieldset className="stackv">
          <legend>{t("Double authentification")}</legend>
          <p className="note small">{t("Si le serveur demande un second facteur (Access-Challenge : SMS, jeton OTP, notification), l'écran de connexion affiche sa question et renvoie la réponse. Le TOTP de l'application s'ajoute par-dessus pour les personnes qui l'ont activé.")}</p>
          <label className="chk"><input type="checkbox" name="require_app_totp" defaultChecked={c.require_app_totp} /> {t("Exiger aussi le TOTP de l'application pour les comptes du domaine")}</label>
        </fieldset>

        {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
        <div className="row"><button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button></div>
      </form>
      {/* Remonté après chaque enregistrement : serveurs et méthode à jour */}
      <RadiusTest key={`${c.method}:${c.servers.map((s) => `${s.host}:${s.port}`).join(",")}`} config={c} />
    </div>
  );
}

function RadiusTest({ config }: { config: RadiusConfig }) {
  const [target, setTarget] = useState<"saved" | "other">(config.servers.length ? "saved" : "other");
  const [result, setResult] = useState<RadiusTestResult | null>(null);
  const [last, setLast] = useState<RadiusTestIn | null>(null);
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: api.testRadius,
    onSuccess: (r) => { setResult(r); setError(""); },
    onError: (e: Error) => { setResult(null); setError(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message); },
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: RadiusTestIn = {
      username: String(f.get("username") ?? "").trim(),
      password: String(f.get("password") ?? ""),
      method: String(f.get("method")) as RadiusMethod,
      timeout: Number(f.get("timeout") || config.timeout),
    };
    if (target === "other") {
      body.host = String(f.get("host") ?? "").trim();
      body.port = Number(f.get("port") || 1812);
      const secret = String(f.get("secret") ?? "");
      if (secret) body.secret = secret;
    }
    setLast(body);
    run.mutate(body);
  }

  function answer(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!last || !result?.state) return;
    const code = String(new FormData(e.currentTarget).get("code") ?? "");
    run.mutate({ ...last, password: code, state: result.state, server_index: result.server_index });
  }

  const OUTCOME: Record<RadiusTestResult["outcome"], [string, string]> = {
    accept: ["Access-Accept : identifiants acceptés", "ok"],
    reject: ["Access-Reject : refusé par le serveur", "err"],
    challenge: ["Access-Challenge : le serveur demande un second facteur", "note"],
    timeout: ["Pas de réponse", "err"],
    error: ["Erreur", "err"],
  };

  return (
    <div className="card stackv narrow">
      <h2>{t("Tester RADIUS")}</h2>
      <p className="note">{t("Envoie une vraie demande d'authentification et affiche la réponse du serveur, attributs compris. Le mot de passe saisi n'est ni enregistré ni écrit au journal.")}</p>
      <form className="stackv" onSubmit={submit}>
        <div className="row">
          <label className="inline"><input type="radio" name="target" checked={target === "saved"} disabled={!config.servers.length}
            onChange={() => setTarget("saved")} /> {t("Serveurs enregistrés")}</label>
          <label className="inline"><input type="radio" name="target" checked={target === "other"}
            onChange={() => setTarget("other")} /> {t("Un autre serveur")}</label>
        </div>
        {target === "other" && (
          <>
            <div className="row">
              <label className="grow">{t("Adresse")}<input name="host" required placeholder="10.0.0.10" /></label>
              <label>{t("Port")}<input name="port" type="number" min={1} max={65535} defaultValue={1812} /></label>
            </div>
            <label>{t("Secret partagé")}<input name="secret" type="password" autoComplete="new-password" maxLength={128}
              placeholder={t("vide : celui enregistré pour ce serveur")} /></label>
          </>
        )}
        <div className="row">
          <label className="grow">{t("Méthode")}
            <select name="method" defaultValue={config.method}>
              {METHODS.map(([m]) => <option key={m} value={m}>{SHORT[m]}</option>)}
            </select>
          </label>
          <label>{t("Délai d'attente (s)")}<input name="timeout" type="number" min={1} max={30} defaultValue={config.timeout} /></label>
        </div>
        <div className="row">
          <label className="grow">{t("Identifiant de test")}<input name="username" required autoComplete="off" placeholder="jdupont@corp.local" /></label>
          <label className="grow">{t("Mot de passe")}<input name="password" type="password" required autoComplete="new-password" /></label>
        </div>
        <div className="row"><button className="btn ghost" disabled={run.isPending}>{run.isPending ? t("Test en cours…") : t("Lancer le test")}</button></div>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {result && (
        <div className="stackv radius-result" role="status">
          <p className={OUTCOME[result.outcome][1]}><strong>{t(OUTCOME[result.outcome][0])}</strong>
            {result.message && result.outcome !== "accept" && <> · {result.message}</>}</p>
          <table>
            <tbody>
              <tr><th>{t("Serveur")}</th><td className="mono">{result.server || result.tried.join(", ") || "—"}</td></tr>
              {result.tried.length > 1 && <tr><th>{t("Serveurs essayés")}</th><td className="mono">{result.tried.join(" → ")}</td></tr>}
              <tr><th>{t("Nom envoyé")}</th><td className="mono">{result.sent_username}</td></tr>
              <tr><th>{t("Durée")}</th><td>{result.elapsed_ms} ms</td></tr>
              {(result.outcome === "accept" || result.outcome === "reject" || result.outcome === "challenge") && (
                <tr><th>Message-Authenticator</th><td>
                  {result.message_authenticator === "valid"
                    ? <span className="tag good">{t("présent et valide")}</span>
                    : <span className="tag bad">{t("absent : serveur exposé à BlastRADIUS")}</span>}
                </td></tr>
              )}
              {result.server_proof !== null && (
                <tr><th>{t("Preuve du serveur (MS-CHAPv2)")}</th><td>
                  {result.server_proof ? <span className="tag good">{t("vérifiée")}</span> : <span className="tag bad">{t("invalide")}</span>}
                </td></tr>
              )}
              {result.outcome === "accept" && (
                <>
                  <tr><th>{t("Groupes lus")}</th><td className="mono">{result.groups.join(", ") || "—"}</td></tr>
                  <tr><th>{t("Connexion à l'application")}</th><td>
                    {result.would_be_allowed ? <span className="tag good">{t("autorisée")}</span> : <span className="tag bad">{t("refusée par les règles de groupe")}</span>}
                    {result.would_be_admin !== null && <> <span className="tag">{result.would_be_admin ? t("administrateur") : t("utilisateur")}</span></>}
                  </td></tr>
                </>
              )}
            </tbody>
          </table>
          {result.reply_messages.length > 0 && (
            <p className="note">{t("Message du serveur :")} {result.reply_messages.join(" ")}</p>
          )}
          {result.attributes.length > 0 && (
            <>
              <strong>{t("Attributs renvoyés")}</strong>
              <table>
                <thead><tr><th>{t("Attribut")}</th><th>{t("Valeur")}</th></tr></thead>
                <tbody>
                  {result.attributes.map((a, i) => <tr key={i}><td className="mono">{a.name}</td><td className="mono wrap">{a.value}</td></tr>)}
                </tbody>
              </table>
            </>
          )}
          {result.outcome === "challenge" && result.state && (
            <form className="row" onSubmit={answer}>
              <label className="grow">{t("Réponse au second facteur")}<input name="code" required autoComplete="one-time-code" maxLength={128} /></label>
              <button className="btn ghost" disabled={run.isPending}>{t("Envoyer la réponse")}</button>
            </form>
          )}
          {result.outcome === "timeout" && (
            <p className="note small">{t("Vérifiez l'adresse, le port (1812 en général), le pare-feu, et que cette application est déclarée comme client sur le serveur. Avec un mauvais secret partagé, la plupart des serveurs ne répondent pas du tout.")}</p>
          )}
        </div>
      )}
    </div>
  );
}
