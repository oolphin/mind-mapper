import { type FormEvent, useState } from "react";
import { api, type Me } from "../api";

/** Double authentification (TOTP) du compte connecté : activation par QR code, désactivation. */
export function Mfa({ me, onChange }: { me: Me; onChange: () => void }) {
  const [setup, setSetup] = useState<{ secret: string; uri: string; qr: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Échec"); } finally { setBusy(false); }
  }

  function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("password"));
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
    run(async () => { await api.mfaDisable(String(f.get("password")), String(f.get("otp"))); onChange(); });
  }

  if (me.mfa_enabled) {
    return (
      <form className="login card" onSubmit={disable}>
        <h2>Double authentification</h2>
        <p className="ok">Active. Un code de votre application est demandé à chaque connexion.</p>
        <p className="note">Pour la retirer, confirmez avec votre mot de passe et un code.</p>
        <label>Mot de passe<input name="password" type="password" autoComplete="current-password" required /></label>
        <label>Code<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn ghost" disabled={busy}>Désactiver la double authentification</button>
      </form>
    );
  }

  if (setup) {
    return (
      <form className="login card" onSubmit={confirm}>
        <h2>Double authentification</h2>
        <p className="note">
          Scannez ce code avec votre application (FreeOTP, Aegis, Google Authenticator, KeePassXC…),
          puis saisissez le code à six chiffres qu'elle affiche.
        </p>
        <img src={setup.qr} alt="QR code à scanner avec l'application d'authentification" width={220} height={220} />
        <details>
          <summary>Saisie manuelle de la clé</summary>
          <code>{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
        </details>
        <label>Code affiché<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required autoFocus /></label>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="row">
          <button className="btn" disabled={busy}>Activer</button>
          <button type="button" className="btn ghost" onClick={() => setSetup(null)}>Annuler</button>
        </div>
      </form>
    );
  }

  return (
    <form className="login card" onSubmit={start}>
      <h2>Double authentification</h2>
      <p className={me.is_admin ? "err" : "note"}>
        {me.is_admin
          ? "Votre compte administrateur n'est protégé que par un mot de passe. Activez la double authentification."
          : "Ajoutez un code à usage unique à votre mot de passe : un mot de passe volé ne suffira plus."}
      </p>
      <label>Mot de passe actuel<input name="password" type="password" autoComplete="current-password" required /></label>
      {error && <p className="err" role="alert">{error}</p>}
      <button className="btn" disabled={busy}>Configurer</button>
    </form>
  );
}
