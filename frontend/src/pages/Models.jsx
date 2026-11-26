import { useEffect, useState } from "react";
import { Scale } from "lucide-react";
import { api, bytes, num } from "../api";
import { Banner, Page, Pill } from "../components";
import { METRIC_LABELS, formatDuration, metricColor } from "../labels";

const STATUSES = ["EXPERIMENTAL", "CANDIDATE", "VALIDATED", "VALIDATED WITH WARNING", "REVALIDATION REQUIRED", "ARCHIVED"];

export default function Models() {
  const [rows, setRows] = useState([]);
  const [selected, setSelected] = useState([]);
  const [comparison, setComparison] = useState([]);
  const [error, setError] = useState("");

  async function load() {
    setRows(await api("/api/models"));
  }
  useEffect(() => { load().catch((err) => setError(err.message)); }, []);

  async function promote(id, status) {
    try {
      await api(`/api/models/${id}/status`, { method: "POST", body: { status } });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function compare() {
    try {
      const result = await api(`/api/models/compare?ids=${selected.join(",")}`);
      setComparison(result.models);
    } catch (err) {
      setError(err.message);
    }
  }

  function toggle(id) {
    setSelected(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  }

  return (
    <Page kicker="Models" title="Saved models" lead="Keep the models worth comparing, then mark which ones are ready to trust." action={<button className="primary with-icon" onClick={compare}><Scale size={16} aria-hidden="true" />Compare selected</button>}>
      <Banner error={error} />
      <div className="table-wrap">
        <h2>Registry</h2>
        <table>
          <thead><tr><th></th><th>Name</th><th>Version</th><th>Status</th><th>F1 score</th><th>ROC AUC</th><th>Average precision</th><th>Training time</th><th>Size</th><th>Lifecycle</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td><input type="checkbox" checked={selected.includes(row.id)} onChange={() => toggle(row.id)} /></td>
                <td>{row.name}</td>
                <td>{row.version}</td>
                <td><Pill value={row.status} /></td>
                <td style={{ color: metricColor("f1_macro", row.f1_macro), fontWeight: 650 }}>{num(row.f1_macro)}</td>
                <td style={{ color: metricColor("roc_auc", row.roc_auc) }}>{num(row.roc_auc)}</td>
                <td style={{ color: metricColor("average_precision", row.average_precision) }}>{num(row.average_precision)}</td>
                <td>{formatDuration(row.fit_seconds)}</td>
                <td>{bytes(row.size_bytes)}</td>
                <td>
                  <select value={row.status} onChange={(event) => promote(row.id, event.target.value)}>
                    {STATUSES.map((status) => <option key={status}>{status}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {comparison.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <h2>Comparison</h2>
          <table>
            <thead><tr><th>Metric</th>{comparison.map((row) => <th key={row.id}>{row.name} {row.version}</th>)}</tr></thead>
            <tbody>
              {["f1_macro", "roc_auc", "average_precision", "balanced_accuracy"].map((metric) => (
                <tr key={metric}>
                  <td>{METRIC_LABELS[metric]}</td>
                  {comparison.map((row) => <td key={row.id} style={{ color: metricColor(metric, row[metric]), fontWeight: 650 }}>{num(row[metric])}</td>)}
                </tr>
              ))}
              <tr><td>Training time</td>{comparison.map((row) => <td key={row.id}>{formatDuration(row.fit_seconds)}</td>)}</tr>
              <tr><td>Model size</td>{comparison.map((row) => <td key={row.id}>{bytes(row.size_bytes)}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
    </Page>
  );
}
