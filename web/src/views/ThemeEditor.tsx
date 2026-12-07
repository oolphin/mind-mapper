import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Statuses } from "../api";
import { STATUS_LABEL } from "../api";
import {
  applyTokens, contrast, DENSITY_LABEL, FONTS, type Mode, MODE_LABEL, type ModePref, type Palette, paletteOf,
  PRESETS, previewTheme, type Theme, tokens,
} from "../theme";

const ACCENTS = ["#ff2e7e", "#e8590c", "#f2b705", "#12a150", "#0d9488", "#0f6fde", "#6d4aff", "#c026d3"];
const PALETTE_FIELDS: { key: keyof Palette; label: string }[] = [
  { key: "bg", label: "Fond de page" },
  { key: "surface", label: "Cartes et panneaux" },
  { key: "ink", label: "Texte" },
  { key: "muted", label: "Texte secondaire" },
  { key: "line", label: "Bordures" },
];

function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: [T, string][]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, l]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  );
}

/** Miniature de l'application avec le thème en cours d'édition, pour un mode donné. */
function Preview({ theme, mode, statuses }: { theme: Theme; mode: Mode; statuses: Statuses }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!ref.current) return;
    applyTokens(ref.current, tokens(theme, mode, statuses));
    ref.current.style.setProperty("color-scheme", mode);
  }, [theme, mode, statuses]);
  return (
    <div ref={ref} className="preview" aria-label={`Aperçu en mode ${MODE_LABEL[mode].toLowerCase()}`}>
      <div className="pv-top"><span>Bascule du site de Lyon</span><small>{MODE_LABEL[mode]}</small></div>
      <div className="pv-body">
        <div className="node k-tache s-en_cours">
          <div className="t"><i className="dot s-en_cours" />Remplacement du switch cœur</div>
          <div className="m">3/5 · 60 % · {STATUS_LABEL.en_cours}</div>
          <div className="whos"><span className="who lead">★ Awa</span><span className="who">Karim</span></div>
          <div className="bar"><b className="pv-progress" /></div>
        </div>
        <div className="pv-card">
          <h3>Check-list</h3>
          <div className="checklist">
            <ul>
              <li className="done"><input type="checkbox" checked readOnly aria-label="Exemple coché" /><span className="grow">Configuration sauvegardée</span></li>
              <li><input type="checkbox" readOnly aria-label="Exemple" /><span className="grow">Uplinks opérationnels<em className="blocking">bloquant</em></span></li>
            </ul>
          </div>
          <input aria-label="Exemple de champ" placeholder="Nouvel élément…" readOnly />
          <div className="pv-row">
            <button type="button" className="btn sm">Enregistrer</button>
            <button type="button" className="btn ghost sm">Annuler</button>
            <a href="#apercu" onClick={(e) => e.preventDefault()}>Voir le plan</a>
          </div>
        </div>
      </div>
    </div>
  );
}

function ContrastReport({ theme }: { theme: Theme }) {
  const rows: { label: string; ratio: number; min: number; fixed: boolean }[] = [];
  for (const m of ["light", "dark"] as Mode[]) {
    const p = paletteOf(theme, m);
    const name = MODE_LABEL[m].toLowerCase();
    rows.push({ label: `Texte sur le fond (${name})`, ratio: contrast(p.ink, p.bg), min: 4.5, fixed: false });
    const muted = contrast(p.muted, p.surface);
    rows.push({ label: `Texte secondaire (${name})`, ratio: muted, min: 4.5, fixed: muted < 4.5 });
    const acc = contrast(theme.accent, p.surface);
    rows.push({ label: `Couleur principale en texte (${name})`, ratio: acc, min: 4.5, fixed: acc < 4.5 });
  }
  return (
    <ul className="checks">
      {rows.map((r) => (
        <li key={r.label}>
          <span>{r.label}</span>
          {r.ratio >= r.min ? <span className="tag good">{r.ratio.toFixed(1)}:1 · AA</span>
            : r.fixed ? <span className="tag" title="La nuance est rapprochée du texte jusqu'à atteindre 4,5:1">{r.ratio.toFixed(1)}:1 · ajusté</span>
              : <span className="tag bad">{r.ratio.toFixed(1)}:1 · insuffisant</span>}
        </li>
      ))}
    </ul>
  );
}

export function ThemeEditor({ value, statuses, save, busy }: {
  value: Theme; statuses: Statuses; save: (t: Theme) => void; busy: boolean;
}) {
  const [t, setT] = useState(value);
  const [live, setLive] = useState(true);
  const [paletteMode, setPaletteMode] = useState<Mode>("light");
  useEffect(() => setT(value), [value]);
  const dirty = JSON.stringify(t) !== JSON.stringify(value);
  // Aperçu sur toute l'application tant que les changements ne sont pas enregistrés.
  useEffect(() => { previewTheme(live && dirty ? t : null); }, [t, live, dirty]);
  useEffect(() => () => previewTheme(null), []);

  const set = (patch: Partial<Theme>) => setT((cur) => ({ ...cur, ...patch }));
  const own = paletteMode === "light" ? t.light : t.dark;
  const palette = paletteOf(t, paletteMode);
  const setColor = (k: keyof Palette, v: string) => set({ [paletteMode]: { ...palette, [k]: v } } as Partial<Theme>);

  return (
    <div className="theme-grid">
      <div className="stackv">
        <div className="field">
          <span className="lbl">Mode par défaut</span>
          <Seg label="Mode par défaut" value={t.default_mode} onChange={(v: ModePref) => set({ default_mode: v })}
            options={[["light", "Clair"], ["dark", "Sombre"], ["system", "Système"]]} />
          <label className="inline">
            <input type="checkbox" checked={t.allow_user_mode} onChange={(e) => set({ allow_user_mode: e.target.checked })} />
            Chaque utilisateur peut choisir son mode depuis le bandeau
          </label>
          <p className="note">« Système » suit le réglage clair ou sombre de l'ordinateur, et change avec lui.</p>
        </div>

        <div className="field">
          <span className="lbl">Couleur principale</span>
          <div className="accents" role="group" aria-label="Couleurs proposées">
            {ACCENTS.map((c) => (
              <button key={c} type="button" aria-label={`Couleur ${c}`} aria-pressed={t.accent.toLowerCase() === c}
                ref={(el) => { el?.style.setProperty("background", c); }} onClick={() => set({ accent: c })} />
            ))}
            <label className="inline">
              <input type="color" value={t.accent} onChange={(e) => set({ accent: e.target.value })} aria-label="Autre couleur" />
              <code>{t.accent}</code>
            </label>
          </div>
          <p className="note">Boutons, onglet actif, points clés. Le texte posé dessus passe en blanc ou en noir selon ce qui se lit le mieux.</p>
        </div>

        <div className="field">
          <span className="lbl">Palette</span>
          <div className="presets" role="group" aria-label="Palettes">
            {Object.entries(PRESETS).map(([key, p]) => (
              <button key={key} type="button" className="preset" aria-pressed={t.preset === key && !t.light && !t.dark}
                onClick={() => set({ preset: key, light: null, dark: null })}>
                <span className="sw">
                  {(["light", "dark"] as Mode[]).map((m) => (
                    <span key={m} ref={(el) => { el?.style.setProperty("background", p[m].bg); }}>
                      <i ref={(el) => { el?.style.setProperty("background", p[m].surface); }} />
                      <i ref={(el) => { el?.style.setProperty("background", p[m].ink); }} />
                    </span>
                  ))}
                </span>
                {p.label}
              </button>
            ))}
          </div>
          <details>
            <summary className="linkish">Retoucher les couleurs une à une</summary>
            <div className="stackv">
              <div className="row">
                <Seg label="Mode à retoucher" value={paletteMode} onChange={setPaletteMode}
                  options={[["light", "Mode clair"], ["dark", "Mode sombre"]]} />
                {own && (
                  <button type="button" className="linkish" onClick={() => set({ [paletteMode]: null } as Partial<Theme>)}>
                    Revenir à la palette {PRESETS[t.preset]?.label ?? ""}
                  </button>
                )}
              </div>
              <div className="swatches">
                {PALETTE_FIELDS.map((f) => (
                  <label key={f.key}>
                    <input type="color" value={palette[f.key]} onChange={(e) => setColor(f.key, e.target.value)} />
                    {f.label}
                  </label>
                ))}
              </div>
            </div>
          </details>
        </div>

        <div className="field">
          <label>Arrondis : {t.radius} px
            <input type="range" min={0} max={24} step={1} value={t.radius} onChange={(e) => set({ radius: Number(e.target.value) })} />
          </label>
        </div>

        <div className="field">
          <span className="lbl">Densité</span>
          <Seg label="Densité" value={t.density} onChange={(v: Theme["density"]) => set({ density: v })}
            options={Object.entries(DENSITY_LABEL) as [Theme["density"], string][]} />
          <p className="note">Compacte pour voir plus de tâches à l'écran, aérée pour les écrans tactiles et les salles de crise.</p>
        </div>

        <div className="field">
          <span className="lbl">Polices</span>
          <div className="addform">
            <label>Texte
              <select value={t.font} onChange={(e) => set({ font: e.target.value as Theme["font"] })}>
                {(["inter", "manrope", "atkinson", "systeme"] as const).map((k) => <option key={k} value={k}>{FONTS[k].label}</option>)}
              </select>
            </label>
            <label>Titres
              <select value={t.heading_font} onChange={(e) => set({ heading_font: e.target.value as Theme["heading_font"] })}>
                {(Object.keys(FONTS) as Theme["heading_font"][]).map((k) => <option key={k} value={k}>{FONTS[k].label}</option>)}
              </select>
            </label>
          </div>
          <p className="note">Toutes les polices sont livrées avec l'application, rien n'est chargé depuis Internet.</p>
        </div>

        <div className="field">
          <label className="inline">
            <input type="checkbox" checked={t.motion} onChange={(e) => set({ motion: e.target.checked })} />
            Animations discrètes (transitions, apparition des panneaux)
          </label>
          <p className="note">Elles sont coupées d'office pour les personnes qui ont demandé à réduire les animations dans leur système.</p>
        </div>

        <div className="field">
          <span className="lbl">Contrastes (WCAG AA)</span>
          <ContrastReport theme={t} />
        </div>

        <div className="row">
          <button className="btn" disabled={!dirty || busy} onClick={() => save(t)}>Enregistrer le thème</button>
          <button className="btn ghost" disabled={!dirty} onClick={() => setT(value)}>Annuler les modifications</button>
        </div>
      </div>

      <aside className="preview-col">
        <label className="inline">
          <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />
          Appliquer l'aperçu à toute l'application
        </label>
        <Preview theme={t} mode="light" statuses={statuses} />
        <Preview theme={t} mode="dark" statuses={statuses} />
        {dirty && <p className="note">Rien n'est encore enregistré : les autres utilisateurs voient toujours l'ancien thème.</p>}
      </aside>
    </div>
  );
}
