import { type FormEvent, useState } from "react";
import { api, ApiError, type Me } from "../api";
import { t } from "../i18n";

export function ChangePassword({ me, onDone }: { me: Me; onDone: () => void }) {
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const next = String(f.get("next"));
    if (next !== String(f.get("confirm"))) return setErrors([t("Les deux saisies du nouveau mot de passe diffèrent.")]);
    setBusy(true);
    setErrors([]);
    try {
      await api.changePassword(String(f.get("current")), next);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.problems.length) setErrors([t("Le mot de passe doit avoir : {list}.", { list: err.problems.join(", ") })]);
      else setErrors([err instanceof Error ? err.message : t("Échec du changement.")]);
    } finally {
      setBusy(false);
    }
  }

  if (me.auth_source === "sso") {
    return (
      <section className="login card">
        <h1>{t("Compte SSO")}</h1>
        <p className="note">{t("Vous vous connectez par le fournisseur d'identité de votre organisation ({email}). Il n'y a pas de mot de passe à gérer dans Mind Mapper.", { email: me.email })}</p>
      </section>
    );
  }
  if (me.auth_source === "radius") {
    return (
      <section className="login card">
        <h1>{t("Compte du domaine")}</h1>
        <p className="note">{t("Vous vous connectez avec votre compte du domaine ({email}). Le mot de passe se change dans l'annuaire de l'entreprise, pas dans Mind Mapper.", { email: me.email })}</p>
      </section>
    );
  }

  return (
    <form className="login card" onSubmit={submit}>
      <h1>{t("Nouveau mot de passe")}</h1>
      <p className="note">
        {me.must_change_password
          ? t("Bonjour {name}, votre mot de passe est provisoire. Choisissez-en un nouveau pour continuer.", { name: me.display_name })
          : t("Choisissez un nouveau mot de passe.")}
      </p>
      <label>{t("Mot de passe actuel")}<input name="current" type="password" autoComplete="current-password" required /></label>
      <label>{t("Nouveau mot de passe")}<input name="next" type="password" autoComplete="new-password" minLength={12} required /></label>
      <label>{t("Confirmation")}<input name="confirm" type="password" autoComplete="new-password" minLength={12} required /></label>
      <p className="note">{t("12 caractères minimum, avec au moins trois types parmi minuscules, majuscules, chiffres et symboles.")}</p>
      {errors.map((m) => <p key={m} className="err" role="alert">{m}</p>)}
      <button className="btn" disabled={busy}>{t("Enregistrer")}</button>
    </form>
  );
}
