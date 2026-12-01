import { useEffect, useState } from "react";
import { Scale } from "lucide-react";
import { api, bytes, num } from "../api";
import { Banner, Loading, Page, Pill } from "../components";
import { METRIC_LABELS, formatDuration } from "../labels";
import { btnPrimary, metricTextClass, sectionGap, tableWrap } from "../ui";

const STATUSES = ["EXPERIMENTAL", "CANDIDATE", "VALIDATED", "VALIDATED WITH WARNING", "REVALIDATION REQUIRED", "ARCHIVED"];

export default function Models() {
  const [rows, setRows] = useState([]);
  const [selected, setSelected] = useState([]);
  const [comparison, setComparison] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);

  async function load() {
    try {
      setRows(await api("/api/models"));
    } finally {
      setLoading(false);
    }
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
    setComparing(true);
    try {
      const result = await api(`/api/models/compare?ids=${selected.join(",")}`);
      setComparison(result.models);
    } catch (err) {
      setError(err.message);
    } finally {
      setComparing(false);
    }
  }

  function toggle(id) {
    setSelected(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  }

  return (
    <Page kicker="Models" title="Saved models" lead="Keep the models worth comparing, then mark which ones are ready to trust." action={<button className={btnPrimary} onClick={compare} disabled={comparing || selected.length < 2}><Scale size={16} aria-hidden="true" />{comparing ? "Comparing…" : "Compare selected"}</button>}>
      <Banner error={error} />
      {loading && <Loading label="Loading models…" />}
      {comparing && <Loading label="Comparing models…" />}
      {!loading && <div className={tableWrap}>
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
                <td className={`${metricTextClass("f1_macro", row.f1_macro)} font-[650]`}>{num(row.f1_macro)}</td>
                <td className={metricTextClass("roc_auc", row.roc_auc)}>{num(row.roc_auc)}</td>
                <td className={metricTextClass("average_precision", row.average_precision)}>{num(row.average_precision)}</td>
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
      </div>}
      {comparison.length > 0 && (
        <div className={`${tableWrap} ${sectionGap}`}>
          <h2>Comparison</h2>
          <table>
            <thead><tr><th>Metric</th>{comparison.map((row) => <th key={row.id}>{row.name} {row.version}</th>)}</tr></thead>
            <tbody>
              {["f1_macro", "roc_auc", "average_precision", "balanced_accuracy"].map((metric) => (
                <tr key={metric}>
                  <td>{METRIC_LABELS[metric]}</td>
                  {comparison.map((row) => <td key={row.id} className={`${metricTextClass(metric, row[metric])} font-[650]`}>{num(row[metric])}</td>)}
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
