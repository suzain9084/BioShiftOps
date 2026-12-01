import { useEffect, useState } from "react";
import { RefreshCw, Save, ShieldCheck } from "lucide-react";
import JsonEditor from "../JsonEditor";
import { useParams } from "react-router-dom";
import { api } from "../api";
import { Banner, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import {
  btnGhost,
  btnPrimary,
  card,
  cards2,
  grid,
  groupTrack,
  meterClass,
  muted,
  qualityLabel,
  qualityList,
  row,
  scoreBarClass,
  scoreTextClass,
  tableWrap,
} from "../ui";

const MAPPING_TEMPLATE = {
  "source file name without .csv, such as bvp_signal": "canonical name: physio.bvp, physio.eda, physio.temperature, physio.acc, physio.hr, physio.ibi, neuro.eeg, neuro.fnirs, or behavior.eye",
};

function registeredMetadata(document) {
  if (document && document.manifest_version && document.metadata && typeof document.metadata === "object") {
    return document.metadata;
  }
  return document && typeof document === "object" ? document : {};
}

function schemaMapping(metadata) {
  const mapping = metadata?.schema_mapping;
  if (mapping && typeof mapping === "object" && !Array.isArray(mapping)) return mapping;
  return {};
}

function percent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Math.round(Number(value) * 100)}%`;
}

const QUALITY_PARTS = [
  ["missing", "Files present"],
  ["range", "Values in range"],
  ["continuity", "Continuous timing"],
  ["schema", "Readable files"],
  ["integrity", "Files unchanged"],
];

function text(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export default function DatasetDetail() {
  const { confirmHeavy } = useToast();
  const { id } = useParams();
  const [dataset, setDataset] = useState(null);
  const [subjects, setSubjects] = useState([]);
  const [draft, setDraft] = useState("");
  const [quality, setQuality] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  async function load() {
    const [next, people, active, report] = await Promise.all([
      api(`/api/datasets/${id}`),
      api(`/api/datasets/${id}/subjects`),
      api(`/api/datasets/${id}/manifest`),
      api(`/api/datasets/${id}/quality`).catch((err) => {
        if (String(err.message || "").includes("No quality report")) return null;
        throw err;
      }),
    ]);
    const saved = registeredMetadata(active?.document);
    const mapping = schemaMapping(saved);
    setDataset(next);
    setSubjects(people);
    setQuality(report);
    setDraft(JSON.stringify(Object.keys(mapping).length ? mapping : MAPPING_TEMPLATE, null, 2));
    setLoading(false);
  }

  useEffect(() => {
    setLoading(true);
    load().catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, [id]);

  async function run(action, path, options = {}) {
    const { heavy = false, ...request } = options;
    if (heavy && !(await confirmHeavy())) return;
    setBusy(true);
    setError("");
    setNote("");
    try {
      const result = await api(path, request);
      await load();
      setNote(typeof action === "function" ? action(result) : action);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (loading && !dataset) return <Page title="Dataset"><Banner error={error} /><Loading label="Loading dataset…" /></Page>;
  if (!dataset) return <Page title="Dataset"><Banner error={error} /></Page>;

  const syncing = dataset.status === "syncing";

  return (
    <Page kicker="Dataset" title={dataset.name} lead="Synchronize the recordings, then score whether they are ready to use." action={<Pill value={dataset.status} />}>
      <Banner error={error} note={note} />
      {busy && <Loading label="Updating the dataset…" />}
      <div className={`${row} mb-3`}>
        <button className={btnPrimary} disabled={busy || syncing} onClick={() => run("Synchronization finished.", `/api/datasets/${id}/sync`, { method: "POST", body: { wait: true }, heavy: true })}><RefreshCw size={16} aria-hidden="true" />Synchronize</button>
        <button className={btnGhost} disabled={busy || syncing} onClick={() => run((result) => `Quality ${result.status} · ${percent(result.overall_score)}.`, `/api/datasets/${id}/quality`, { method: "POST", body: {}, heavy: true })}><ShieldCheck size={16} aria-hidden="true" />Score quality</button>
        <button className={btnGhost} disabled={busy || syncing} onClick={() => run((result) => (result.ok ? "Checksums match the registered files." : `Integrity check found ${result.changed.length} changed and ${result.missing.length} missing files.`), `/api/datasets/${id}/verify`, { method: "POST", body: {}, heavy: true })}><ShieldCheck size={16} aria-hidden="true" />Verify integrity</button>
      </div>
      <article className={`${card} mb-3.5`}>
        <h2>Quality</h2>
        {!quality && <p className={muted}>Score quality after synchronization. The score checks that expected signals are present, values look plausible, timing is continuous, and downloaded files are unchanged.</p>}
        {quality && (
          <>
            <p>
              <Pill value={quality.status} />{" "}
              <strong className={scoreTextClass(quality.overall_score)}>Score {percent(quality.overall_score)}</strong>
            </p>
            <div className={qualityList}>
              {QUALITY_PARTS.map(([key, label]) => {
                const value = quality.components?.[key];
                const width = Number.isFinite(Number(value)) ? Math.max(0, Math.min(1, Number(value))) * 100 : 0;
                return (
                  <div key={key}>
                    <div className={qualityLabel}>
                      <span>{label}</span>
                      <strong className={scoreTextClass(value)}>{percent(value)}</strong>
                    </div>
                    <div className={groupTrack}><div className={`h-full ${meterClass(width)} ${scoreBarClass(value)}`} /></div>
                  </div>
                );
              })}
            </div>
            {quality.summary?.missing > 0 && (
              <p>{quality.summary.missing} of {quality.summary.files_expected} expected signal files are missing.</p>
            )}
            {quality.status === "PASS" && !(quality.issues || []).length && <p className={muted}>This dataset looks ready to use.</p>}
            {(quality.issues || []).slice(0, 8).map((issue, index) => (
              <p key={`${issue.code}-${issue.subject}-${issue.signal}-${index}`}>{issue.subject} · {issue.signal} · {issue.message}</p>
            ))}
            {(quality.issues || []).length > 8 && <p className={muted}>{(quality.issues.length - 8)} more issues are listed on the report.</p>}
          </>
        )}
      </article>
      <div className={`${grid} ${cards2}`}>
        <article className={card}>
          <h2>Dataset</h2>
          <p>{text(dataset.description)}</p>
          <p>Version: {dataset.version}</p>
          <p>Drive folder: <code>{dataset.drive_root_folder_id}</code></p>
          <p>Registered: {dataset.registered_at}</p>
          <p>Last sync: {dataset.last_sync_at || "not synchronized"}</p>
        </article>
        <article className={card}>
          <h2>Synchronization</h2>
          <p>{dataset.subjects_discovered} subject folders</p>
          <p>{dataset.files_downloaded} files downloaded · {dataset.subjects_failed} failed</p>
          <p>{dataset.last_sync_at ? "Files are downloaded and ready to score." : "Files download when you synchronize."}</p>
        </article>
      </div>

      <div className={`${tableWrap} mt-3.5`}>
        <h2>Subjects</h2>
        {!subjects.length && <p className={muted}>Synchronize to download the subject folders from Drive.</p>}
        {subjects.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>Folder</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {subjects.map((subject) => (
                <tr key={subject.id}>
                  <td>{subject.original_subject_id}</td>
                  <td><Pill value={subject.status} /></td>
                  <td>
                    {subject.error_message && <div className={muted}>{subject.error_message}</div>}
                    {subject.status === "failed" && (
                      <button className={btnGhost} type="button" disabled={busy} onClick={() => run("Retry finished.", `/api/datasets/${id}/subjects/${subject.id}/retry`, { method: "POST", body: { wait: true }, heavy: true })}>Retry</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <form className={`${card} mt-3.5`} onSubmit={(event) => {
        event.preventDefault();
        let parsed;
        try {
          parsed = JSON.parse(draft);
        } catch {
          setError("The metadata is not valid JSON.");
          return;
        }
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          setError("The metadata must be a JSON object.");
          return;
        }
        run("Schema mapping saved.", `/api/datasets/${id}/manifest`, { method: "POST", body: { metadata: { schema_mapping: parsed }, wait: true } });
      }}>
        <h2>Schema mapping</h2>
        <p className={muted}>Replace each note with a source file name and its application signal name, such as bvp_signal and physio.bvp. Saving updates this mapping and does not download files.</p>
        <JsonEditor label="Schema mapping" value={draft} onChange={setDraft} />
        <button className={btnPrimary} type="submit" disabled={busy || !draft.trim() || syncing}><Save size={16} aria-hidden="true" />Save schema mapping</button>
      </form>
    </Page>
  );
}
