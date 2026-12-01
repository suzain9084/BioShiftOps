import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, num } from "../api";
import { Banner, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import { btnPrimary, card, homeStat, homeStatValue, homeStats, row, sectionGap, tableWrap } from "../ui";

export default function Validation() {
  const { confirmHeavy } = useToast();
  const [models, setModels] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [rows, setRows] = useState([]);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [modelId, setModelId] = useState("");
  const [target, setTarget] = useState("");
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);

  async function load() {
    const [mods, sets, history] = await Promise.all([api("/api/models"), api("/api/platform/datasets"), api("/api/validations")]);
    setModels(mods); setDatasets(sets); setRows(history);
    setModelId((current) => current || String(mods[0]?.id || ""));
    setTarget((current) => current || String(sets[1]?.id || sets[0]?.id || ""));
    setLoading(false);
  }
  useEffect(() => { load().catch((err) => setError(err.message)).finally(() => setLoading(false)); }, []);

  async function validate() {
    if (!(await confirmHeavy())) return;
    setError("");
    setChecking(true);
    try {
      const result = await api(`/api/models/${modelId}/validate`, { method: "POST", body: { target_dataset_version_id: Number(target) } });
      setReport(result);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setChecking(false);
    }
  }

  const reportCard = report?.report || {};
  return (
    <Page kicker="Checks" title="Revalidation" lead="Compare the dataset a model trained on with another real recording. This does not add noise or drop a sensor." action={<button className={btnPrimary} onClick={validate} disabled={checking || loading}><ShieldCheck size={16} aria-hidden="true" />{checking ? "Validating…" : "Validate"}</button>}>
      <Banner error={error} />
      {loading && <Loading label="Loading validations…" />}
      {checking && <Loading label="Comparing the recordings…" />}
      <div className={`${card} ${row}`}>
        <label>Model
          <select value={modelId} onChange={(event) => setModelId(event.target.value)}>
            {models.map((model) => <option key={model.id} value={model.id}>{model.name} {model.version}</option>)}
          </select>
        </label>
        <label>Target dataset
          <select value={target} onChange={(event) => setTarget(event.target.value)}>
            {datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} {dataset.version}</option>)}
          </select>
        </label>
      </div>
      {report && (
        <article className={`${card} mt-3.5`}>
          <h2>{reportCard.model || "Result"} <Pill value={report.status} /></h2>
          <div className={homeStats}>
            <article className={homeStat}><strong className={homeStatValue}>{report.schema_status || "—"}</strong><span className="mt-1.5 block">Schema</span></article>
            <article className={homeStat}><strong className={homeStatValue}>{report.quality_status || "—"}</strong><span className="mt-1.5 block">Quality</span></article>
            <article className={homeStat}><strong className={homeStatValue}>{num(report.reference_f1)}</strong><span className="mt-1.5 block">Original F1</span></article>
            <article className={homeStat}><strong className={homeStatValue}>{num(report.target_f1)}</strong><span className="mt-1.5 block">New recording F1</span></article>
          </div>
          <p>Feature shift {reportCard.feature_drift || "—"} · representation {reportCard.representation_drift || "—"} · predictions {reportCard.prediction_drift || "—"} · change {num(report.performance_drop)}</p>
          <p>Recommendation: <strong>{report.status}</strong></p>
          <p className="mt-3 text-muted">{reportCard.disclaimer}</p>
        </article>
      )}
      <div className={`${tableWrap} ${sectionGap}`}>
        <h2>Earlier checks</h2>
        <table>
          <thead><tr><th>ID</th><th>Model</th><th>Target</th><th>Drop</th><th>Status</th></tr></thead>
          <tbody>{rows.map((row) => <tr key={row.id}><td>V{row.id}</td><td>{row.model_version_id}</td><td>{row.target_dataset_version_id}</td><td>{num(row.performance_drop)}</td><td><Pill value={row.status} /></td></tr>)}</tbody>
        </table>
      </div>
    </Page>
  );
}
