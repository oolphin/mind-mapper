// Onglet administrateur « SSO » : fournisseurs OpenID Connect et SAML 2.0, règles de groupes,
// vérification de la configuration et essai complet avec un vrai compte.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError } from "../api";
import { fmtDateTime, t } from "../i18n";
import {
  blankProvider, type SsoCheck, type SsoConfig, type SsoKind, type SsoProvider, type SsoProviderOut, ssoApi,
  type SsoTestResult,
} from "../sso";

interface Draft extends SsoProvider {
  domainsText: string;
  requiredText: string;
  out?: SsoProviderOut;
}

const lines = (v: string) => v.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);

function draftOf(p: SsoProviderOut): Draft {
  return { ...p, client_secret: "", domainsText: p.domains.join("\n"), requiredText: p.required_groups.join("\n"), out: p };
}

function toProvider(d: Draft): SsoProvider {
  const { domainsText, requiredText, out, ...rest } = d;
  void out;
  return {
    ...rest,
    client_secret: d.client_secret ? d.client_secret : null,
    domains: lines(domainsText),
    required_groups: lines(requiredText),
    rules: d.rules.filter((r) => r.value.trim()).map((r) => ({ ...r, value: r.value.trim() })),
    idp_certs: d.idp_certs.filter((c) => c.trim()),
  };
}

const message = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);

/** Valeur à copier dans la console du fournisseur d'identité. */
function Copy({ label, value }: { label: string; value: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="sso-copy">
      <span className="note small">{label}</span>
      <code>{value}</code>
      <button type="button" className="btn ghost sm" onClick={() => {
        void navigator.clipboard?.writeText(value).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); });
      }}>{done ? t("Copié") : t("Copier")}</button>
    </div>
  );
}

export function SsoAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["sso-admin"], queryFn: ssoApi.config });
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [publicUrl, setPublicUrl] = useState("");
  const [first, setFirst] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    if (!q.data) return;
    setDrafts(q.data.providers.map(draftOf));
    setPublicUrl(q.data.public_url);
    setFirst(q.data.sso_first);
  }, [q.data]);

  const save = useMutation({
    mutationFn: () => ssoApi.save({ providers: drafts.map(toProvider), public_url: publicUrl.trim(), sso_first: first }),
    onSuccess: (data) => {
      qc.setQueryData(["sso-admin"], data);
      qc.invalidateQueries({ queryKey: ["settings"] });
      setMsg({ ok: true, text: t("Réglages enregistrés.") });
    },
    onError: (e: Error) => setMsg({ ok: false, text: message(e) }),
  });

  if (!q.data) return <section className="card"><p>{t("Chargement…")}</p></section>;
  const c = q.data;

  const patch = (i: number, p: Partial<Draft>) => setDrafts((l) => l.map((d, j) => (j === i ? { ...d, ...p } : d)));
  function add(kind: SsoKind) {
    const used = new Set(drafts.map((d) => d.id));
    let n = 1;
    while (used.has(kind === "oidc" ? `oidc-${n}` : `saml-${n}`)) n += 1;
    const p = blankProvider(kind, n);
    setDrafts((l) => [...l, { ...p, domainsText: "", requiredText: "" }]);
    setOpen(drafts.length);
  }

  return (
    <div className="stackv">
      <form className="card stackv narrow" onSubmit={(e) => { e.preventDefault(); setMsg(null); save.mutate(); }}>
        <h2>{t("Connexion unique (SSO)")}</h2>
        <p className="note">{t("Les personnes se connectent avec le compte de leur organisation, par OpenID Connect (Entra ID, Keycloak, Google, Okta…) ou SAML 2.0 (ADFS, Shibboleth, LemonLDAP…). Les comptes locaux et RADIUS continuent de fonctionner à côté.")}</p>
        {c.local_admins === 0 && (
          <p className="err" role="alert">{t("Aucun administrateur local actif : gardez au moins un compte administrateur local, c'est votre accès de secours si le fournisseur d'identité tombe.")}</p>
        )}
        {!c.can_store_secret && (
          <p className="err" role="alert">{t("Clé de chiffrement des secrets absente : relancez l'installation pour la créer")}</p>
        )}
        <label>{t("Adresse publique de l'application")}
          <input value={publicUrl} onChange={(e) => setPublicUrl(e.target.value)} placeholder={c.base_url} maxLength={300} />
          <span className="note small">{t("Vide : {url}. Elle sert à construire les adresses de retour à déclarer chez le fournisseur.", { url: c.base_url })}</span>
        </label>
        <label className="chk"><input type="checkbox" checked={first} onChange={(e) => setFirst(e.target.checked)} /> {t("Mettre les boutons SSO en avant sur l'écran de connexion")}</label>
        <p className="note small">{t("Le formulaire mot de passe reste à un clic, pour les comptes locaux et le compte de secours.")}</p>

        {drafts.length === 0 && <p className="note">{t("Aucun fournisseur. Ajoutez-en un ci-dessous.")}</p>}
        {drafts.map((d, i) => (
          <ProviderCard key={i} d={d} config={c} open={open === i} onToggle={() => setOpen(open === i ? null : i)}
            onChange={(p) => patch(i, p)} onRemove={() => {
              if (confirm(t("Retirer le fournisseur « {name} » ? Les comptes déjà créés restent, sans pouvoir se connecter par lui.", { name: d.label }))) {
                setDrafts((l) => l.filter((_, j) => j !== i));
              }
            }} />
        ))}
        <div className="row">
          {drafts.length < 8 && <>
            <button type="button" className="btn ghost sm" onClick={() => add("oidc")}>{t("Ajouter un fournisseur OpenID Connect")}</button>
            <button type="button" className="btn ghost sm" onClick={() => add("saml")}>{t("Ajouter un fournisseur SAML")}</button>
          </>}
        </div>
        {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
        <div className="row"><button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button></div>
      </form>
      <TestResult />
    </div>
  );
}

function ProviderCard({ d, config, open, onToggle, onChange, onRemove }: {
  d: Draft; config: SsoConfig; open: boolean; onToggle: () => void; onChange: (p: Partial<Draft>) => void; onRemove: () => void;
}) {
  const [check, setCheck] = useState<SsoCheck | null>(null);
  const [error, setError] = useState("");
  const [meta, setMeta] = useState("");
  const verify = useMutation({
    mutationFn: () => ssoApi.check(toProvider(d)),
    onSuccess: (r) => { setCheck(r); setError(""); },
    onError: (e: Error) => { setCheck(null); setError(message(e)); },
  });
  const readMeta = useMutation({
    mutationFn: () => ssoApi.metadata(meta),
    onSuccess: (r) => {
      onChange({ idp_entity_id: r.entity_id, idp_sso_url: r.sso_url, idp_certs: r.certs });
      setMeta("");
      setError("");
    },
    onError: (e: Error) => setError(message(e)),
  });
  const test = useMutation({
    mutationFn: () => ssoApi.startTest(d.id),
    onSuccess: (r) => window.location.assign(r.url),
    onError: (e: Error) => setError(message(e)),
  });
  const saved = d.out && d.out.kind === d.kind;
  const ep = d.out?.endpoints;
  const setRule = (i: number, p: Partial<SsoProvider["rules"][number]>) =>
    onChange({ rules: d.rules.map((r, j) => (j === i ? { ...r, ...p } : r)) });

  return (
    <fieldset className="stackv sso-provider">
      <legend>
        <button type="button" className="btn ghost sm" onClick={onToggle} aria-expanded={open}>
          {open ? "▾" : "▸"} {d.label || d.id}
        </button>
        <span className="tag">{d.kind === "oidc" ? "OpenID Connect" : "SAML 2.0"}</span>
        {d.enabled ? <span className="tag ok">{t("Actif")}</span> : <span className="tag">{t("Désactivé")}</span>}
        {saved && d.out!.accounts > 0 && <span className="note small"> {t("{n} compte(s)", { n: d.out!.accounts })}</span>}
      </legend>
      {open && <>
        <div className="row">
          <label className="grow">{t("Nom affiché sur le bouton")}<input value={d.label} maxLength={60} required onChange={(e) => onChange({ label: e.target.value })} /></label>
          <label>{t("Identifiant")}<input value={d.id} pattern="[a-z0-9][a-z0-9\-]{1,39}" maxLength={40} required disabled={!!saved}
            title={t("Minuscules, chiffres et tirets : il entre dans les adresses de retour")} onChange={(e) => onChange({ id: e.target.value })} /></label>
        </div>
        <label className="chk"><input type="checkbox" checked={d.enabled} onChange={(e) => onChange({ enabled: e.target.checked })} /> {t("Proposer ce fournisseur à la connexion")}</label>

        {ep && saved && (
          <div className="stackv sso-endpoints">
            <strong className="small">{t("À déclarer chez le fournisseur")}</strong>
            {d.kind === "oidc"
              ? <Copy label={t("Adresse de redirection (redirect URI)")} value={ep.redirect_uri} />
              : <>
                <Copy label={t("Identifiant de l'application (entityID)")} value={ep.entity_id} />
                <Copy label={t("Adresse de retour (ACS, liaison HTTP-POST)")} value={ep.acs_url} />
                <a className="btn ghost sm" href={ep.metadata_url} download>{t("Télécharger les métadonnées de l'application")}</a>
              </>}
          </div>
        )}
        {!saved && <p className="note small">{t("Enregistrez une première fois pour obtenir les adresses à déclarer chez le fournisseur.")}</p>}

        {d.kind === "oidc" ? (
          <>
            <label>{t("Émetteur (issuer)")}<input value={d.issuer} onChange={(e) => onChange({ issuer: e.target.value })} placeholder="https://login.microsoftonline.com/<tenant>/v2.0" maxLength={300} /></label>
            <div className="row">
              <label className="grow">{t("Identifiant client (client_id)")}<input value={d.client_id} onChange={(e) => onChange({ client_id: e.target.value })} maxLength={200} /></label>
              <label>{t("Authentification du client")}
                <select value={d.client_auth} onChange={(e) => onChange({ client_auth: e.target.value as SsoProvider["client_auth"] })}>
                  <option value="basic">client_secret_basic</option>
                  <option value="post">client_secret_post</option>
                  <option value="none">{t("client public (PKCE seul)")}</option>
                </select>
              </label>
            </div>
            {d.client_auth !== "none" && (
              <label>{t("Secret client")}
                <input type="password" autoComplete="new-password" value={d.client_secret ?? ""} maxLength={500}
                  onChange={(e) => onChange({ client_secret: e.target.value })}
                  placeholder={d.has_secret ? t("enregistré, laissez vide pour le garder") : ""} />
              </label>
            )}
            <label>{t("Portées (scopes)")}<input value={d.scopes} onChange={(e) => onChange({ scopes: e.target.value })} maxLength={300} /></label>
            <details>
              <summary>{t("Revendications lues dans le jeton")}</summary>
              <div className="row">
                <label>{t("Identifiant stable")}<input value={d.subject_claim} onChange={(e) => onChange({ subject_claim: e.target.value })} maxLength={80} /></label>
                <label>{t("Adresse e-mail")}<input value={d.email_claim} onChange={(e) => onChange({ email_claim: e.target.value })} maxLength={80} /></label>
                <label>{t("Nom")}<input value={d.name_claim} onChange={(e) => onChange({ name_claim: e.target.value })} maxLength={80} /></label>
                <label>{t("Groupes")}<input value={d.groups_claim} onChange={(e) => onChange({ groups_claim: e.target.value })} maxLength={80} placeholder="groups, roles, realm_access.roles" /></label>
              </div>
              <label className="chk"><input type="checkbox" checked={d.require_email_verified} onChange={(e) => onChange({ require_email_verified: e.target.checked })} /> {t("N'accepter l'adresse que si le fournisseur la dit vérifiée (email_verified)")}</label>
              <label className="chk"><input type="checkbox" checked={d.use_userinfo} onChange={(e) => onChange({ use_userinfo: e.target.checked })} /> {t("Compléter avec userinfo (groupes absents du jeton)")}</label>
              <label>{t("Autorité de certification interne (PEM, facultatif)")}
                <textarea rows={3} value={d.ca_pem} onChange={(e) => onChange({ ca_pem: e.target.value })} placeholder="-----BEGIN CERTIFICATE-----" />
              </label>
            </details>
          </>
        ) : (
          <>
            <details>
              <summary>{t("Importer les métadonnées du fournisseur")}</summary>
              <textarea rows={4} value={meta} onChange={(e) => setMeta(e.target.value)} placeholder="<md:EntityDescriptor …>" />
              <button type="button" className="btn ghost sm" disabled={meta.length < 20 || readMeta.isPending} onClick={() => readMeta.mutate()}>{t("Lire les métadonnées")}</button>
            </details>
            <label>{t("Identifiant du fournisseur (entityID)")}<input value={d.idp_entity_id} onChange={(e) => onChange({ idp_entity_id: e.target.value })} maxLength={300} /></label>
            <label>{t("Adresse SSO du fournisseur (liaison HTTP-Redirect)")}<input value={d.idp_sso_url} onChange={(e) => onChange({ idp_sso_url: e.target.value })} placeholder="https://adfs.exemple.fr/adfs/ls/" maxLength={500} /></label>
            <div className="stackv">
              <span>{t("Certificats de signature du fournisseur")}</span>
              {d.idp_certs.map((pem, i) => {
                const info = d.out?.certs[i];
                return (
                  <div className="stackv" key={i}>
                    <textarea rows={3} value={pem} onChange={(e) => onChange({ idp_certs: d.idp_certs.map((x, j) => (j === i ? e.target.value : x)) })} placeholder="-----BEGIN CERTIFICATE-----" />
                    {info && pem === d.out?.idp_certs[i] && (
                      <span className={info.expired ? "err small" : "note small"}>
                        {info.subject} · {t("valable jusqu'au {date}", { date: fmtDateTime(info.not_after) })}
                      </span>
                    )}
                    <button type="button" className="btn ghost sm" onClick={() => onChange({ idp_certs: d.idp_certs.filter((_, j) => j !== i) })}>{t("Retirer")}</button>
                  </div>
                );
              })}
              {d.idp_certs.length < 4 && (
                <button type="button" className="btn ghost sm" onClick={() => onChange({ idp_certs: [...d.idp_certs, ""] })}>{t("Ajouter un certificat")}</button>
              )}
              <span className="note small">{t("Deux certificats pendant un renouvellement : l'ancien et le nouveau sont acceptés.")}</span>
            </div>
            <details>
              <summary>{t("Attributs lus dans l'assertion")}</summary>
              <p className="note small">{t("Vides : les noms habituels d'ADFS, Entra ID, Keycloak et Shibboleth sont essayés.")}</p>
              <label>{t("Adresse e-mail")}<input value={d.email_attribute} onChange={(e) => onChange({ email_attribute: e.target.value })} maxLength={200} /></label>
              <label>{t("Nom")}<input value={d.name_attribute} onChange={(e) => onChange({ name_attribute: e.target.value })} maxLength={200} /></label>
              <label>{t("Groupes")}<input value={d.groups_attribute} onChange={(e) => onChange({ groups_attribute: e.target.value })} maxLength={200} /></label>
              <label>{t("Identifiant de l'application (entityID), si différent")}<input value={d.sp_entity_id} onChange={(e) => onChange({ sp_entity_id: e.target.value })} maxLength={300} /></label>
              <label className="chk"><input type="checkbox" checked={d.allow_sha1} onChange={(e) => onChange({ allow_sha1: e.target.checked })} /> {t("Accepter les signatures SHA-1 (ancien ADFS seulement)")}</label>
            </details>
          </>
        )}

        <fieldset className="stackv">
          <legend>{t("Comptes")}</legend>
          <label className="chk"><input type="checkbox" checked={d.auto_create} onChange={(e) => onChange({ auto_create: e.target.checked })} /> {t("Créer le compte à la première connexion réussie")}</label>
          <label className="chk"><input type="checkbox" checked={d.default_admin} onChange={(e) => onChange({ default_admin: e.target.checked })} /> {t("Les comptes créés sont administrateurs")}</label>
          <label className="chk"><input type="checkbox" checked={d.require_app_totp} onChange={(e) => onChange({ require_app_totp: e.target.checked })} /> {t("Exiger aussi le TOTP de l'application après le SSO")}</label>
          <label>{t("Domaines indiqués sous le bouton (un par ligne, facultatif)")}
            <textarea rows={2} value={d.domainsText} onChange={(e) => onChange({ domainsText: e.target.value })} placeholder="corp.fr" />
          </label>
          <p className="note small">{t("Un compte local ou RADIUS n'est jamais ouvert par le SSO, même avec la même adresse : il garde son mot de passe.")}</p>
        </fieldset>

        <fieldset className="stackv">
          <legend>{t("Groupes vers rôles et équipes")}</legend>
          <p className="note small">{t("Recalculé à chaque connexion. Une règle « Administrateur » donne ou retire le rôle ; une règle d'équipe ajoute la personne à l'équipe avec le rôle choisi.")}</p>
          {d.rules.map((r, i) => (
            <div className="row" key={i}>
              <label className="grow">{t("Groupe reçu")}<input value={r.value} maxLength={200} onChange={(e) => setRule(i, { value: e.target.value })} placeholder="mm-admins" /></label>
              <label className="inline"><input type="checkbox" checked={r.admin} onChange={(e) => setRule(i, { admin: e.target.checked })} /> {t("Administrateur")}</label>
              <label>{t("Équipe")}
                <select value={r.team_id ?? ""} onChange={(e) => setRule(i, { team_id: e.target.value || null })}>
                  <option value="">{t("aucune")}</option>
                  {config.teams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name}</option>)}
                </select>
              </label>
              {r.team_id && (
                <label>{t("Rôle")}
                  <select value={r.team_role} onChange={(e) => setRule(i, { team_role: e.target.value as "membre" | "manager" })}>
                    <option value="membre">{t("Membre")}</option>
                    <option value="manager">{t("Manager")}</option>
                  </select>
                </label>
              )}
              <button type="button" className="btn ghost sm" onClick={() => onChange({ rules: d.rules.filter((_, j) => j !== i) })}>{t("Retirer")}</button>
            </div>
          ))}
          <div className="row">
            <button type="button" className="btn ghost sm" onClick={() => onChange({ rules: [...d.rules, { value: "", admin: false, team_id: null, team_role: "membre" }] })}>{t("Ajouter une règle")}</button>
          </div>
          <label className="chk"><input type="checkbox" checked={d.remove_from_teams} onChange={(e) => onChange({ remove_from_teams: e.target.checked })} /> {t("Retirer des équipes les personnes qui n'ont plus le groupe")}</label>
          <label>{t("Groupes exigés pour entrer (un par ligne, facultatif)")}
            <textarea rows={2} value={d.requiredText} onChange={(e) => onChange({ requiredText: e.target.value })} placeholder="mm-users" />
          </label>
        </fieldset>

        <div className="row">
          <button type="button" className="btn ghost sm" disabled={verify.isPending} onClick={() => verify.mutate()}>{verify.isPending ? t("Vérification…") : t("Vérifier la configuration")}</button>
          <button type="button" className="btn ghost sm" disabled={!saved || test.isPending} onClick={() => test.mutate()}
            title={saved ? t("Vous partez chez le fournisseur avec un vrai compte, puis revenez ici. Aucun compte n'est créé.") : t("Enregistrez d'abord ce fournisseur")}>
            {t("Essai complet avec un compte")}
          </button>
          <span className="grow" />
          <button type="button" className="btn danger sm" onClick={onRemove}>{t("Retirer ce fournisseur")}</button>
        </div>
        {error && <p className="err" role="alert">{error}</p>}
        {check && (
          <ul className="sso-steps">
            {check.steps.map((s, i) => (
              <li key={i} className={s.ok ? "ok" : "err"}>{s.ok ? "✔" : "✘"} <strong>{t(s.label)}</strong> {s.detail && <span className="note small">{s.detail}</span>}</li>
            ))}
          </ul>
        )}
      </>}
    </fieldset>
  );
}

const ACTION: Record<string, string> = {
  create: "Un compte serait créé.", link: "Le compte existant serait relié à ce fournisseur.", existing: "Compte déjà relié : connexion directe.",
};

/** Résultat du dernier essai complet, rapporté par le retour du fournisseur. */
function TestResult() {
  const fresh = new URLSearchParams(location.search).get("sso_test") === "1";
  const q = useQuery({ queryKey: ["sso-test"], queryFn: ssoApi.testResult, retry: false });
  useEffect(() => { if (fresh) history.replaceState(null, "", location.pathname); }, [fresh]);
  const r: SsoTestResult | undefined = q.data;
  if (!r) return null;
  const d = r.decision;
  return (
    <section className="card stackv narrow" aria-live="polite">
      <h2>{t("Dernier essai : {name}", { name: r.label })}</h2>
      <p className="note small">{fmtDateTime(r.at)}</p>
      {r.error ? <p className="err">{r.error}</p> : <>
        <dl className="sso-claims">
          <dt>{t("Identifiant stable")}</dt><dd><code>{r.subject}</code></dd>
          <dt>{t("Adresse e-mail")}</dt><dd>{r.email ?? "—"} {r.email && !r.email_verified && <span className="err small">{t("non vérifiée")}</span>}</dd>
          <dt>{t("Nom")}</dt><dd>{r.name ?? "—"}</dd>
          <dt>{t("Groupes reçus")}</dt><dd>{r.groups?.length ? r.groups.join(", ") : t("aucun")}</dd>
        </dl>
        {d && (
          <div className={d.ok ? "ok" : "err"}>
            <strong>{d.ok ? t("Une vraie connexion serait acceptée.") : t("Une vraie connexion serait refusée.")}</strong>{" "}
            {d.ok ? t(ACTION[d.action] ?? "") : t(d.message)}
            {d.ok && d.admin !== null && <> {d.admin ? t("Rôle : administrateur.") : t("Rôle : utilisateur.")}</>}
            {d.teams.length > 0 && (
              <ul>{d.teams.map((tm, i) => <li key={i}>{tm.role ? t("Équipe {team} : {role}", { team: tm.name, role: t(tm.role === "manager" ? "Manager" : "Membre") }) : t("Retiré de l'équipe {team}", { team: tm.name })}</li>)}</ul>
            )}
          </div>
        )}
        <details>
          <summary>{t("Tout ce que le fournisseur a envoyé")}</summary>
          <pre className="sso-raw">{JSON.stringify(r.claims, null, 2)}</pre>
        </details>
      </>}
    </section>
  );
}
