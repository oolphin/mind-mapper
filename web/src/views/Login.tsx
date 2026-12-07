import { type FormEvent, useState } from "react";
import { api, ApiError, BRAND, RADIUS } from "../api";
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
  if (err instanceof ApiError && err.status === 429) return t("Trop de tentatives. Réessayez dans quelques minutes.");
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

export function Login({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState<Challenge | null>(null);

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
        {challenge ? (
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
          <label>{t("Adresse e-mail")}<input name="email" type="email" autoComplete="username" required autoFocus /></label>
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
