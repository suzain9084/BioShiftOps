import { useEffect, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { api, num } from "../api";
import { Banner, Chart, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import { SCENARIO_GROUPS } from "../scenarios";
import { btnPrimary, card, muted, row, tableWrap } from "../ui";

export default function Simulator() {
  const { confirmHeavy } = useToast();
  const [datasets, setDatasets] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [models, setModels] = useState([]);
  const [form, setForm] = useState({ dataset: "", pipeline: "", model: "", kind: "gaussian_noise", modality: "physio.eda", severities: "0.05, 0.2, 0.5, 1.0" });
  const [result, setResult] = useState(null);
  const [robust, setRobust] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([api("/api/platform/datasets"), api("/api/pipelines"), api("/api/models"), api("/api/analysis/robustness")]).then(([sets, pipes, mods, robustRows]) => {
      setDatasets(sets); setPipelines(pipes); setModels(mods); setRobust(robustRows.models || []);
      setForm((current) => ({
        ...current,
        dataset: String(sets[0]?.id || ""),
        pipeline: String(pipes[0]?.id || ""),
        model: String(mods[0]?.id || ""),
      }));
    }).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);

  async function sweep(event) {
    event.preventDefault();
    if (!(await confirmHeavy())) return;
    setBusy(true);
    setError("");
    try {
      const points = await api("/api/shift/sweep", {
        method: "POST",
        body: {
          dataset_version_id: Number(form.dataset),
          pipeline_version_id: Number(form.pipeline),
          model_version_id: Number(form.model),
          kind: form.kind,
          modality: form.modality,
          severities: form.severities.split(",").map((item) => Number(item.trim())).filter((item) => !Number.isNaN(item)),
        },
      });
      setResult(points);
      const robustRows = await api("/api/analysis/robustness");
      setRobust(robustRows.models || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const points = result?.points || [];
  return (
    <Page kicker="Robustness" title="What-if simulator" lead="This changes a copy of one recording so you can see how the model reacts. It does not show that a new group of people has shifted.">
      <Banner error={error} />
      {loading && <Loading label="Loading the simulator…" />}
      {busy && <Loading label="Running the sweep…" />}
      <form className={card} onSubmit={sweep}>
        <div className={row}>
          <label>Dataset<select value={form.dataset} onChange={(event) => setForm({ ...form, dataset: event.target.value })}>{datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} {dataset.version}</option>)}</select></label>
          <label>Pipeline<select value={form.pipeline} onChange={(event) => setForm({ ...form, pipeline: event.target.value })}>{pipelines.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
          <label>Model<select value={form.model} onChange={(event) => setForm({ ...form, model: event.target.value })}>{models.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
          <label>Kind
            <select value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value })}>
              {SCENARIO_GROUPS.find((group) => group.id === "robustness").scenarios.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select>
          </label>
          <label>Severities<input value={form.severities} onChange={(event) => setForm({ ...form, severities: event.target.value })} /></label>
          <button className={btnPrimary} disabled={busy}><SlidersHorizontal size={16} aria-hidden="true" />{busy ? "Running…" : "Run sweep"}</button>
        </div>
      </form>
      {points.length > 0 && (
        <Chart
          data={[
            { x: points.map((point) => point.severity), y: points.map((point) => point.feature_drift), mode: "lines+markers", name: "Feature drift" },
            { x: points.map((point) => point.severity), y: points.map((point) => point.performance_loss), mode: "lines+markers", name: "Performance loss" },
          ]}
          layout={{ xaxis: { title: "severity" }, yaxis: { title: "score" } }}
        />
      )}
      <div className={tableWrap}>
        <table>
          <thead><tr><th>Severity</th><th>Drift</th><th>Loss</th><th>Decision</th></tr></thead>
          <tbody>{points.map((point) => <tr key={point.severity}><td>{point.severity}</td><td>{num(point.feature_drift)}</td><td>{num(point.performance_loss)}</td><td><Pill value={point.risk_label} /></td></tr>)}</tbody>
        </table>
      </div>
      <div className={card}>
        <h2>Robustness</h2>
        {robust.map((row) => <div key={row.model_version_id}>{row.model}: {num(row.robustness)} across {row.n_scenarios} scenarios (mean loss {num(row.mean_performance_loss)})</div>)}
        {!loading && !robust.length && <p className={muted}>Robustness uses controlled probes that include a model and a performance loss. Real-world validation runs stay out of this score.</p>}
      </div>
    </Page>
  );
}
