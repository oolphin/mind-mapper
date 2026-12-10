// Ressaisie avant une modification sensible (mode administrateur renforcé).
// L'API répond 403 « reauth_required » quand la session n'a pas été authentifiée depuis plus de
// dix minutes ; api.call() ouvre alors cette fenêtre, puis rejoue la requête si tout va bien.
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, type Me, setReauthPrompt } from "../api";
import { t } from "../i18n";
import { passkeysSupported, reauthWithPasskey } from "../passkeys";

export function ReauthDialog({ me }: { me: Me }) {
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [hasKey, setHasKey] = useState(false);
  const resolver = useRef<((ok: boolean) => void) | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    setReauthPrompt(() => new Promise<boolean>((resolve) => {
      resolver.current = resolve;
      setErr("");
      setOpen(true);
      api.passkeys().then((k) => setHasKey(k.length > 0)).catch(() => setHasKey(false));
    }));
    return () => setReauthPrompt(null);
  }, []);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  function finish(ok: boolean) {
    setOpen(false);
    resolver.current?.(ok);
    resolver.current = null;
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    try {
      await api.reauth(String(f.get("password") ?? ""), me.mfa_enabled ? String(f.get("otp") ?? "") : null);
      finish(true);
    } catch (x) {
      if (x instanceof ApiError && x.detail === "sso_reauth_required") {
        setErr(t("Votre connexion unique date de plus de dix minutes : déconnectez-vous puis reconnectez-vous, et recommencez."));
      } else {
        setErr(x instanceof ApiError ? (x.problems[0] ?? x.message) : (x as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function withKey() {
    setBusy(true);
    try {
      await reauthWithPasskey();
      finish(true);
    } catch (x) {
      setErr(x instanceof ApiError ? (x.problems[0] ?? x.message) : t("Clé d'accès non utilisée."));
    } finally {
      setBusy(false);
    }
  }

  const sso = me.auth_source === "sso";
  return (
    <dialog ref={dialog} className="card reauth" aria-labelledby="reauth-title" onCancel={(e) => { e.preventDefault(); finish(false); }}>
      <form className="stackv" onSubmit={submit}>
        <h3 id="reauth-title">{t("Confirmez votre identité")}</h3>
        <p className="note">{t("Cette modification touche à la sécurité de l'installation. Votre dernière authentification date de plus de dix minutes.")}</p>
        {!sso && (
          <div className="row">
            <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required autoFocus /></label>
            {me.mfa_enabled && (
              <label>{t("Code")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
            )}
          </div>
        )}
        {sso && <p className="note">{t("Compte SSO : la confirmation passe par une connexion récente ou par une clé d'accès.")}</p>}
        {err && <p className="err small" role="alert">{err}</p>}
        <div className="row">
          {!sso && <button className="btn" disabled={busy}>{t("Confirmer")}</button>}
          {sso && <button type="submit" className="btn" disabled={busy}>{t("Réessayer")}</button>}
          {hasKey && passkeysSupported() && (
            <button type="button" className="btn ghost" onClick={withKey} disabled={busy}>{t("Utiliser une clé d'accès")}</button>
          )}
          <button type="button" className="btn ghost" onClick={() => finish(false)}>{t("Annuler")}</button>
        </div>
      </form>
    </dialog>
  );
}
