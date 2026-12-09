import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useEffect, useState } from "react";
import { api, ApiError, type CertPart, type TlsStatus } from "../api";
import { Security } from "./Security";
import { fmtDate, fmtDateTime, t } from "../i18n";

const day = (d: string) => fmtDate(d, { dateStyle: "long" });
const daysLeft = (d: string) => Math.floor((new Date(d).getTime() - Date.now()) / 86_400_000);

type Field = "certificate" | "private_key" | "chain";
const FIELDS: { name: Field; label: string; hint: string; required: boolean }[] = [
  { name: "certificate", label: "Certificat du serveur", hint: "BEGIN CERTIFICATE, .crt ou .pem", required: true },
  { name: "private_key", label: "Clé privée", hint: "BEGIN PRIVATE KEY ou ENCRYPTED PRIVATE KEY", required: true },
  { name: "chain", label: "Chaîne de certification (facultatif)", hint: "certificats intermédiaires de votre autorité", required: false },
];

function Current({ st }: { st: TlsStatus }) {
  const c = st.certificate;
  if (!c) {
    return (
      <p>
        {t("Certificat")} <strong>{t("interne")}</strong> {t("généré par le serveur pour")} <code>{st.domain || t("ce serveur")}</code>.
        {" "}{t("Les navigateurs afficheront un avertissement tant que vous n'aurez pas déposé un certificat de votre autorité.")}
      </p>
    );
  }
  const left = daysLeft(c.not_after);
  return (
    <dl className="facts">
      <dt>{t("Certificat")}</dt><dd>{c.subject}</dd>
      <dt>{t("Émis par")}</dt><dd>{c.issuer}{c.self_signed && t(" (autosigné)")}</dd>
      <dt>{t("Noms couverts")}</dt><dd>{c.names.join(", ") || t("aucun")}</dd>
      <dt>{t("Valable jusqu'au")}</dt>
      <dd className={left < 30 ? "err" : undefined}>{day(c.not_after)} {t("({n} jours restants)", { n: left })}</dd>
      <dt>{t("Chaîne")}</dt>
      <dd>{st.chain.length ? st.chain.map((x) => x.subject).join(" → ") : t("aucun certificat intermédiaire déposé")}</dd>
    </dl>
  );
}

const urlFor = (domain: string, port: number) =>
  `https://${domain || location.hostname}${port === 443 ? "" : `:${port}`}`;

function PortCard({ st }: { st: TlsStatus }) {
  const qc = useQueryClient();
  const [value, setValue] = useState(String(st.port));
  const [target, setTarget] = useState<number | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const change = useMutation({
    mutationFn: api.changePort,
    onSuccess: (res, port) => { qc.setQueryData(["tls"], res); setTarget(port); setProblems([]); },
    onError: (e: Error) => setProblems(e instanceof ApiError && e.problems.length ? e.problems : [e.message]),
  });

  // Une fois la demande partie, l'ancien port finit par se fermer : on suit l'état tant qu'il répond,
  // puis on emmène l'utilisateur à la nouvelle adresse. Si le serveur revient en arrière, on le dit.
  const watch = useQuery({
    queryKey: ["tls", "port", target],
    queryFn: api.tls,
    enabled: target !== null,
    refetchInterval: 1500,
    retry: false,
  });
  useEffect(() => {
    if (target === null) return;
    const goto = () => { location.href = urlFor(st.domain, target) + location.pathname; };
    if (watch.error) { const timer = setTimeout(goto, 2000); return () => clearTimeout(timer); }
    const now = watch.data;
    if (!now || now.pending) return;
    if (now.port === target) goto();
    else if (now.last_result && !now.last_result.ok) {
      setTarget(null);
      setProblems([now.last_result.message]);
      qc.setQueryData(["tls"], now);
    }
  }, [watch.data, watch.error, target, st.domain, qc]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const port = Number(value);
    if (!confirm(t("Mind Mapper sera servi sur {url}. L'adresse actuelle cessera de répondre. Continuer ?", { url: urlFor(st.domain, port) }))) return;
    change.mutate(port);
  }

  return (
    <form className="card stackv" onSubmit={submit}>
      <h2>{t("Port HTTPS")}</h2>
      <p>{t("Adresse actuelle :")} <code>{st.url}</code></p>
      <p className="note">
        {t("443 ou un port entre 1024 et 65535. Le serveur vérifie que le port est libre, adapte le proxy, SELinux et le pare-feu, contrôle que la nouvelle adresse répond, puis ferme l'ancienne. Si quelque chose ne va pas, il garde le port actuel.")}
      </p>
      <label>
        {t("Nouveau port")}
        <input
          type="number" min={1} max={65535} required value={value}
          disabled={target !== null} onChange={(e) => setValue(e.target.value)}
        />
      </label>
      {target !== null && (
        <p role="status">
          {t("Passage au port {port} en cours… Vous serez redirigé vers", { port: target })} <code>{urlFor(st.domain, target)}</code>.
        </p>
      )}
      {problems.length > 0 && (
        <div className="err" role="alert">
          <strong>{t("Port refusé :")}</strong>
          <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={st.pending || target !== null || change.isPending || Number(value) === st.port}>
          {t("Changer le port")}
        </button>
      </div>
    </form>
  );
}

/** Lit un fichier de certificat : PEM tel quel, DER (binaire) converti en PEM. */
async function readCertFile(file: File, label: "CERTIFICATE" | "PRIVATE KEY"): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const text = new TextDecoder().decode(bytes);
  if (text.includes("-----BEGIN")) return text;
  const b64 = toBase64(bytes).match(/.{1,64}/g)?.join("\n") ?? "";
  return `-----BEGIN ${label}-----\n${b64}\n-----END ${label}-----\n`;
}

function toBase64(bytes: Uint8Array): string {
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

function ImportCard({ st, busy, onDone }: { st: TlsStatus; busy: boolean; onDone: (st: TlsStatus) => void }) {
  const [format, setFormat] = useState<"pem" | "pfx">("pem");
  const [form, setForm] = useState<Record<Field, string>>({ certificate: "", private_key: "", chain: "" });
  const [keyPassword, setKeyPassword] = useState("");
  const [pfx, setPfx] = useState<{ name: string; data: string } | null>(null);
  const [pfxPassword, setPfxPassword] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  const upload = useMutation({
    mutationFn: api.uploadTls,
    onSuccess: (res) => {
      onDone(res);
      setProblems([]);
      setForm({ certificate: "", private_key: "", chain: "" });
      setKeyPassword(""); setPfx(null); setPfxPassword("");
    },
    onError: (e: Error) => setProblems(e instanceof ApiError && e.problems.length ? e.problems : [e.message]),
  });

  async function readFile(name: Field, e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await readCertFile(file, name === "private_key" ? "PRIVATE KEY" : "CERTIFICATE");
    setForm((f) => ({ ...f, [name]: text }));
  }

  async function readPfx(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 64 * 1024) { setProblems([t("fichier trop volumineux pour un certificat (64 Ko au plus)")]); return; }
    setPfx({ name: file.name, data: toBase64(new Uint8Array(await file.arrayBuffer())) });
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (format === "pfx" && pfx) upload.mutate({ pfx: pfx.data, pfx_password: pfxPassword });
    else upload.mutate({ ...form, key_password: keyPassword });
  }

  const ready = format === "pfx" ? !!pfx : !!form.certificate && !!form.private_key;
  return (
    <form className="card stackv" onSubmit={submit}>
      <h2>{t("Importer un certificat")}</h2>
      <p className="note">
        {t("Le certificat doit couvrir")} <code>{st.domain || t("le nom du serveur")}</code>.
        {" "}{t("Le serveur vérifie que la clé correspond, les dates, la chaîne et ses signatures avant de l'installer, puis recharge le proxy sans coupure. En cas de problème, l'ancien certificat reste en place.")}
      </p>
      <div className="row" role="radiogroup" aria-label={t("Format")}>
        <label className="inline"><input type="radio" checked={format === "pem"} onChange={() => setFormat("pem")} /> {t("PEM ou DER (.pem, .crt, .cer, .key)")}</label>
        <label className="inline"><input type="radio" checked={format === "pfx"} onChange={() => setFormat("pfx")} /> {t("PKCS#12 (.pfx, .p12)")}</label>
      </div>
      {format === "pem" ? (
        <>
          {FIELDS.map((f) => (
            <label key={f.name}>
              {t(f.label)}
              <input type="file" accept=".pem,.crt,.cer,.der,.key,.txt" onChange={(e) => readFile(f.name, e)} />
              <textarea
                rows={4} spellCheck={false} placeholder={t("ou collez le contenu ici ({hint})", { hint: t(f.hint) })}
                required={f.required} value={form[f.name]}
                onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
              />
            </label>
          ))}
          <label>
            {t("Mot de passe de la clé (seulement si elle est chiffrée)")}
            <input type="password" autoComplete="off" value={keyPassword} onChange={(e) => setKeyPassword(e.target.value)} />
          </label>
        </>
      ) : (
        <>
          <label>
            {t("Fichier PFX ou P12 (certificat, clé et chaîne)")}
            <input type="file" accept=".pfx,.p12" onChange={readPfx} />
          </label>
          {pfx && <p className="note">{t("Fichier choisi : {name}", { name: pfx.name })}</p>}
          <label>
            {t("Mot de passe du fichier")}
            <input type="password" autoComplete="off" value={pfxPassword} onChange={(e) => setPfxPassword(e.target.value)} />
          </label>
        </>
      )}
      {problems.length > 0 && (
        <div className="err" role="alert">
          <strong>{t("Certificat refusé :")}</strong>
          <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={busy || upload.isPending || !ready}>{t("Vérifier et installer")}</button>
      </div>
    </form>
  );
}

const PARTS: { part: CertPart; label: string }[] = [
  { part: "cert", label: "Certificat seul" },
  { part: "chain", label: "Chaîne" },
  { part: "fullchain", label: "Certificat et chaîne" },
];

function ExportCard({ st, busy }: { st: TlsStatus; busy: boolean }) {
  const [error, setError] = useState("");
  const [askKey, setAskKey] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [info, setInfo] = useState("");

  async function exportPart(part: CertPart) {
    setError("");
    try { await api.exportCert(part); } catch (e) { setError(e instanceof Error ? e.message : t("Échec")); }
  }

  async function exportKey(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const passphrase = String(f.get("passphrase"));
    if (passphrase !== String(f.get("passphrase2"))) { setError(t("Les deux saisies du mot de passe du fichier diffèrent.")); return; }
    setError(""); setInfo("");
    try {
      await api.requestKeyExport({ password: String(f.get("password")), otp: String(f.get("otp") || "") || null, passphrase });
      setWaiting(true);
      // Le service système prépare le fichier ; on le récupère dès qu'il est prêt.
      for (let i = 0; i < 40; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        if (await api.fetchKeyExport()) {
          setAskKey(false);
          setInfo(t("Fichier PFX téléchargé. Il n'existe plus sur le serveur : gardez-le en lieu sûr."));
          return;
        }
      }
      setError(t("Le serveur n'a pas préparé le fichier à temps."));
    } catch (err) {
      setError(err instanceof ApiError && err.problems.length ? err.problems.join(", ") : err instanceof Error ? err.message : t("Échec"));
    } finally {
      setWaiting(false);
    }
  }

  if (st.mode !== "custom") {
    return (
      <div className="card stackv">
        <h2>{t("Exporter le certificat")}</h2>
        <p className="note">{t("Rien à exporter : le serveur utilise son certificat interne. Importez d'abord un certificat.")}</p>
      </div>
    );
  }
  return (
    <div className="card stackv">
      <h2>{t("Exporter le certificat")}</h2>
      <p className="note">{t("Partie publique, au format PEM. Chaque export est inscrit au journal.")}</p>
      <div className="row">
        {PARTS.map((p) => (
          <button key={p.part} className="btn ghost" disabled={p.part === "chain" && !st.chain.length}
            onClick={() => exportPart(p.part)}>{t(p.label)}</button>
        ))}
      </div>
      {!askKey ? (
        <div className="row">
          <button className="btn danger" disabled={busy} onClick={() => setAskKey(true)}>{t("Exporter aussi la clé privée…")}</button>
        </div>
      ) : (
        <form className="stackv danger-zone" onSubmit={exportKey}>
          <h3>{t("Export de la clé privée")}</h3>
          <p className="note">
            {t("Avec cette clé, n'importe qui peut se faire passer pour ce serveur. Elle est livrée dans un fichier PFX chiffré (AES-256) par le mot de passe que vous choisissez ci-dessous, téléchargeable une seule fois, dans les 5 minutes. Confirmez votre identité pour continuer.")}
          </p>
          <label>{t("Votre mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>
          <label>{t("Code TOTP (si activé)")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" /></label>
          <label>{t("Mot de passe du fichier PFX (12 caractères minimum)")}<input name="passphrase" type="password" autoComplete="new-password" minLength={12} required /></label>
          <label>{t("Confirmation")}<input name="passphrase2" type="password" autoComplete="new-password" minLength={12} required /></label>
          <label className="inline"><input type="checkbox" required /> {t("Je comprends que ce fichier doit être protégé comme un mot de passe.")}</label>
          <div className="row">
            <button className="btn danger" disabled={busy || waiting}>{waiting ? t("Préparation…") : t("Exporter la clé")}</button>
            <button type="button" className="btn ghost" onClick={() => { setAskKey(false); setError(""); }}>{t("Annuler")}</button>
          </div>
        </form>
      )}
      {info && <p className="ok" role="status">{info}</p>}
      {error && <p className="err" role="alert">{error}</p>}
    </div>
  );
}

export function Server({ mfaActive = false }: { mfaActive?: boolean }) {
  const qc = useQueryClient();
  const tls = useQuery({
    queryKey: ["tls"],
    queryFn: api.tls,
    // Tant que le service système traite la demande, on regarde où il en est.
    refetchInterval: (q) => (q.state.data?.pending ? 1500 : false),
  });
  const [problems, setProblems] = useState<string[]>([]);
  const done = (st: TlsStatus) => { qc.setQueryData(["tls"], st); setProblems([]); };
  const reset = useMutation({
    mutationFn: api.resetTls,
    onSuccess: done,
    onError: (e: Error) => setProblems([e.message]),
  });

  if (tls.isPending) return <p>{t("Chargement…")}</p>;
  if (tls.error) return <p className="err">{tls.error.message}</p>;
  const st = tls.data;
  const busy = st.pending || reset.isPending;
  const last = st.last_result;

  return (
    <section className="stackv narrow">
      <div className="card stackv">
        <h2>{t("Certificat HTTPS")}</h2>
        <Current st={st} />
        {st.pending && <p role="status">{t("Changement en cours, le serveur recharge sa configuration…")}</p>}
        {!st.pending && last && (
          <p role="status" className={last.ok ? "ok" : "err"}>
            {last.message}{last.at && ` (${fmtDateTime(last.at)})`}
          </p>
        )}
        {problems.map((p) => <p key={p} className="err" role="alert">{p}</p>)}
        {st.mode === "custom" && (
          <div className="row">
            <button
              className="btn ghost" disabled={busy}
              onClick={() => { if (confirm(t("Revenir au certificat interne du serveur ?"))) reset.mutate(); }}>
              {t("Revenir au certificat interne")}
            </button>
          </div>
        )}
      </div>

      <ImportCard st={st} busy={busy} onDone={done} />
      <ExportCard st={st} busy={busy} />
      <PortCard st={st} />
      <Security mfaActive={mfaActive} />
    </section>
  );
}
