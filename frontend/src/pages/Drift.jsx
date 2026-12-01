import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Play } from "lucide-react";
import { api, num } from "../api";
import { Banner, Chart, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import { DRIFT_PART_LABELS, DRIFT_SCORE_LABELS, friendlyFeature, friendlySignal } from "../labels";
import { SCENARIO_GROUPS, scenarioInfo } from "../scenarios";
import {
  btnGhost,
  btnPrimary,
  card,
  cards2,
  empty,
  featureStatValue,
  grid,
  groupTrack,
  homeStatValue,
  meterClass,
  muted,
  pipelineToggle,
  qualityLabel,
  qualityList,
  row,
  scoreBarClass,
  scoreGrid,
  scoreTextClass,
  tableWrap,
  withIcon,
} from "../ui";

export default function Drift() {
  const { confirmHeavy } = useToast();
  const [datasets, setDatasets] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [models, setModels] = useState([]);
  const [runs, setRuns] = useState([]);
  const [current, setCurrent] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [opening, setOpening] = useState(false);
  const [featuresOpen, setFeaturesOpen] = useState(false);
  const [form, setForm] = useState({ reference: "", target: "", pipeline: "", model: "", scenario: "cross_dataset", severity: 0.4, modality: "physio.eda" });

  async function load() {
    const [sets, pipes, mods, history] = await Promise.all([
      api("/api/platform/datasets"), api("/api/pipelines"), api("/api/models"), api("/api/drift"),
    ]);
    setDatasets(sets); setPipelines(pipes); setModels(mods); setRuns(history);
    setForm((currentForm) => ({
      ...currentForm,
      reference: currentForm.reference || String(sets[0]?.id || ""),
      target: currentForm.target || String(sets[1]?.id || sets[0]?.id || ""),
      pipeline: currentForm.pipeline || String(pipes[0]?.id || ""),
      model: currentForm.model || String(mods[0]?.id || ""),
    }));
    setLoading(false);
  }
  useEffect(() => { load().catch((err) => setError(err.message)).finally(() => setLoading(false)); }, []);

  async function run(event) {
    event.preventDefault();
    if (!(await confirmHeavy())) return;
    setError("");
    setRunning(true);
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
    } finally {
      setRunning(false);
    }
  }

  async function open(id) {
    setOpening(true);
    try {
      setCurrent(await api(`/api/drift/${id}`));
    } catch (err) {
      setError(err.message);
    } finally {
      setOpening(false);
    }
  }

  useEffect(() => {
    if (loading || running) return undefined;
    if (matchesInput(current, form)) return undefined;
    const match = runs.find((run) => matchesInput(run, form));
    if (!match || current?.id === match.id) return undefined;
    let cancelled = false;
    setOpening(true);
    api(`/api/drift/${match.id}`)
      .then((result) => {
        if (!cancelled) setCurrent(result);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setOpening(false);
      });
    return () => {
      cancelled = true;
      setOpening(false);
    };
  }, [loading, running, current, runs, form]);

  const selected = scenarioInfo(form.scenario);
  const robustnessScenario = selected?.group.id === "robustness";
  const shown = matchesInput(current, form);
  const summary = shown ? current.summary || {} : {};
  const breakdown = shown ? breakdownOf(current) : { overall: null, scores: [] };
  const featureView = shown ? featuresForInput(current.metrics, form) : { rows: [], filtered: false };
  const histogramMetric = featureView.rows.find((metric) => metric.histogram);
  const histogram = histogramMetric?.histogram;
  const histogramFeature = histogramMetric ? friendlyFeature(histogramMetric.feature_name) : "";
  const pca = summary.pca || {};
  const tsne = summary.tsne || {};
  const rawRows = shown ? (current.metrics || []).filter((metric) => metric.level === "raw") : [];
  const matchingRuns = runs.filter((run) => matchesInput(run, form));
  const showPerformance = Number.isFinite(Number(summary.reference_f1)) && Number.isFinite(Number(summary.target_f1));
  return (
    <Page kicker="Shift" title="Has the data moved?" lead="Each check answers one question. A new recording is separate from a simulated sensor change.">
      <Banner error={error} />
      {loading && <Loading label="Loading shift checks…" />}
      {running && <Loading label="Running the check…" />}
      {opening && <Loading label="Loading this check…" />}
      <form className={card} onSubmit={run}>
        <div className={row}>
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
          <button className={btnPrimary} disabled={running || loading}><Play size={16} aria-hidden="true" />{running ? "Running…" : "Run drift"}</button>
        </div>
      </form>
      {!shown && !loading && <p className={`${muted} mt-3.5`}>Run drift to score this input. Earlier runs of the same input are listed below.</p>}
      {shown && (
        <article className={`${card} mt-3.5`}>
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2>Overall drift</h2>
              <p className={muted}>{selected?.group.question} {selected?.detail}</p>
            </div>
            <div className="text-right">
              <strong className={`${homeStatValue} ${scoreTextClass(breakdown.overall, true)}`}>{percent(breakdown.overall)}</strong>
              <div className="mt-1"><Pill value={current.risk_label} /></div>
            </div>
          </div>
          <p className="mt-2">Reference {summary.n_reference} windows → target {summary.n_target}</p>
          {summary.schema_status && <p>Schema <Pill value={summary.schema_status} /></p>}
          {showPerformance && <p>Macro-F1 {num(summary.reference_f1)} → {num(summary.target_f1)} · loss {num(summary.performance_loss)}</p>}
          <p className={muted}>The overall score mixes quality, raw signals, features, and predictions. Representation is included when the model has a hidden layer.</p>
          {summary.disclaimer && <p className={muted}>{summary.disclaimer}</p>}
        </article>
      )}
      {shown && breakdown.scores.length > 0 && (
        <div className={scoreGrid}>
          {breakdown.scores.filter((score) => score.id !== "latent" || score.source === "encoder").map((score) => (
            <article className={card} key={score.id}>
              <div className="flex items-baseline justify-between gap-3">
                <h3>{DRIFT_SCORE_LABELS[score.id] || score.id}</h3>
                <strong className={`${featureStatValue} ${scoreTextClass(score.score, true)}`}>{percent(score.score)}</strong>
              </div>
              <p className={muted}>
                <Pill value={band(score.score)} />
                {score.weight != null && <span> · {percent(score.weight)} of the overall score</span>}
              </p>
              {score.id === "feature" && featureView.filtered && (
                <p className={muted}>This score averages every feature. The table below lists {friendlySignal(form.modality)}.</p>
              )}
              {score.note && <p className={muted}>{score.note}</p>}
              {score.id === "quality" && score.reference != null && (
                <p>Quality score {percent(score.reference)} → {percent(score.target)}</p>
              )}
              {score.parts?.length > 0 && (
                <div className={qualityList}>
                  {score.parts.map((part) => (
                    <div key={part.id}>
                      <div className={qualityLabel}>
                        <span>
                          {DRIFT_PART_LABELS[part.id] || part.id}
                          {part.reference != null && part.target != null && <span className={muted}> {percent(part.reference)} → {percent(part.target)}</span>}
                        </span>
                        <strong className={scoreTextClass(part.score, true)}>
                          {percent(part.score)}
                          {rawDiffers(part) && <span className={muted}> ({num(part.value)})</span>}
                        </strong>
                      </div>
                      <div className={groupTrack}><div className={`h-full ${meterClass(Number(part.score) * 100)} ${scoreBarClass(part.score, true)}`} /></div>
                    </div>
                  ))}
                </div>
              )}
            </article>
          ))}
        </div>
      )}
      {shown && rawRows.length > 0 && (
        <div className={`${tableWrap} mt-3.5`}>
          <h2>Raw signals</h2>
          <p className={muted}>Each row asks whether the reference and target distributions of that physiological variable agree. Kolmogorov–Smirnov, population stability, Jensen–Shannon, and Wasserstein are the measures.</p>
          <table>
            <thead><tr><th>Signal</th><th>Score</th><th>KS</th><th>PSI</th><th>JS</th><th>Wasserstein</th><th>Status</th></tr></thead>
            <tbody>
              {rawRows.map((metric) => (
                <tr key={metric.feature_name}>
                  <td>{friendlySignal(metric.feature_name)}</td>
                  <td className={scoreTextClass(metric.score, true)}>{percent(metric.score)}</td>
                  <td>{num(metric.ks)}</td>
                  <td>{num(metric.psi)}</td>
                  <td>{num(metric.js_divergence)}</td>
                  <td>{num(metric.wasserstein)}</td>
                  <td><Pill value={metric.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shown && featureView.rows.length > 0 && (
        <div className={`${tableWrap} mt-3.5`}>
          <button type="button" className={`${pipelineToggle} px-0 py-0`} aria-expanded={featuresOpen} onClick={() => setFeaturesOpen((open) => !open)}>
            <span>
              <strong className="font-display text-[26px]">Feature scores</strong>
              <small>{featureView.rows.length} features</small>
            </span>
            <span className={withIcon}>{featuresOpen ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}{featuresOpen ? "Hide" : "Show"}</span>
          </button>
          {featuresOpen && (
            <>
              {featureView.filtered && <p className={muted}>Showing {friendlySignal(form.modality)} features, the modality selected for this check.</p>}
              <table>
                <thead><tr><th>Feature</th><th>Score</th><th>KS</th><th>PSI</th><th>JS</th><th>Wasserstein</th><th>Status</th></tr></thead>
                <tbody>
                  {featureView.rows.map((metric) => (
                    <tr key={metric.feature_name}>
                      <td>{friendlyFeature(metric.feature_name)}</td>
                      <td className={scoreTextClass(metric.score, true)}>{percent(metric.score)}</td>
                      <td>{num(metric.ks)}</td>
                      <td>{num(metric.psi)}</td>
                      <td>{num(metric.js_divergence)}</td>
                      <td>{num(metric.wasserstein)}</td>
                      <td><Pill value={metric.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}
      {shown && (histogram || pca.reference || tsne.reference) && (
      <div className={`${grid} ${cards2} mt-3.5`}>
        {histogram && (
          <article className={card}>
            <h2 className="[overflow-wrap:anywhere]">Distribution of {histogramFeature}</h2>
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
          <article className={card}>
            <h2>{summary.representation_source === "encoder" ? "Learned representation" : "Feature summary of each window"}</h2>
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
        {tsne.reference && (
          <article className={card}>
            <h2>Exploratory embedding</h2>
            <Chart
              height={380}
              data={[
                { x: tsne.reference.map((point) => point[0]), y: tsne.reference.map((point) => point[1]), mode: "markers", name: "Reference windows", marker: { color: "#1d6b64" }, hovertemplate: "Axis 1 %{x:.2f}<br>Axis 2 %{y:.2f}<extra>Reference window</extra>" },
                { x: (tsne.target || []).map((point) => point[0]), y: (tsne.target || []).map((point) => point[1]), mode: "markers", name: "Target windows", marker: { color: "#c4622d", symbol: "triangle-up" }, hovertemplate: "Axis 1 %{x:.2f}<br>Axis 2 %{y:.2f}<extra>Target window</extra>" },
              ]}
              layout={{
                title: { text: "t-SNE of the representation" },
                xaxis: { title: { text: "t-SNE 1" }, zeroline: true, automargin: true },
                yaxis: { title: { text: "t-SNE 2" }, zeroline: true, automargin: true },
                ...chartLabels,
              }}
            />
          </article>
        )}
      </div>
      )}
      <div className={`${tableWrap} mt-3.5`}>
        <h2>Runs for this input</h2>
        {!matchingRuns.length && <p className={empty}>No earlier runs for this reference, pipeline, model, and scenario.</p>}
        {matchingRuns.length > 0 && (
          <table>
            <thead><tr><th>ID</th><th>Windows</th><th>Overall</th><th>Decision</th></tr></thead>
            <tbody>{matchingRuns.map((run) => <tr key={run.id}><td><button className={btnGhost} onClick={() => open(run.id)}>D{run.id}</button></td><td>{run.summary?.n_reference ?? "—"} → {run.summary?.n_target ?? "—"}</td><td className={scoreTextClass(run.risk_score, true)}>{percent(run.risk_score)}</td><td><Pill value={run.risk_label} /></td></tr>)}</tbody>
          </table>
        )}
      </div>
    </Page>
  );
}

const chartLabels = {
  margin: { t: 48, r: 18, b: 88, l: 72 },
  legend: { orientation: "h", yanchor: "top", y: -0.28 },
};

const PART_SCALES = { ks: 1, psi: 0.25, js_divergence: Math.log(2), wasserstein: 1 };

function options(datasets) {
  return datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} {dataset.version}</option>);
}

function percent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Math.round(Number(value) * 100)}%`;
}

function band(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "UNKNOWN";
  if (value < 0.1) return "LOW";
  if (value < 0.2) return "MEDIUM";
  return "HIGH";
}

function closeNumber(left, right) {
  const a = Number(left);
  const b = Number(right);
  return Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) < 1e-6;
}

function matchesInput(run, form) {
  if (!run || run.scenario !== form.scenario) return false;
  if (String(run.reference_dataset_version_id ?? "") !== String(form.reference ?? "")) return false;
  if (form.scenario === "cross_dataset" && String(run.target_dataset_version_id ?? "") !== String(form.target ?? "")) return false;
  if (String(run.pipeline_version_id ?? "") !== String(form.pipeline ?? "")) return false;
  if (String(run.model_version_id ?? "") !== String(form.model ?? "")) return false;
  const perturbation = run.summary?.perturbation || {};
  if (scenarioInfo(form.scenario)?.group.id === "robustness" && !closeNumber(perturbation.severity, form.severity)) return false;
  if (form.scenario === "drop_modality" && String(perturbation.modality || "") !== String(form.modality || "")) return false;
  return true;
}

function rawDiffers(part) {
  if (part.value == null || !Number.isFinite(Number(part.value))) return false;
  return Math.abs(Number(part.value) - Number(part.score)) > 0.0005;
}

function breakdownOf(current) {
  const stored = current?.summary?.breakdown;
  if (stored?.scores) return { overall: stored.overall ?? current.risk_score, scores: stored.scores };
  const summary = current?.summary || {};
  const components = summary.components || {};
  const weights = summary.weights || {};
  const metrics = current?.metrics || [];
  const scores = [];
  const push = (id, score, parts) => {
    if (!Number.isFinite(Number(score))) return;
    const block = { id, score: Number(score), parts: (parts || []).filter(Boolean) };
    if (Number.isFinite(Number(weights[id]))) block.weight = Number(weights[id]);
    scores.push(block);
  };
  push("quality", components.quality, []);
  push("raw", components.raw, alignKs(distributionParts(metrics.filter((metric) => metric.level === "raw")), components.raw));
  push("feature", components.feature, alignKs(distributionParts(metrics.filter((metric) => metric.level === "feature")), components.feature));
  if (summary.representation_source === "encoder") push("latent", components.latent, []);
  const prediction = metrics.find((metric) => metric.level === "prediction");
  push("prediction", components.prediction, prediction ? alignKs(distributionParts([prediction]), components.prediction) : []);
  return { overall: summary.risk_score ?? current?.risk_score, scores };
}

function distributionParts(rows) {
  return Object.entries(PART_SCALES).map(([key, scale]) => {
    const scores = [];
    const raw = [];
    rows.forEach((row) => {
      const value = Number(row[key]);
      const missing = row.status === "HIGH" && (row.ks === null || row.ks === undefined);
      if (!Number.isFinite(value)) {
        if (missing) scores.push(1);
        return;
      }
      raw.push(value);
      scores.push(Math.min(1, Math.max(0, value / scale)));
    });
    if (!scores.length) return null;
    const part = { id: key, score: scores.reduce((sum, value) => sum + value, 0) / scores.length };
    if (raw.length) part.value = raw.reduce((sum, value) => sum + value, 0) / raw.length;
    return part;
  }).filter(Boolean);
}

function alignKs(parts, official) {
  if (!Number.isFinite(Number(official))) return parts;
  const score = Number(official);
  return parts.map((part) => (part.id === "ks" ? { ...part, score, value: score } : part));
}

function featuresForInput(metrics, form) {
  const ranked = (metrics || [])
    .filter((metric) => metric.level === "feature")
    .sort((a, b) => (Number(b.score) || -1) - (Number(a.score) || -1));
  if (form.scenario !== "drop_modality") return { rows: ranked, filtered: false };
  const matched = ranked.filter((metric) => metric.feature_name.startsWith(`${form.modality}__`));
  if (!matched.length) return { rows: ranked, filtered: false };
  return { rows: matched, filtered: true };
}

function centers(edges) {
  const points = [];
  for (let index = 0; index < edges.length - 1; index += 1) points.push((edges[index] + edges[index + 1]) / 2);
  return points;
}
