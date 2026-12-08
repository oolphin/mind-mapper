import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Statuses } from "../api";
import { ORG_COLORS, STATUS_LABEL } from "../api";
import { ColorField, ColorFormatSelect } from "../components/ColorField";
import {
  applyTokens, contrast, type CustomPalette, DENSITY_LABEL, FONTS, type Mode, MODE_LABEL, type ModePref, type Palette,
  paletteOf, PRESETS, previewTheme, type Theme, tokens,
} from "../theme";
import { t } from "../i18n";

const ACCENTS = ["#ff2e7e", "#e8590c", "#f2b705", "#12a150", "#0d9488", "#0f6fde", "#6d4aff", "#c026d3"];
const PALETTE_FIELDS: { key: keyof Palette; label: string }[] = [
  { key: "bg", label: "Fond de page" },
  { key: "surface", label: "Cartes et panneaux" },
  { key: "ink", label: "Texte" },
  { key: "muted", label: "Texte secondaire" },
  { key: "line", label: "Bordures" },
];

/** Vignette d'une palette : moitié claire, moitié sombre. */
function PaletteTile({ p, label, pressed, onClick, mine }: {
  p: { light: Palette; dark: Palette }; label: string; pressed: boolean; onClick: () => void; mine?: boolean;
}) {
  return (
    <button type="button" className="preset" aria-pressed={pressed} onClick={onClick}>
      <span className="sw">
        {(["light", "dark"] as Mode[]).map((m) => (
          <span key={m} ref={(el) => { el?.style.setProperty("background", p[m].bg); }}>
            <i ref={(el) => { el?.style.setProperty("background", p[m].surface); }} />
            <i ref={(el) => { el?.style.setProperty("background", p[m].ink); }} />
          </span>
        ))}
      </span>
      <span className="pname">{label}{mine && <small className="tag">{t("perso")}</small>}</span>
    </button>
  );
}

const newKey = (taken: string[]) => {
  let k = "";
  do k = "perso-" + Math.random().toString(36).slice(2, 8); while (taken.includes(k));
  return k;
};

function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: [T, string][]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={t(label)}>
      {options.map(([v, l]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => onChange(v)}>{t(l)}</button>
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
    <div ref={ref} className="preview" aria-label={t("Aperçu en mode {name}", { name: t(MODE_LABEL[mode]).toLowerCase() })}>
      <div className="pv-top"><span>{t("Bascule du site de Lyon")}</span><small>{t(MODE_LABEL[mode])}</small></div>
      <div className="pv-body">
        <div className="node k-tache s-en_cours">
          <div className="t"><i className="dot s-en_cours" />{t("Remplacement du switch cœur")}</div>
          <div className="m">3/5 · {t("{pct} %", { pct: 60 })} · {STATUS_LABEL.en_cours}</div>
          <div className="whos"><span className="who lead">★ Awa</span><span className="who">Karim</span></div>
          <div className="bar"><b className="pv-progress" /></div>
        </div>
        <div className="pv-card">
          <h3>{t("Check-list")}</h3>
          <div className="checklist">
            <ul>
              <li className="done"><input type="checkbox" checked readOnly aria-label={t("Exemple coché")} /><span className="grow">{t("Configuration sauvegardée")}</span></li>
              <li><input type="checkbox" readOnly aria-label={t("Exemple")} /><span className="grow">{t("Uplinks opérationnels")}<em className="blocking">{t("bloquant")}</em></span></li>
            </ul>
          </div>
          <input aria-label={t("Exemple de champ")} placeholder={t("Nouvel élément…")} readOnly />
          <div className="pv-row">
            <button type="button" className="btn sm">{t("Enregistrer")}</button>
            <button type="button" className="btn ghost sm">{t("Annuler")}</button>
            <a href="#apercu" onClick={(e) => e.preventDefault()}>{t("Voir le plan")}</a>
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
    const name = t(MODE_LABEL[m]).toLowerCase();
    rows.push({ label: t("Texte sur le fond ({name})", { name }), ratio: contrast(p.ink, p.bg), min: 4.5, fixed: false });
    const muted = contrast(p.muted, p.surface);
    rows.push({ label: t("Texte secondaire ({name})", { name }), ratio: muted, min: 4.5, fixed: muted < 4.5 });
    const acc = contrast(theme.accent, p.surface);
    rows.push({ label: t("Couleur principale en texte ({name})", { name }), ratio: acc, min: 4.5, fixed: acc < 4.5 });
  }
  return (
    <ul className="checks">
      {rows.map((r) => (
        <li key={r.label}>
          <span>{r.label}</span>
          {r.ratio >= r.min ? <span className="tag good">{r.ratio.toFixed(1)}:1 · AA</span>
            : r.fixed ? <span className="tag" title={t("La nuance est rapprochée du texte jusqu'à atteindre 4,5:1")}>{r.ratio.toFixed(1)}:1 · {t("ajusté")}</span>
              : <span className="tag bad">{r.ratio.toFixed(1)}:1 · {t("insuffisant")}</span>}
        </li>
      ))}
    </ul>
  );
}

export function ThemeEditor({ value, statuses, save, busy }: {
  value: Theme; statuses: Statuses; save: (th: Theme) => void; busy: boolean;
}) {
  const [th, setT] = useState(value);
  const [live, setLive] = useState(true);
  const [paletteMode, setPaletteMode] = useState<Mode>("light");
  useEffect(() => setT(value), [value]);
  const dirty = JSON.stringify(th) !== JSON.stringify(value);
  // Aperçu sur toute l'application tant que les changements ne sont pas enregistrés.
  useEffect(() => { previewTheme(live && dirty ? th : null); }, [th, live, dirty]);
  useEffect(() => () => previewTheme(null), []);

  const set = (patch: Partial<Theme>) => setT((cur) => ({ ...cur, ...patch }));
  const own = paletteMode === "light" ? th.light : th.dark;
  const palette = paletteOf(th, paletteMode);
  const setColor = (k: keyof Palette, v: string) => set({ [paletteMode]: { ...palette, [k]: v } } as Partial<Theme>);
  const mine = th.palettes ?? [];
  const custom = mine.find((p) => p.key === th.preset);

  /** Nouvelle palette, copiée de celle donnée ou des couleurs affichées en ce moment (retouches comprises). */
  function createPalette(from?: CustomPalette) {
    const taken = mine.map((p) => p.key);
    let n = mine.length + 1;
    while (mine.some((p) => p.label === t("Ma palette {n}", { n }))) n++;
    const p: CustomPalette = {
      key: newKey(taken),
      label: from ? t("{name} (copie)", { name: from.label }).slice(0, 40) : t("Ma palette {n}", { n }),
      light: { ...(from?.light ?? paletteOf(th, "light")) },
      dark: { ...(from?.dark ?? paletteOf(th, "dark")) },
    };
    set({ palettes: [...mine, p], preset: p.key, light: null, dark: null });
  }
  function editCustom(patch: Partial<CustomPalette>) {
    set({ palettes: mine.map((p) => (p.key === th.preset ? { ...p, ...patch } : p)) });
  }
  function removePalette(key: string) {
    const p = mine.find((x) => x.key === key);
    if (!p || !confirm(t("Supprimer la palette « {label} » ? Le thème repassera sur Glacier.", { label: p.label }))) return;
    set({ palettes: mine.filter((x) => x.key !== key), preset: th.preset === key ? "glacier" : th.preset });
  }

  return (
    <div className="theme-grid">
      <div className="stackv">
        <div className="field">
          <span className="lbl">{t("Mode par défaut")}</span>
          <Seg label="Mode par défaut" value={th.default_mode} onChange={(v: ModePref) => set({ default_mode: v })}
            options={[["light", "Clair"], ["dark", "Sombre"], ["system", "Système"]]} />
          <label className="inline">
            <input type="checkbox" checked={th.allow_user_mode} onChange={(e) => set({ allow_user_mode: e.target.checked })} />
            {t("Chaque utilisateur peut choisir son mode depuis le bandeau")}
          </label>
          <p className="note">{t("« Système » suit le réglage clair ou sombre de l'ordinateur, et change avec lui.")}</p>
        </div>

        <div className="field">
          <span className="lbl">{t("Couleur principale")}</span>
          <div className="accents" role="group" aria-label={t("Couleurs proposées")}>
            {[...ACCENTS.map((c) => ({ hex: c, name: c })), ...ORG_COLORS.custom.filter((c) => !ACCENTS.includes(c.hex))
              .map((c) => ({ hex: c.hex, name: c.name || c.hex }))].map((c) => (
              <button key={c.hex} type="button" aria-label={t("Couleur {c}", { c: c.name })} title={c.name}
                aria-pressed={th.accent.toLowerCase() === c.hex}
                ref={(el) => { el?.style.setProperty("background", c.hex); }} onClick={() => set({ accent: c.hex })} />
            ))}
          </div>
          <ColorField label={t("Couleur principale")} value={th.accent} onChange={(accent) => set({ accent })} />
          <p className="note">{t("Boutons, onglet actif, points clés. Le texte posé dessus passe en blanc ou en noir selon ce qui se lit le mieux.")}</p>
        </div>

        <div className="field">
          <span className="lbl">{t("Palette")}</span>
          <div className="presets" role="group" aria-label={t("Palettes")}>
            {Object.entries(PRESETS).map(([key, p]) => (
              <PaletteTile key={key} p={p} label={t(p.label)} pressed={th.preset === key && !th.light && !th.dark}
                onClick={() => set({ preset: key, light: null, dark: null })} />
            ))}
            {mine.map((p) => (
              <PaletteTile key={p.key} p={p} label={p.label} mine pressed={th.preset === p.key && !th.light && !th.dark}
                onClick={() => set({ preset: p.key, light: null, dark: null })} />
            ))}
            <button type="button" className="preset addpal" onClick={() => createPalette()}
              disabled={mine.length >= 24} title={t("Part des couleurs affichées en ce moment")}>
              <span className="sw" aria-hidden="true">+</span>{t("Nouvelle palette")}
            </button>
          </div>
          {custom ? (
            <div className="paledit">
              <div className="row">
                <label>{t("Nom de la palette")}
                  <input value={custom.label} maxLength={40} onChange={(e) => editCustom({ label: e.target.value })} />
                </label>
                <Seg label="Mode à modifier" value={paletteMode} onChange={setPaletteMode}
                  options={[["light", "Mode clair"], ["dark", "Mode sombre"]]} />
                <ColorFormatSelect />
              </div>
              <div className="swatches">
                {PALETTE_FIELDS.map((f) => (
                  <div key={f.key} className="swfield">
                    <span>{t(f.label)}</span>
                    <ColorField compact label={t(f.label)} value={custom[paletteMode][f.key]}
                      onChange={(v) => editCustom({ [paletteMode]: { ...custom[paletteMode], [f.key]: v } })} />
                  </div>
                ))}
              </div>
              <div className="row">
                <button type="button" className="btn ghost sm" onClick={() => createPalette(custom)}>{t("Dupliquer")}</button>
                <button type="button" className="btn danger sm" onClick={() => removePalette(custom.key)}>
                  {t("Supprimer la palette")}
                </button>
              </div>
              {!custom.label.trim() && <p className="note err">{t("Donnez un nom à la palette avant d'enregistrer.")}</p>}
            </div>
          ) : (
            <details>
              <summary className="linkish">{t("Retoucher les couleurs une à une")}</summary>
              <div className="stackv">
                <div className="row">
                  <Seg label="Mode à retoucher" value={paletteMode} onChange={setPaletteMode}
                    options={[["light", "Mode clair"], ["dark", "Mode sombre"]]} />
                  <ColorFormatSelect />
                  {own && (
                    <button type="button" className="linkish" onClick={() => set({ [paletteMode]: null } as Partial<Theme>)}>
                      {t("Revenir à la palette {name}", { name: t(PRESETS[th.preset]?.label ?? "") })}
                    </button>
                  )}
                </div>
                <div className="swatches">
                  {PALETTE_FIELDS.map((f) => (
                    <div key={f.key} className="swfield">
                      <span>{t(f.label)}</span>
                      <ColorField compact label={t(f.label)} value={palette[f.key]} onChange={(v) => setColor(f.key, v)} />
                    </div>
                  ))}
                </div>
                {(th.light || th.dark) && (
                  <button type="button" className="btn ghost sm" onClick={() => createPalette()}>
                    {t("Garder ces retouches comme nouvelle palette")}
                  </button>
                )}
              </div>
            </details>
          )}
          <p className="note">{t("Une palette créée ici se choisit comme les autres. Rien n'est enregistré avant « Enregistrer le thème ».")}</p>
        </div>

        <div className="field">
          <label>{t("Arrondis : {n} px", { n: th.radius })}
            <input type="range" min={0} max={24} step={1} value={th.radius} onChange={(e) => set({ radius: Number(e.target.value) })} />
          </label>
        </div>

        <div className="field">
          <span className="lbl">{t("Densité")}</span>
          <Seg label="Densité" value={th.density} onChange={(v: Theme["density"]) => set({ density: v })}
            options={Object.entries(DENSITY_LABEL) as [Theme["density"], string][]} />
          <p className="note">{t("Compacte pour voir plus de tâches à l'écran, aérée pour les écrans tactiles et les salles de crise.")}</p>
        </div>

        <div className="field">
          <span className="lbl">{t("Polices")}</span>
          <div className="addform">
            <label>{t("Texte")}
              <select value={th.font} onChange={(e) => set({ font: e.target.value as Theme["font"] })}>
                {(["inter", "manrope", "atkinson", "systeme"] as const).map((k) => <option key={k} value={k}>{t(FONTS[k].label)}</option>)}
              </select>
            </label>
            <label>{t("Titres")}
              <select value={th.heading_font} onChange={(e) => set({ heading_font: e.target.value as Theme["heading_font"] })}>
                {(Object.keys(FONTS) as Theme["heading_font"][]).map((k) => <option key={k} value={k}>{t(FONTS[k].label)}</option>)}
              </select>
            </label>
          </div>
          <p className="note">{t("Toutes les polices sont livrées avec l'application, rien n'est chargé depuis Internet.")}</p>
        </div>

        <div className="field">
          <label className="inline">
            <input type="checkbox" checked={th.motion} onChange={(e) => set({ motion: e.target.checked })} />
            {t("Animations discrètes (transitions, apparition des panneaux)")}
          </label>
          <p className="note">{t("Elles sont coupées d'office pour les personnes qui ont demandé à réduire les animations dans leur système.")}</p>
        </div>

        <div className="field">
          <span className="lbl">{t("Contrastes (WCAG AA)")}</span>
          <ContrastReport theme={th} />
        </div>

        <div className="row">
          <button className="btn" disabled={!dirty || busy || mine.some((p) => !p.label.trim())} onClick={() => save(th)}>{t("Enregistrer le thème")}</button>
          <button className="btn ghost" disabled={!dirty} onClick={() => setT(value)}>{t("Annuler les modifications")}</button>
        </div>
      </div>

      <aside className="preview-col">
        <label className="inline">
          <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />
          {t("Appliquer l'aperçu à toute l'application")}
        </label>
        <Preview theme={th} mode="light" statuses={statuses} />
        <Preview theme={th} mode="dark" statuses={statuses} />
        {dirty && <p className="note">{t("Rien n'est encore enregistré : les autres utilisateurs voient toujours l'ancien thème.")}</p>}
      </aside>
    </div>
  );
}
