import { type FormEvent, useState } from "react";
import { api, ApiError, type Me } from "../api";

export function ChangePassword({ me, onDone }: { me: Me; onDone: () => void }) {
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const next = String(f.get("next"));
    if (next !== String(f.get("confirm"))) return setErrors(["Les deux saisies du nouveau mot de passe diffèrent."]);
    setBusy(true);
    setErrors([]);
    try {
      await api.changePassword(String(f.get("current")), next);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.problems.length) setErrors(["Le mot de passe doit avoir : " + err.problems.join(", ") + "."]);
      else setErrors([err instanceof Error ? err.message : "Échec du changement."]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="login card" onSubmit={submit}>
      <h1>Nouveau mot de passe</h1>
      <p className="note">
        {me.must_change_password
          ? `Bonjour ${me.display_name}, votre mot de passe est provisoire. Choisissez-en un nouveau pour continuer.`
          : "Choisissez un nouveau mot de passe."}
      </p>
      <label>Mot de passe actuel<input name="current" type="password" autoComplete="current-password" required /></label>
      <label>Nouveau mot de passe<input name="next" type="password" autoComplete="new-password" minLength={12} required /></label>
      <label>Confirmation<input name="confirm" type="password" autoComplete="new-password" minLength={12} required /></label>
      <p className="note">12 caractères minimum, avec au moins trois types parmi minuscules, majuscules, chiffres et symboles.</p>
      {errors.map((m) => <p key={m} className="err" role="alert">{m}</p>)}
      <button className="btn" disabled={busy}>Enregistrer</button>
    </form>
  );
}
