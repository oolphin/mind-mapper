import { api } from "../api";
import { LANGS, type Lang, setLang, t, useLang } from "../i18n";
import { MODE_LABEL, type ModePref, setModePref, useTheme } from "../theme";

const ICONS: Record<ModePref, React.ReactNode> = {
  light: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  ),
  dark: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" aria-hidden="true">
      <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />
    </svg>
  ),
  system: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8M12 16v4" />
    </svg>
  ),
};

/**
 * Bascule clair / sombre / système. Le choix s'applique tout de suite, il est gardé par le navigateur
 * et, une fois connecté, enregistré sur le compte pour suivre l'utilisateur sur ses autres postes.
 */
export function ModeSwitch({ signedIn }: { signedIn: boolean }) {
  const { pref, allowUser } = useTheme();
  if (!allowUser) return null;
  function choose(p: ModePref) {
    setModePref(p);
    if (signedIn) api.savePreferences({ theme_mode: p }).catch(() => { /* gardé localement, réessayé au prochain choix */ });
  }
  return (
    <div className="modeswitch" role="group" aria-label={t("Apparence")}>
      {(["light", "dark", "system"] as ModePref[]).map((m) => (
        <button key={m} type="button" aria-pressed={pref === m} title={t("Mode {name}", { name: t(MODE_LABEL[m]).toLowerCase() })}
          aria-label={t("Mode {name}", { name: t(MODE_LABEL[m]).toLowerCase() })} onClick={() => choose(m)}>
          {ICONS[m]}
        </button>
      ))}
    </div>
  );
}

/**
 * Choix de la langue (FR / EN). Gardé par le navigateur et, une fois connecté, sur le compte.
 * Le libellé de chaque bouton est dans sa propre langue : on retrouve la sienne même sans lire l'autre.
 */
export function LangSwitch({ signedIn }: { signedIn: boolean }) {
  const current = useLang();
  function choose(l: Lang) {
    if (l === current) return;
    if (signedIn) api.savePreferences({ lang: l }).catch(() => { /* gardé localement */ });
    setLang(l);
  }
  return (
    <div className="modeswitch langswitch" role="group" aria-label={t("Langue")}>
      {LANGS.map((l) => (
        <button key={l.code} type="button" lang={l.code} aria-pressed={current === l.code} title={l.label}
          aria-label={l.label} onClick={() => choose(l.code)}>
          {l.short}
        </button>
      ))}
    </div>
  );
}

/** Repère par défaut quand aucun logo n'est déposé : trois nœuds reliés, comme une carte. */
export function BrandMark() {
  return (
    <svg className="mark" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M7 12h4l3-5M11 12l3 5" fill="none" stroke="currentColor" strokeWidth="1.6" opacity=".7" />
      <circle className="acc" cx="5" cy="12" r="3" />
      <circle cx="17" cy="6" r="2.6" fill="currentColor" />
      <circle cx="17" cy="18" r="2.6" fill="currentColor" />
    </svg>
  );
}

export const initials = (name: string) =>
  name.split(/[\s.@_-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";
