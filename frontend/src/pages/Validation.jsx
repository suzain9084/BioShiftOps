import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, num } from "../api";
import { Banner, Page, Pill } from "../components";

export default function Validation() {
  const [models, setModels] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [rows, setRows] = useState([]);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [modelId, setModelId] = useState("");
  const [target, setTarget] = useState("");

  async function load() {
    const [mods, sets, history] = await Promise.all([api("/api/models"), api("/api/platform/datasets"), api("/api/validations")]);
    setModels(mods); setDatasets(sets); setRows(history);
    setModelId((current) => current || String(mods[0]?.id || ""));
    setTarget((current) => current || String(sets[1]?.id || sets[0]?.id || ""));
  }
  useEffect(() => { load().catch((err) => setError(err.message)); }, []);

  async function validate() {
    setError("");
    try {
      const result = await api(`/api/models/${modelId}/validate`, { method: "POST", body: { target_dataset_version_id: Number(target) } });
      setReport(result);
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  const card = report?.report || {};
  return (
    <Page kicker="Checks" title="Revalidation" lead="Compare the dataset a model trained on with another real recording. This does not add noise or drop a sensor." action={<button className="primary with-icon" onClick={validate}><ShieldCheck size={16} aria-hidden="true" />Validate</button>}>
      <Banner error={error} />
      <div className="card row">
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
        <article className="card" style={{ marginTop: 14 }}>
          <h2>{card.model || "Result"} <Pill value={report.status} /></h2>
          <div className="home-stats">
            <article className="home-stat"><strong>{report.schema_status || "—"}</strong><span>Schema</span></article>
            <article className="home-stat"><strong>{report.quality_status || "—"}</strong><span>Quality</span></article>
            <article className="home-stat"><strong>{num(report.reference_f1)}</strong><span>Original F1</span></article>
            <article className="home-stat"><strong>{num(report.target_f1)}</strong><span>New recording F1</span></article>
          </div>
          <p>Feature shift {card.feature_drift || "—"} · representation {card.representation_drift || "—"} · predictions {card.prediction_drift || "—"} · change {num(report.performance_drop)}</p>
          <p>Recommendation: <strong>{report.status}</strong></p>
          <p className="muted">{card.disclaimer}</p>
        </article>
      )}
      <div className="table-wrap section-gap">
        <h2>Earlier checks</h2>
        <table>
          <thead><tr><th>ID</th><th>Model</th><th>Target</th><th>Drop</th><th>Status</th></tr></thead>
          <tbody>{rows.map((row) => <tr key={row.id}><td>V{row.id}</td><td>{row.model_version_id}</td><td>{row.target_dataset_version_id}</td><td>{num(row.performance_drop)}</td><td><Pill value={row.status} /></td></tr>)}</tbody>
        </table>
      </div>
    </Page>
  );
}
