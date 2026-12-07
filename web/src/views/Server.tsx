import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useEffect, useState } from "react";
import { api, ApiError, type CertPart, type TlsStatus } from "../api";
import { Security } from "./Security";

const day = (d: string) => new Date(d).toLocaleDateString("fr-FR", { dateStyle: "long" });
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
        Certificat <strong>interne</strong> généré par le serveur pour <code>{st.domain || "ce serveur"}</code>.
        Les navigateurs afficheront un avertissement tant que vous n'aurez pas déposé un certificat de votre autorité.
      </p>
    );
  }
  const left = daysLeft(c.not_after);
  return (
    <dl className="facts">
      <dt>Certificat</dt><dd>{c.subject}</dd>
      <dt>Émis par</dt><dd>{c.issuer}{c.self_signed && " (autosigné)"}</dd>
      <dt>Noms couverts</dt><dd>{c.names.join(", ") || "aucun"}</dd>
      <dt>Valable jusqu'au</dt>
      <dd className={left < 30 ? "err" : undefined}>{day(c.not_after)} ({left} jours restants)</dd>
      <dt>Chaîne</dt>
      <dd>{st.chain.length ? st.chain.map((x) => x.subject).join(" → ") : "aucun certificat intermédiaire déposé"}</dd>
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
    if (watch.error) { const t = setTimeout(goto, 2000); return () => clearTimeout(t); }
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
    if (!confirm(`Mind Mapper sera servi sur ${urlFor(st.domain, port)}. L'adresse actuelle cessera de répondre. Continuer ?`)) return;
    change.mutate(port);
  }

  return (
    <form className="card stackv" onSubmit={submit}>
      <h2>Port HTTPS</h2>
      <p>Adresse actuelle : <code>{st.url}</code></p>
      <p className="note">
        443 ou un port entre 1024 et 65535. Le serveur vérifie que le port est libre, adapte le proxy,
        SELinux et le pare-feu, contrôle que la nouvelle adresse répond, puis ferme l'ancienne.
        Si quelque chose ne va pas, il garde le port actuel.
      </p>
      <label>
        Nouveau port
        <input
          type="number" min={1} max={65535} required value={value}
          disabled={target !== null} onChange={(e) => setValue(e.target.value)}
        />
      </label>
      {target !== null && (
        <p role="status">
          Passage au port {target} en cours… Vous serez redirigé vers <code>{urlFor(st.domain, target)}</code>.
        </p>
      )}
      {problems.length > 0 && (
        <div className="err" role="alert">
          <strong>Port refusé :</strong>
          <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={st.pending || target !== null || change.isPending || Number(value) === st.port}>
          Changer le port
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
    if (file.size > 64 * 1024) { setProblems(["fichier trop volumineux pour un certificat (64 Ko au plus)"]); return; }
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
      <h2>Importer un certificat</h2>
      <p className="note">
        Le certificat doit couvrir <code>{st.domain || "le nom du serveur"}</code>. Le serveur vérifie que la clé
        correspond, les dates, la chaîne et ses signatures avant de l'installer, puis recharge le proxy sans coupure.
        En cas de problème, l'ancien certificat reste en place.
      </p>
      <div className="row" role="radiogroup" aria-label="Format">
        <label className="inline"><input type="radio" checked={format === "pem"} onChange={() => setFormat("pem")} /> PEM ou DER (.pem, .crt, .cer, .key)</label>
        <label className="inline"><input type="radio" checked={format === "pfx"} onChange={() => setFormat("pfx")} /> PKCS#12 (.pfx, .p12)</label>
      </div>
      {format === "pem" ? (
        <>
          {FIELDS.map((f) => (
            <label key={f.name}>
              {f.label}
              <input type="file" accept=".pem,.crt,.cer,.der,.key,.txt" onChange={(e) => readFile(f.name, e)} />
              <textarea
                rows={4} spellCheck={false} placeholder={`ou collez le contenu ici (${f.hint})`}
                required={f.required} value={form[f.name]}
                onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
              />
            </label>
          ))}
          <label>
            Mot de passe de la clé (seulement si elle est chiffrée)
            <input type="password" autoComplete="off" value={keyPassword} onChange={(e) => setKeyPassword(e.target.value)} />
          </label>
        </>
      ) : (
        <>
          <label>
            Fichier PFX ou P12 (certificat, clé et chaîne)
            <input type="file" accept=".pfx,.p12" onChange={readPfx} />
          </label>
          {pfx && <p className="note">Fichier choisi : {pfx.name}</p>}
          <label>
            Mot de passe du fichier
            <input type="password" autoComplete="off" value={pfxPassword} onChange={(e) => setPfxPassword(e.target.value)} />
          </label>
        </>
      )}
      {problems.length > 0 && (
        <div className="err" role="alert">
          <strong>Certificat refusé :</strong>
          <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={busy || upload.isPending || !ready}>Vérifier et installer</button>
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
    try { await api.exportCert(part); } catch (e) { setError(e instanceof Error ? e.message : "Échec"); }
  }

  async function exportKey(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const passphrase = String(f.get("passphrase"));
    if (passphrase !== String(f.get("passphrase2"))) { setError("Les deux saisies du mot de passe du fichier diffèrent."); return; }
    setError(""); setInfo("");
    try {
      await api.requestKeyExport({ password: String(f.get("password")), otp: String(f.get("otp") || "") || null, passphrase });
      setWaiting(true);
      // Le service système prépare le fichier ; on le récupère dès qu'il est prêt.
      for (let i = 0; i < 40; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        if (await api.fetchKeyExport()) {
          setAskKey(false);
          setInfo("Fichier PFX téléchargé. Il n'existe plus sur le serveur : gardez-le en lieu sûr.");
          return;
        }
      }
      setError("Le serveur n'a pas préparé le fichier à temps.");
    } catch (err) {
      setError(err instanceof ApiError && err.problems.length ? err.problems.join(", ") : err instanceof Error ? err.message : "Échec");
    } finally {
      setWaiting(false);
    }
  }

  if (st.mode !== "custom") {
    return (
      <div className="card stackv">
        <h2>Exporter le certificat</h2>
        <p className="note">Rien à exporter : le serveur utilise son certificat interne. Importez d'abord un certificat.</p>
      </div>
    );
  }
  return (
    <div className="card stackv">
      <h2>Exporter le certificat</h2>
      <p className="note">Partie publique, au format PEM. Chaque export est inscrit au journal.</p>
      <div className="row">
        {PARTS.map((p) => (
          <button key={p.part} className="btn ghost" disabled={p.part === "chain" && !st.chain.length}
            onClick={() => exportPart(p.part)}>{p.label}</button>
        ))}
      </div>
      {!askKey ? (
        <div className="row">
          <button className="btn danger" disabled={busy} onClick={() => setAskKey(true)}>Exporter aussi la clé privée…</button>
        </div>
      ) : (
        <form className="stackv danger-zone" onSubmit={exportKey}>
          <h3>Export de la clé privée</h3>
          <p className="note">
            Avec cette clé, n'importe qui peut se faire passer pour ce serveur. Elle est livrée dans un fichier PFX
            chiffré (AES-256) par le mot de passe que vous choisissez ci-dessous, téléchargeable une seule fois,
            dans les 5 minutes. Confirmez votre identité pour continuer.
          </p>
          <label>Votre mot de passe<input name="password" type="password" autoComplete="current-password" required /></label>
          <label>Code TOTP (si activé)<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" /></label>
          <label>Mot de passe du fichier PFX (12 caractères minimum)<input name="passphrase" type="password" autoComplete="new-password" minLength={12} required /></label>
          <label>Confirmation<input name="passphrase2" type="password" autoComplete="new-password" minLength={12} required /></label>
          <label className="inline"><input type="checkbox" required /> Je comprends que ce fichier doit être protégé comme un mot de passe.</label>
          <div className="row">
            <button className="btn danger" disabled={busy || waiting}>{waiting ? "Préparation…" : "Exporter la clé"}</button>
            <button type="button" className="btn ghost" onClick={() => { setAskKey(false); setError(""); }}>Annuler</button>
          </div>
        </form>
      )}
      {info && <p className="ok" role="status">{info}</p>}
      {error && <p className="err" role="alert">{error}</p>}
    </div>
  );
}

export function Server() {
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

  if (tls.isPending) return <p>Chargement…</p>;
  if (tls.error) return <p className="err">{tls.error.message}</p>;
  const st = tls.data;
  const busy = st.pending || reset.isPending;
  const last = st.last_result;

  return (
    <section className="stackv narrow">
      <div className="card stackv">
        <h2>Certificat HTTPS</h2>
        <Current st={st} />
        {st.pending && <p role="status">Changement en cours, le serveur recharge sa configuration…</p>}
        {!st.pending && last && (
          <p role="status" className={last.ok ? "ok" : "err"}>
            {last.message}{last.at && ` (${new Date(last.at).toLocaleString("fr-FR")})`}
          </p>
        )}
        {problems.map((p) => <p key={p} className="err" role="alert">{p}</p>)}
        {st.mode === "custom" && (
          <div className="row">
            <button
              className="btn ghost" disabled={busy}
              onClick={() => { if (confirm("Revenir au certificat interne du serveur ?")) reset.mutate(); }}>
              Revenir au certificat interne
            </button>
          </div>
        )}
      </div>

      <ImportCard st={st} busy={busy} onDone={done} />
      <ExportCard st={st} busy={busy} />
      <PortCard st={st} />
      <Security />
    </section>
  );
}
