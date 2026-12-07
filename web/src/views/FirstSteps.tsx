import { api, type Me } from "../api";
import { LangSwitch, ModeSwitch } from "../components/ModeSwitch";
import { t } from "../i18n";
import { ChangePassword } from "./ChangePassword";
import { Mfa } from "./Mfa";

/**
 * Première connexion : nouveau mot de passe, puis double authentification quand elle est
 * obligatoire (premier administrateur créé par l'installation). Rien d'autre n'est accessible
 * tant que ces deux étapes ne sont pas faites.
 */
export function FirstSteps({ me, onDone }: { me: Me; onDone: () => void }) {
  const total = me.mfa_required ? 2 : 1;
  const step = me.must_change_password ? 1 : 2;
  const labels = [t("Mot de passe"), t("Double authentification")].slice(0, total);

  return (
    <div className="first-steps">
      <header className="first-head">
        <div>
          <h1>{t("Bienvenue, {name}", { name: me.display_name })}</h1>
          <p className="lead">
            {total === 2
              ? t("Deux réglages rapides pour protéger votre compte, puis l'application est à vous.")
              : t("Un dernier réglage pour protéger votre compte, puis l'application est à vous.")}
          </p>
        </div>
        <span className="row">
          <LangSwitch signedIn />
          <ModeSwitch signedIn />
        </span>
      </header>
      {total === 2 && (
        <ol className="stepper" aria-label={t("Étapes de la première connexion")}>
          {labels.map((label, i) => (
            <li key={label} aria-current={i + 1 === step ? "step" : undefined} className={i + 1 < step ? "done" : ""}>
              <span className="num" aria-hidden="true">{i + 1 < step ? "✓" : i + 1}</span>
              {label}
            </li>
          ))}
        </ol>
      )}
      {step === 1 ? <ChangePassword me={me} onDone={onDone} /> : <Mfa me={me} onChange={onDone} required />}
      <p className="note center">
        <button type="button" className="linkbtn" onClick={async () => { await api.logout(); location.reload(); }}>
          {t("Me déconnecter et terminer plus tard")}
        </button>
      </p>
    </div>
  );
}
