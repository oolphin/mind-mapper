import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useEffect, useState } from "react";
import { api, ApiError, type TlsStatus } from "../api";

const day = (d: string) => new Date(d).toLocaleDateString("fr-FR", { dateStyle: "long" });
const daysLeft = (d: string) => Math.floor((new Date(d).getTime() - Date.now()) / 86_400_000);

type Field = "certificate" | "private_key" | "chain";
const FIELDS: { name: Field; label: string; hint: string; required: boolean }[] = [
  { name: "certificate", label: "Certificat du serveur", hint: "BEGIN CERTIFICATE, .crt ou .pem", required: true },
  { name: "private_key", label: "Clé privée", hint: "BEGIN PRIVATE KEY, sans mot de passe", required: true },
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

export function Server() {
  const qc = useQueryClient();
  const tls = useQuery({
    queryKey: ["tls"],
    queryFn: api.tls,
    // Tant que le service système traite la demande, on regarde où il en est.
    refetchInterval: (q) => (q.state.data?.pending ? 1500 : false),
  });
  const [form, setForm] = useState<Record<Field, string>>({ certificate: "", private_key: "", chain: "" });
  const [problems, setProblems] = useState<string[]>([]);
  const done = (st: TlsStatus) => { qc.setQueryData(["tls"], st); setProblems([]); };
  const fail = (e: Error) => setProblems(e instanceof ApiError && e.problems.length ? e.problems : [e.message]);

  const upload = useMutation({
    mutationFn: api.uploadTls,
    onSuccess: (st) => { done(st); setForm({ certificate: "", private_key: "", chain: "" }); },
    onError: fail,
  });
  const reset = useMutation({ mutationFn: api.resetTls, onSuccess: done, onError: fail });

  async function readFile(name: Field, e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setForm((f) => ({ ...f, [name]: text }));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    upload.mutate(form);
  }

  if (tls.isPending) return <p>Chargement…</p>;
  if (tls.error) return <p className="err">{tls.error.message}</p>;
  const st = tls.data;
  const busy = st.pending || upload.isPending || reset.isPending;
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

      <PortCard st={st} />

      <form className="card stackv" onSubmit={submit}>
        <h2>Déposer un certificat</h2>
        <p className="note">
          Fichiers au format PEM. Le certificat doit couvrir <code>{st.domain || "le nom du serveur"}</code>.
          Le serveur vérifie que la clé correspond, les dates et la chaîne avant de l'installer, puis recharge
          le proxy sans coupure. En cas de problème, l'ancien certificat reste en place.
        </p>
        {FIELDS.map((f) => (
          <label key={f.name}>
            {f.label}
            <input type="file" accept=".pem,.crt,.cer,.key,.txt" onChange={(e) => readFile(f.name, e)} />
            <textarea
              rows={4} spellCheck={false} placeholder={`ou collez le contenu ici (${f.hint})`}
              required={f.required} value={form[f.name]}
              onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
            />
          </label>
        ))}
        {problems.length > 0 && (
          <div className="err" role="alert">
            <strong>Certificat refusé :</strong>
            <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
          </div>
        )}
        <div className="row">
          <button className="btn" disabled={busy || !form.certificate || !form.private_key}>
            Vérifier et installer
          </button>
        </div>
      </form>
    </section>
  );
}
