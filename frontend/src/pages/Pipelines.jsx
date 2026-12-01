import { useEffect, useState } from "react";
import { Activity, AudioLines, ChevronDown, ChevronUp, Layers, Save, Scale, Settings2, Sparkles, Timer } from "lucide-react";
import { api } from "../api";
import { Banner, Loading, Page } from "../components";
import { describeNormalization, friendlySignal, humanize } from "../labels";
import { btnPrimary, card, checks, empty, muted, pipelineCard, pipelineList, pipelineSteps, pipelineToggle, row, sectionGap, withIcon } from "../ui";

const SIGNALS = ["physio.bvp", "physio.eda", "physio.temperature", "physio.acc", "physio.hr", "neuro.eeg"];

export default function Pipelines() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [form, setForm] = useState({
    name: "physio_standard",
    version: "v1",
    signals: ["physio.bvp", "physio.eda", "physio.temperature", "physio.acc", "physio.hr"],
    duration: 16,
    overlap: 0.5,
    normalization: "zscore",
    filter: "none",
    feature_set: "physio_features_v4",
  });

  async function load() {
    try { setRows(await api("/api/pipelines")); setError(""); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api("/api/pipelines", {
        method: "POST",
        body: {
          name: form.name,
          version: form.version,
          config: {
            pipeline_name: form.name,
            window: { duration_seconds: Number(form.duration), overlap: Number(form.overlap) },
            normalization: { method: form.normalization },
            filter: { method: form.filter, window_samples: 5 },
            signals: form.signals,
            feature_set: form.feature_set,
          },
        },
      });
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Page kicker="Processing" title="Pipelines" lead="A pipeline decides the window, the overlap, and how each signal is prepared before features are extracted.">
      <Banner error={error} />
      <form className={card} onSubmit={submit}>
        <h2>New pipeline</h2>
        <div className={row}>
          <label>Name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
          <label>Version<input value={form.version} onChange={(event) => setForm({ ...form, version: event.target.value })} /></label>
          <label>Window seconds<input type="number" value={form.duration} onChange={(event) => setForm({ ...form, duration: event.target.value })} /></label>
          <label>Overlap<input type="number" step="0.05" value={form.overlap} onChange={(event) => setForm({ ...form, overlap: event.target.value })} /></label>
          <label>Normalization
            <select value={form.normalization} onChange={(event) => setForm({ ...form, normalization: event.target.value })}>
              <option value="zscore">Z-score</option>
              <option value="none">None</option>
            </select>
          </label>
          <label>Filter
            <select value={form.filter} onChange={(event) => setForm({ ...form, filter: event.target.value })}>
              <option value="none">None</option>
              <option value="moving_average">Moving average</option>
            </select>
          </label>
          <label>Feature set<input value={form.feature_set} onChange={(event) => setForm({ ...form, feature_set: event.target.value })} /></label>
        </div>
        <div className={checks}>
          {SIGNALS.map((signal) => (
            <label key={signal}>
              <input type="checkbox" checked={form.signals.includes(signal)} onChange={() => setForm({ ...form, signals: form.signals.includes(signal) ? form.signals.filter((item) => item !== signal) : [...form.signals, signal] })} />
              {friendlySignal(signal)}
            </label>
          ))}
        </div>
        <button className={`${btnPrimary} mt-2.5`} disabled={saving}><Save size={16} aria-hidden="true" />{saving ? "Saving…" : "Save pipeline"}</button>
      </form>
      <section className={sectionGap}>
        <h2>Saved pipelines</h2>
        <p className={muted}>Open a pipeline to see every step used when features are extracted.</p>
        {loading && <Loading label="Loading pipelines…" />}
        {!loading && !rows.length && <p className={empty}>No pipelines saved yet.</p>}
        <div className={pipelineList}>
          {rows.map((row) => {
            const open = openId === row.id;
            const config = row.config || {};
            return (
              <article className={pipelineCard} key={row.id}>
                <button type="button" className={pipelineToggle} onClick={() => setOpenId(open ? null : row.id)}>
                  <span>
                    <strong>{row.name}</strong>
                    <small>Version {row.version}</small>
                  </span>
                  <span className={withIcon}>{open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}{open ? "Hide steps" : "View steps"}</span>
                </button>
                {open && <PipelineSteps config={config} />}
              </article>
            );
          })}
        </div>
      </section>
    </Page>
  );
}

function PipelineSteps({ config }) {
  const windowing = config.window || {};
  const duration = Number(windowing.duration_seconds);
  const overlap = Number(windowing.overlap);
  const filter = config.filter || {};
  const filterLabel = !filter.method || filter.method === "none"
    ? "None"
    : filter.method === "moving_average"
      ? `Moving average, ${filter.window_samples || 5} samples`
      : humanize(filter.method);
  const steps = [
    [Scale, "Data normalization", describeNormalization(typeof config.normalization === "object" ? config.normalization?.method : config.normalization)],
    [Timer, "Window size", Number.isFinite(duration) ? `${duration} seconds` : "Not set"],
    [Layers, "Window overlap", Number.isFinite(overlap) ? `${Math.round(overlap * 100)}%` : "Not set"],
    [AudioLines, "Filtering", filterLabel],
    [Sparkles, "Feature extraction", config.feature_set ? humanize(String(config.feature_set)) : "Not set"],
    [Activity, "Signals", (config.signals || []).map((signal) => friendlySignal(signal)).join(", ") || "Not set"],
  ];
  const known = new Set(["pipeline_name", "window", "normalization", "filter", "signals", "feature_set"]);
  Object.entries(config).forEach(([key, value]) => {
    if (known.has(key) || value == null || typeof value === "object") return;
    steps.push([Settings2, humanize(key), String(value)]);
  });
  return (
    <ol className={pipelineSteps}>
      {steps.map(([Icon, label, value]) => (
        <li key={label}>
          <span><Icon size={16} aria-hidden="true" />{label}</span>
          <strong>{value}</strong>
        </li>
      ))}
    </ol>
  );
}
