import { type FormEvent, useState } from "react";
import { api, ApiError, BRAND, RADIUS, SSO } from "../api";
import { ssoApi, startSso } from "../sso";
import { passkeysSupported, signInWithPasskey } from "../passkeys";
import { BrandMark, LangSwitch, ModeSwitch } from "../components/ModeSwitch";
import { t } from "../i18n";

/** Petite carte d'intervention dessinée à l'ouverture : ce que l'outil fait, montré plutôt que dit. */
function PlanSketch() {
  return (
    <svg className="plan" viewBox="0 0 560 300" role="img" aria-label={t("Exemple de carte d'intervention")}>
      <path className="ln" d="M150 150 C 190 150, 190 70, 230 70" />
      <path className="ln" d="M150 150 C 190 150, 190 230, 230 230" />
      <path className="ln" d="M370 70 C 400 70, 400 110, 420 110" />
      <path className="ln" d="M370 230 C 400 230, 400 206, 420 206" />
      <path className="ln dep" d="M300 92 L 300 208" />
      <g><rect x="20" y="126" width="130" height="48" rx="10" className="key" /><circle cx="38" cy="150" r="5" className="s-en_cours" /><text x="50" y="155">{t("Bascule site")}</text></g>
      <g><rect x="230" y="46" width="140" height="48" rx="10" /><circle cx="248" cy="70" r="5" className="s-termine" /><text x="260" y="75">{t("Sauvegardes")}</text></g>
      <g><rect x="230" y="206" width="140" height="48" rx="10" /><circle cx="248" cy="230" r="5" className="s-a_faire" /><text x="260" y="235">{t("Re-IP serveurs")}</text></g>
      <g><rect x="420" y="86" width="120" height="48" rx="10" /><circle cx="438" cy="110" r="5" className="s-en_cours" /><text x="450" y="115">{t("Switch cœur")}</text></g>
      <g><rect x="420" y="182" width="120" height="48" rx="10" /><circle cx="438" cy="206" r="5" className="s-a_faire" /><text x="450" y="211">{t("Recette")}</text></g>
    </svg>
  );
}

/** Second facteur demandé par le serveur RADIUS (Access-Challenge) : code SMS, jeton OTP… */
interface Challenge { token: string; prompt: string; email: string; otp: string }

function loginError(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) {
    // Le serveur précise l'attente, ou dit qu'un administrateur doit rouvrir le compte.
    return typeof err.detail === "string" ? err.detail : t("Trop de tentatives. Réessayez dans quelques minutes.");
  }
  if (err instanceof ApiError && err.status === 401 && (err.detail as { code?: string } | null)?.code === "passkey_required") {
    return t("Les administrateurs se connectent avec leur clé d'accès : utilisez le bouton « Se connecter avec une clé d'accès ».");
  }
  if (err instanceof ApiError && err.status === 503) {
    return t("Le serveur d'authentification du domaine ne répond pas. Les comptes locaux restent utilisables.");
  }
  return t("Identifiants invalides.");
}

function challengeOf(err: unknown): { token: string; prompt: string } | null {
  if (!(err instanceof ApiError) || err.status !== 401) return null;
  const d = err.detail as { radius_challenge?: string; prompt?: string } | null;
  return d && typeof d.radius_challenge === "string" ? { token: d.radius_challenge, prompt: d.prompt ?? "" } : null;
}

/** Retour du fournisseur SSO : ?sso_error=<raison> ou ?sso=mfa, lus une fois puis retirés de l'adresse. */
const SSO_ERRORS: Record<string, string> = {
  group: "Votre compte n'appartient à aucun groupe autorisé à utiliser l'application.",
  local_conflict: "Un compte local existe déjà avec cette adresse : connectez-vous avec son mot de passe.",
  unknown: "Aucun compte ne correspond et la création automatique est désactivée. Demandez un accès à l'administrateur.",
  inactive: "Ce compte est désactivé.",
  no_email: "Le fournisseur d'identité ne transmet pas d'adresse e-mail vérifiée.",
  linked_elsewhere: "Cette adresse est déjà reliée à un autre fournisseur d'identité : connectez-vous avec celui-là.",
  denied: "Connexion annulée ou refusée par le fournisseur d'identité.",
  expired: "La connexion SSO a expiré ou a déjà servi. Recommencez.",
  invalid: "La réponse du fournisseur d'identité a été refusée. L'administrateur trouvera le détail dans le journal de sécurité.",
  unavailable: "Le fournisseur d'identité ne répond pas. Les comptes locaux restent utilisables.",
  locked: "Ce compte est verrouillé après trop d'échecs de connexion. Un administrateur doit le déverrouiller.",
};

function ssoReturn(): { error: string; mfa: boolean } {
  const q = new URLSearchParams(location.search);
  const code = q.get("sso_error");
  const mfa = q.get("sso") === "mfa";
  if (code || mfa) history.replaceState(null, "", location.pathname);
  return { error: code ? t(SSO_ERRORS[code] ?? SSO_ERRORS.invalid) : "", mfa };
}

export function Login({ onDone }: { onDone: () => void }) {
  const [back] = useState(ssoReturn);
  const [error, setError] = useState(back.error);
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [ssoMfa, setSsoMfa] = useState(back.mfa);
  // Boutons SSO en premier : le formulaire mot de passe reste à un clic (comptes locaux, secours)
  const [showLocal, setShowLocal] = useState(!SSO.first || !SSO.providers.length);

  async function answerSsoMfa(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const otp = String(new FormData(e.currentTarget).get("otp") ?? "");
    setBusy(true);
    setError("");
    try {
      await ssoApi.mfa(otp);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(t("Trop de tentatives. Réessayez dans quelques minutes."));
      else if (err instanceof ApiError && err.status === 400) setError(t("Code incorrect"));
      else { setSsoMfa(false); setError(t(SSO_ERRORS.expired)); }
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email"));
    const otp = String(f.get("otp") || "");
    setBusy(true);
    setError("");
    try {
      await api.login(email, String(f.get("password")), otp);
      onDone();
    } catch (err) {
      const c = challengeOf(err);
      if (c) setChallenge({ ...c, email, otp });
      else setError(loginError(err));
    } finally {
      setBusy(false);
    }
  }

  async function passkey() {
    setBusy(true);
    setError("");
    try {
      await signInWithPasskey();
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? loginError(err) : t("Clé d'accès non utilisée ou refusée."));
    } finally {
      setBusy(false);
    }
  }

  async function answer(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!challenge) return;
    const code = String(new FormData(e.currentTarget).get("code") ?? "");
    setBusy(true);
    setError("");
    try {
      await api.login(challenge.email, code, challenge.otp, challenge.token);
      onDone();
    } catch (err) {
      // Le serveur peut enchaîner un nouveau défi (deux facteurs successifs)
      const c = challengeOf(err);
      if (c) setChallenge({ ...challenge, ...c });
      else { setChallenge(null); setError(loginError(err)); }
    } finally {
      setBusy(false);
    }
  }

  const domains = RADIUS.domains;

  return (
    <div className="login-page">
      <section className="login-art">
        <div className="brand">{BRAND.logo ? <img className="logo" src={BRAND.logo} alt="" /> : <BrandMark />}{BRAND.name}</div>
        <div>
          <h1>{t("Chaque intervention, du plan à la recette.")}</h1>
          <p>{t("La carte de l'opération, les check-lists de chaque geste, qui fait quoi et ce qui bloque : toute l'équipe voit la même chose, en direct.")}</p>
        </div>
        <PlanSketch />
      </section>
      <section className="login-side">
        {ssoMfa ? (
          <form className="login" onSubmit={answerSsoMfa}>
            <h2>{t("Double authentification")}</h2>
            <p className="lead">{t("Connexion SSO réussie. Saisissez le code à six chiffres de votre application d'authentification.")}</p>
            <label>{t("Code")}
              <input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required autoFocus />
            </label>
            {error && <p className="err" role="alert">{error}</p>}
            <button className="btn" disabled={busy}>{busy ? t("Vérification…") : t("Valider")}</button>
            <button type="button" className="btn ghost" onClick={() => { setSsoMfa(false); setError(""); }}>{t("Recommencer")}</button>
          </form>
        ) : challenge ? (
          <form className="login" onSubmit={answer}>
            <h2>{t("Vérification demandée par votre domaine")}</h2>
            <p className="lead">{challenge.prompt || t("Saisissez le code que le serveur d'authentification vous demande.")}</p>
            <label>{t("Code")}
              <input name="code" type="password" autoComplete="one-time-code" inputMode="numeric" required autoFocus maxLength={128} />
            </label>
            {error && <p className="err" role="alert">{error}</p>}
            <button className="btn" disabled={busy}>{busy ? t("Vérification…") : t("Valider")}</button>
            <button type="button" className="btn ghost" onClick={() => { setChallenge(null); setError(""); }}>{t("Recommencer")}</button>
          </form>
        ) : (
        <form className="login" onSubmit={submit}>
          {BRAND.logo && <img className="logo big" src={BRAND.logo} alt="" />}
          <h2>{t("Connexion")}</h2>
          <p className="lead">{t("Accédez aux interventions dont vous êtes membre.")}</p>
          {SSO.providers.length > 0 && (
            <div className="sso-buttons stackv">
              {SSO.providers.map((p) => (
                <button key={p.id} type="button" className={SSO.first ? "btn" : "btn ghost"} onClick={() => startSso(p.id)}>
                  {t("Se connecter avec {name}", { name: p.label })}
                  {p.domains.length > 0 && <small className="sso-domains">{p.domains.map((d) => `@${d}`).join(", ")}</small>}
                </button>
              ))}
              {showLocal
                ? <p className="sso-or"><span>{t("ou avec un mot de passe")}</span></p>
                : <button type="button" className="btn ghost sm" onClick={() => setShowLocal(true)}>{t("Utiliser un compte local")}</button>}
            </div>
          )}
          {!showLocal && error && <p className="err" role="alert">{error}</p>}
          {showLocal && <>
          <label>{t("Adresse e-mail")}<input name="email" type="email" autoComplete="username" required autoFocus={!SSO.providers.length} /></label>
          {domains && (
            <p className="note small">
              {domains.length
                ? t("Compte du domaine ({domains}) : utilisez votre identifiant et votre mot de passe habituels.", { domains: domains.map((d) => `@${d}`).join(", ") })
                : t("Les comptes du domaine se connectent avec leur identifiant et leur mot de passe habituels.")}
            </p>
          )}
          <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>
          <label>{t("Code de vérification (si la double authentification est activée)")}
            <input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" placeholder={t("6 chiffres")} />
          </label>
          {error && <p className="err" role="alert">{error}</p>}
          <button className="btn" disabled={busy}>{busy ? t("Connexion…") : t("Se connecter")}</button>
          </>}
          {SSO.passkeys && passkeysSupported() && (
            <button type="button" className="btn ghost" onClick={passkey} disabled={busy}>{t("Se connecter avec une clé d'accès")}</button>
          )}
          <div className="login-foot">
            <span>© 2026 Guy SOW / LAB-INF0</span>
            <span className="row">
              <LangSwitch signedIn={false} />
              <ModeSwitch signedIn={false} />
            </span>
          </div>
        </form>
        )}
      </section>
    </div>
  );
}
