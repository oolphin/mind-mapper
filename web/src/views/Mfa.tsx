import { type FormEvent, useState } from "react";
import { api, ApiError, type Me } from "../api";
import { t } from "../i18n";

/** Double authentification (TOTP) du compte connecté : activation par QR code, désactivation. */
export function Mfa({ me, onChange, required = false }: { me: Me; onChange: () => void; required?: boolean }) {
  const [setup, setSetup] = useState<{ secret: string; uri: string; qr: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Compte SSO : pas de mot de passe ici, une connexion par le fournisseur de moins de dix minutes suffit.
  const sso = me.auth_source === "sso";
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (e) {
      if (e instanceof ApiError && e.detail === "sso_reauth_required") {
        setError(t("Pour confirmer, déconnectez-vous puis reconnectez-vous par votre fournisseur d'identité, et recommencez dans les dix minutes."));
      } else setError(e instanceof Error ? e.message : t("Échec"));
    } finally { setBusy(false); }
  }
  const ssoNote = <p className="note small">{t("Compte SSO : votre connexion récente par le fournisseur d'identité tient lieu de mot de passe.")}</p>;

  function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("password") ?? "");
    run(async () => {
      const r = await api.mfaSetup(password);
      // Le QR code arrive en SVG : affiché comme image, jamais injecté dans la page.
      const qr = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(r.qr_svg);
      setSetup({ secret: r.secret, uri: r.uri, qr });
    });
  }

  function confirm(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const otp = String(new FormData(e.currentTarget).get("otp"));
    run(async () => { await api.mfaEnable(otp); setSetup(null); onChange(); });
  }

  function disable(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    run(async () => { await api.mfaDisable(String(f.get("password") ?? ""), String(f.get("otp"))); onChange(); });
  }

  if (me.mfa_enabled) {
    return (
      <form className="login card" onSubmit={disable}>
        <h2>{t("Double authentification")}</h2>
        <p className="ok">{t("Active. Un code de votre application est demandé à chaque connexion.")}</p>
        <p className="note">{t("Pour la retirer, confirmez avec votre mot de passe et un code.")}</p>
        {sso ? ssoNote : <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>}
        <label>{t("Code")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn ghost" disabled={busy}>{t("Désactiver la double authentification")}</button>
      </form>
    );
  }

  if (setup) {
    return (
      <form className="login card" onSubmit={confirm}>
        <h2>{t("Double authentification")}</h2>
        <p className="note">
          {t("Scannez ce code avec votre application (FreeOTP, Aegis, Google Authenticator, KeePassXC…), puis saisissez le code à six chiffres qu'elle affiche.")}
        </p>
        <img src={setup.qr} alt={t("QR code à scanner avec l'application d'authentification")} width={220} height={220} />
        <details>
          <summary>{t("Saisie manuelle de la clé")}</summary>
          <code>{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
        </details>
        <label>{t("Code affiché")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required autoFocus /></label>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="row">
          <button className="btn" disabled={busy}>{t("Activer")}</button>
          <button type="button" className="btn ghost" onClick={() => setSetup(null)}>{t("Annuler")}</button>
        </div>
      </form>
    );
  }

  if (required) {
    return (
      <form className="login card" onSubmit={start}>
        <h2>{t("Double authentification")}</h2>
        <p className="note">
          {t("Votre compte administrateur gère tout le serveur : en plus du mot de passe, un code à six chiffres affiché par une application de votre téléphone sera demandé à chaque connexion.")}
        </p>
        <p className="note">
          {t("Installez si besoin FreeOTP, Aegis, Google Authenticator ou KeePassXC, puis confirmez votre nouveau mot de passe pour afficher le QR code.")}
        </p>
        {sso ? ssoNote : <label>{t("Nouveau mot de passe")}<input name="password" type="password" autoComplete="current-password" required autoFocus /></label>}
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn" disabled={busy}>{t("Afficher le QR code")}</button>
      </form>
    );
  }

  return (
    <form className="login card" onSubmit={start}>
      <h2>{t("Double authentification")}</h2>
      <p className={me.is_admin ? "err" : "note"}>
        {me.is_admin
          ? t("Votre compte administrateur n'est protégé que par un mot de passe. Activez la double authentification.")
          : t("Ajoutez un code à usage unique à votre mot de passe : un mot de passe volé ne suffira plus.")}
      </p>
      {sso ? ssoNote : <label>{t("Mot de passe actuel")}<input name="password" type="password" autoComplete="current-password" required /></label>}
      {error && <p className="err" role="alert">{error}</p>}
      <button className="btn" disabled={busy}>{t("Configurer")}</button>
    </form>
  );
}
