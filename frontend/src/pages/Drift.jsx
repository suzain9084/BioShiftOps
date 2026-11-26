import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { api, num } from "../api";
import { Banner, Chart, Page, Pill } from "../components";
import { SCENARIO_GROUPS, heatmapGroups, scenarioInfo } from "../scenarios";

export default function Drift() {
  const [datasets, setDatasets] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [models, setModels] = useState([]);
  const [runs, setRuns] = useState([]);
  const [current, setCurrent] = useState(null);
  const [heatmap, setHeatmap] = useState(null);
  const [association, setAssociation] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ reference: "", target: "", pipeline: "", model: "", scenario: "cross_dataset", severity: 0.4, modality: "physio.eda" });

  async function load() {
    const [sets, pipes, mods, history, heat, link] = await Promise.all([
      api("/api/platform/datasets"), api("/api/pipelines"), api("/api/models"), api("/api/drift"), api("/api/drift/heatmap"), api("/api/analysis/association"),
    ]);
    setDatasets(sets); setPipelines(pipes); setModels(mods); setRuns(history); setHeatmap(heat); setAssociation(link);
    setForm((currentForm) => ({
      ...currentForm,
      reference: currentForm.reference || String(sets[0]?.id || ""),
      target: currentForm.target || String(sets[1]?.id || sets[0]?.id || ""),
      pipeline: currentForm.pipeline || String(pipes[0]?.id || ""),
      model: currentForm.model || String(mods[0]?.id || ""),
    }));
  }
  useEffect(() => { load().catch((err) => setError(err.message)); }, []);

  async function run(event) {
    event.preventDefault();
    setError("");
    try {
      const result = await api("/api/drift", {
        method: "POST",
        body: {
          reference_dataset_version_id: Number(form.reference),
          target_dataset_version_id: Number(form.target),
          pipeline_version_id: Number(form.pipeline),
          model_version_id: form.model ? Number(form.model) : null,
          scenario: form.scenario,
          perturbation: { severity: Number(form.severity), modality: form.modality, seed: 1 },
        },
      });
      setCurrent(result);
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function open(id) {
    setCurrent(await api(`/api/drift/${id}`));
  }

  const summary = current?.summary || {};
  const featureMetrics = (current?.metrics || []).filter((metric) => metric.level === "feature");
  const histogramMetric = featureMetrics.find((metric) => metric.histogram);
  const histogram = histogramMetric?.histogram;
  const histogramFeature = histogramMetric?.feature_name || "this feature";
  const pca = summary.pca || {};
  const selected = scenarioInfo(form.scenario);
  const currentPurpose = scenarioInfo(current?.scenario);
  const heatGroups = heatmapGroups(heatmap);
  const associationGroups = associationSections(association);
  const robustnessScenario = selected?.group.id === "robustness";
  return (
    <Page kicker="Shift" title="Has the data moved?" lead="Each check answers one question. A new recording is separate from a simulated sensor change.">
      <Banner error={error} />
      <form className="card" onSubmit={run}>
        <div className="row">
          <label>Reference<select value={form.reference} onChange={(event) => setForm({ ...form, reference: event.target.value })}>{options(datasets)}</select></label>
          {form.scenario === "cross_dataset" && (
            <label>Target<select value={form.target} onChange={(event) => setForm({ ...form, target: event.target.value })}>{options(datasets)}</select></label>
          )}
          <label>Pipeline<select value={form.pipeline} onChange={(event) => setForm({ ...form, pipeline: event.target.value })}>{pipelines.map((row) => <option key={row.id} value={row.id}>{row.name} {row.version}</option>)}</select></label>
          <label>Model<select value={form.model} onChange={(event) => setForm({ ...form, model: event.target.value })}>{models.map((row) => <option key={row.id} value={row.id}>{row.name} {row.version}</option>)}</select></label>
          <label>Scenario
            <select value={form.scenario} onChange={(event) => setForm({ ...form, scenario: event.target.value })}>
              {SCENARIO_GROUPS.map((group) => (
                <optgroup key={group.id} label={group.title}>
                  {group.scenarios.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          {robustnessScenario && (
            <label>Severity<input type="number" step="0.05" value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })} /></label>
          )}
          {form.scenario === "drop_modality" && (
            <label>Modality
              <select value={form.modality} onChange={(event) => setForm({ ...form, modality: event.target.value })}>
                {["physio.bvp", "physio.eda", "physio.temperature", "physio.acc", "physio.hr", "neuro.eeg"].map((item) => <option key={item}>{item}</option>)}
              </select>
            </label>
          )}
          <button className="primary with-icon"><Play size={16} aria-hidden="true" />Run drift</button>
        </div>
        {selected && <p className="muted">{selected.group.question} {selected.detail} {selected.group.note}</p>}
      </form>
      {current && currentPurpose && <p className="muted">{currentPurpose.group.title}. {currentPurpose.group.note}</p>}
      {current && (
        <div className="grid cards-2" style={{ marginTop: 14 }}>
          <article className="card">
            <h2>Reference {summary.n_reference} windows → target {summary.n_target}</h2>
            <p>Overall feature drift {num(current.overall_score)} · risk {num(current.risk_score)} <Pill value={current.risk_label} /></p>
            <p>Macro-F1 {num(summary.reference_f1)} → {num(summary.target_f1)} · loss {num(summary.performance_loss)}</p>
            <p className="muted">{summary.disclaimer}</p>
          </article>
          <article className="card">
            {Object.entries(summary.components || {}).map(([name, value]) => <div key={name}>{name}: {num(value)}</div>)}
          </article>
        </div>
      )}
      {featureMetrics.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 14 }}>
          <table>
            <thead><tr><th>Feature</th><th>KS</th><th>PSI</th><th>JS</th><th>Wasserstein</th><th>Status</th></tr></thead>
            <tbody>
              {featureMetrics.map((metric) => (
                <tr key={metric.feature_name}><td>{metric.feature_name}</td><td>{num(metric.ks)}</td><td>{num(metric.psi)}</td><td>{num(metric.js_divergence)}</td><td>{num(metric.wasserstein)}</td><td><Pill value={metric.status} /></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="grid cards-2">
        {histogram && (
          <article className="card">
            <h2 style={{ overflowWrap: "anywhere" }}>Distribution of {histogramFeature}</h2>
            <p className="muted">Each bar counts windows whose {histogramFeature} falls in that value bin. Teal is the reference table. Orange is the target table.</p>
            <Chart
              height={380}
              data={[
                { x: centers(histogram.edges), y: histogram.reference, type: "bar", name: "Reference windows", marker: { color: "#1d6b64" }, hovertemplate: "Value %{x:.3f}<br>%{y} reference windows<extra></extra>" },
                { x: centers(histogram.edges), y: histogram.target, type: "bar", name: "Target windows", marker: { color: "#c4622d" }, hovertemplate: "Value %{x:.3f}<br>%{y} target windows<extra></extra>" },
              ]}
              layout={{
                barmode: "overlay",
                title: { text: histogramFeature },
                xaxis: { title: { text: `Value of ${histogramFeature}` }, automargin: true },
                yaxis: { title: { text: "Number of windows" }, automargin: true },
                ...chartLabels,
              }}
            />
          </article>
        )}
        {pca.reference && (
          <article className="card">
            <h2>Feature summary of each window</h2>
            <p className="muted">Each mark is one window. Position comes from the two main patterns in the reference features. Marks close together have similar features. Circles are reference windows. Triangles are target windows.</p>
            <Chart
              height={380}
              data={[
                { x: pca.reference.map((point) => point[0]), y: pca.reference.map((point) => point[1]), mode: "markers", name: "Reference windows", marker: { color: "#1d6b64" }, hovertemplate: "Component 1 %{x:.2f}<br>Component 2 %{y:.2f}<extra>Reference window</extra>" },
                { x: (pca.target || []).map((point) => point[0]), y: (pca.target || []).map((point) => point[1]), mode: "markers", name: "Target windows", marker: { color: "#c4622d", symbol: "triangle-up" }, hovertemplate: "Component 1 %{x:.2f}<br>Component 2 %{y:.2f}<extra>Target window</extra>" },
              ]}
              layout={{
                title: { text: "Reference patterns, both tables" },
                xaxis: { title: { text: "Component 1 — main pattern" }, zeroline: true, automargin: true },
                yaxis: { title: { text: "Component 2 — second pattern" }, zeroline: true, automargin: true },
                ...chartLabels,
              }}
            />
          </article>
        )}
      </div>
      {heatGroups.map((group) => (
        <div className="table-wrap" key={group.id}>
          <h2>{group.title}</h2>
          <p className="muted">{group.question}{group.id === "robustness" ? " These columns are simulated probes, not drift in a new cohort." : ""}</p>
          <table>
            <thead><tr><th>Feature</th>{group.scenarios.map((scenario) => <th key={scenario}>{scenario}</th>)}</tr></thead>
            <tbody>
              {heatmap.features.slice(0, 18).map((row) => (
                <tr key={row.feature}><td>{row.feature}</td>{group.scenarios.map((scenario) => <td key={scenario}><Pill value={row.cells[scenario] || "—"} /></td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      <div className="card" style={{ marginTop: 14 }}>
        <h2>Drift and performance loss</h2>
        <p className="muted">Each correlation stays inside one purpose, so a noise probe is not treated as evidence about a new cohort.</p>
        {associationGroups.map((group) => (
          <div key={group.id} style={{ marginTop: 10 }}>
            <strong>{group.title}</strong>
            {Object.entries(group.spearman).map(([name, value]) => (
              <div key={name}>{name}: Spearman {num(value.rho)} (n={value.n})</div>
            ))}
          </div>
        ))}
      </div>
      <div className="table-wrap" style={{ marginTop: 14 }}>
        <h2>Runs</h2>
        <table>
          <thead><tr><th>ID</th><th>Purpose</th><th>Scenario</th><th>Score</th><th>Risk</th></tr></thead>
          <tbody>{runs.map((run) => <tr key={run.id}><td><button className="ghost" onClick={() => open(run.id)}>D{run.id}</button></td><td>{run.purpose_title || scenarioInfo(run.scenario)?.group.title || "—"}</td><td>{scenarioInfo(run.scenario)?.label || run.scenario}</td><td>{num(run.overall_score)}</td><td><Pill value={run.risk_label} /></td></tr>)}</tbody>
        </table>
      </div>
    </Page>
  );
}

const chartLabels = {
  margin: { t: 48, r: 18, b: 88, l: 72 },
  legend: { orientation: "h", yanchor: "top", y: -0.28 },
};

function options(datasets) {
  return datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} {dataset.version}</option>);
}

function associationSections(association) {
  if (!association) return [];
  const grouped = association.by_purpose?.length
    ? association.by_purpose
    : SCENARIO_GROUPS.map((group) => ({
      ...group,
      spearman: spearmanFor((association.points || []).filter((point) => point.purpose === group.id || scenarioInfo(point.scenario)?.group.id === group.id)),
    }));
  return grouped;
}

function spearmanFor(points) {
  const fields = { feature: "feature_drift", latent: "latent_drift", prediction: "prediction_drift", quality: "quality_drift", risk: "risk_score" };
  const usable = points.filter((point) => Number.isFinite(Number(point.performance_loss)));
  return Object.fromEntries(Object.entries(fields).map(([name, field]) => [name, spearman(usable.map((point) => [Number(point[field]), Number(point.performance_loss)]))]));
}

function spearman(pairs) {
  const usable = pairs.filter((pair) => Number.isFinite(pair[0]) && Number.isFinite(pair[1]));
  if (usable.length < 3) return { rho: null, n: usable.length };
  const rx = ranks(usable.map((pair) => pair[0]));
  const ry = ranks(usable.map((pair) => pair[1]));
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
  const mx = mean(rx);
  const my = mean(ry);
  let numerator = 0;
  let left = 0;
  let right = 0;
  for (let index = 0; index < usable.length; index += 1) {
    const dx = rx[index] - mx;
    const dy = ry[index] - my;
    numerator += dx * dy;
    left += dx * dx;
    right += dy * dy;
  }
  const denominator = Math.sqrt(left * right);
  return { rho: denominator === 0 ? null : numerator / denominator, n: usable.length };
}

function ranks(values) {
  const order = values.map((value, index) => ({ value, index })).sort((a, b) => a.value - b.value);
  const result = new Array(values.length);
  for (let start = 0; start < order.length;) {
    let end = start;
    while (end + 1 < order.length && order[end + 1].value === order[start].value) end += 1;
    const rank = (start + end) / 2 + 1;
    for (let index = start; index <= end; index += 1) result[order[index].index] = rank;
    start = end + 1;
  }
  return result;
}

function centers(edges) {
  const points = [];
  for (let index = 0; index < edges.length - 1; index += 1) points.push((edges[index] + edges[index + 1]) / 2);
  return points;
}
