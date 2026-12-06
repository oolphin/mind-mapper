import { type FormEvent, useState } from "react";
import { api, ApiError, BRAND } from "../api";

export function Login({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api.login(String(f.get("email")), String(f.get("password")), String(f.get("otp") || ""));
      onDone();
    } catch (err) {
      setError(err instanceof ApiError && err.status === 429
        ? "Trop de tentatives. Réessayez dans quelques minutes."
        : "Identifiants invalides.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="login card" onSubmit={submit}>
      {BRAND.logo && <img className="logo big" src={BRAND.logo} alt="" />}
      <h1>{BRAND.name}</h1>
      <label>Adresse e-mail<input name="email" type="email" autoComplete="username" required /></label>
      <label>Mot de passe<input name="password" type="password" autoComplete="current-password" required /></label>
      <label>Code TOTP (si activé)<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" /></label>
      {error && <p className="err" role="alert">{error}</p>}
      <button className="btn" disabled={busy}>Se connecter</button>
    </form>
  );
}
