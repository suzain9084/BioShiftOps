import { useEffect, useMemo, useState } from "react";
import { Search, Sparkles } from "lucide-react";
import { api, num } from "../api";
import { Banner, Chart, Loading, Page } from "../components";
import { useToast } from "../toast";
import { friendlyFeature, friendlySignal } from "../labels";
import {
  btnGhost,
  btnPrimary,
  card,
  checks,
  empty,
  featureButton,
  featureButtonActive,
  featureLayout,
  featureList,
  featureStatValue,
  featureStats,
  fieldIcon,
  groupCard,
  groupCardActive,
  groupGrid,
  groupTrack,
  meterClass,
  metricGrid,
  muted,
  pageHead,
  row,
  sectionGap,
  statLabel,
} from "../ui";

const SIGNALS = ["physio.bvp", "physio.eda", "physio.temperature", "physio.acc", "physio.hr", "neuro.eeg"];
const COLORS = ["#1d6b64", "#c4622d", "#1a4f8b", "#8d261c", "#6b4c9a", "#8a5a32"];

const PERTURBATIONS = [
  ["gaussian_noise", "Noise"],
  ["missing_data", "Missing samples"],
  ["drop_modality", "Dropped modality"],
  ["amplitude_scale", "Amplitude scaling"],
  ["resample", "Resampling"],
];

const EMPTY_FORM = {
  name: "physio_standard",
  version: "v1",
  signals: ["physio.bvp", "physio.eda", "physio.temperature", "physio.acc", "physio.hr"],
  duration: 16,
  overlap: 0.5,
  normalization: "zscore",
  filter: "none",
  feature_set: "physio_features_v4",
};

function pipelinePayload(form) {
  return {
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
  };
}

export default function Features() {
  const { confirmHeavy } = useToast();
  const [datasets, setDatasets] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [datasetId, setDatasetId] = useState("");
  const [pipelineId, setPipelineId] = useState("");
  const [overview, setOverview] = useState(null);
  const [detail, setDetail] = useState(null);
  const [correlation, setCorrelation] = useState(null);
  const [importance, setImportance] = useState(null);
  const [benchmark, setBenchmark] = useState(null);
  const [group, setGroup] = useState("");
  const [query, setQuery] = useState("");
  const [feature, setFeature] = useState("");
  const [focusSubject, setFocusSubject] = useState("");
  const [method, setMethod] = useState("pearson");
  const [form, setForm] = useState(EMPTY_FORM);
  const [perturb, setPerturb] = useState({ kind: "gaussian_noise", severity: 0.2, modality: "physio.eda" });
  const [scale, setScale] = useState({ counts: "4,8,12", duration: 12 });
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [listsReady, setListsReady] = useState(false);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [chartsLoading, setChartsLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api("/api/datasets"),
      api("/api/features/pipelines"),
    ])
      .then(([datasetRows, pipelineRows]) => {
        if (cancelled) return;
        setDatasets(datasetRows);
        setPipelines(pipelineRows);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setListsReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, [revision]);

  useEffect(() => {
    if (!datasetId && datasets.length) setDatasetId(String(datasets[0].id));
  }, [datasets, datasetId]);

  useEffect(() => {
    if (!pipelineId && pipelines.length) setPipelineId(String(pipelines[0].id));
  }, [pipelines, pipelineId]);

  useEffect(() => {
    if (!datasetId || !pipelineId || pipelineId === "new") {
      setOverview(null);
      setOverviewLoading(false);
      return undefined;
    }
    let cancelled = false;
    setOverviewLoading(true);
    api(`/api/features/overview?dataset_id=${datasetId}&pipeline_version_id=${pipelineId}`)
      .then((summary) => {
        if (!cancelled) setOverview(summary);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setOverviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, pipelineId, revision]);

  const visible = useMemo(() => {
    const rows = overview?.features || [];
    const needle = query.trim().toLowerCase();
    return rows.filter((item) => {
      if (group && item.group !== group) return false;
      if (!needle) return true;
      return item.name.toLowerCase().includes(needle) || friendlyFeature(item.name).toLowerCase().includes(needle);
    });
  }, [overview, group, query]);

  useEffect(() => {
    if (!visible.length) {
      setFeature("");
      return;
    }
    if (!visible.some((item) => item.name === feature)) setFeature(visible[0].name);
  }, [visible, feature]);

  useEffect(() => {
    if (!datasetId || !pipelineId || pipelineId === "new" || !feature || !overview?.ready) {
      setDetail(null);
      setDetailLoading(false);
      return undefined;
    }
    let cancelled = false;
    setDetailLoading(true);
    const params = new URLSearchParams({
      dataset_id: datasetId,
      pipeline_version_id: pipelineId,
      feature,
    });
    api(`/api/features/distribution?${params}`)
      .then((payload) => {
        if (!cancelled) setDetail(payload);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, pipelineId, feature, overview?.ready, revision]);

  useEffect(() => {
    if (!datasetId || !pipelineId || pipelineId === "new" || !overview?.ready) {
      setCorrelation(null);
      setImportance(null);
      setChartsLoading(false);
      return undefined;
    }
    let cancelled = false;
    setChartsLoading(true);
    const base = `dataset_id=${datasetId}&pipeline_version_id=${pipelineId}`;
    Promise.all([
      api(`/api/features/correlation?${base}&method=${method}&group=${encodeURIComponent(group)}`),
      api(`/api/features/importance?${base}`),
    ])
      .then(([heat, ranked]) => {
        if (cancelled) return;
        setCorrelation(heat);
        setImportance(ranked);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setChartsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, pipelineId, method, group, overview?.ready, revision]);

  const selected = detail?.feature === feature ? detail.stats : visible.find((item) => item.name === feature);
  const selectedPipeline = pipelines.find((row) => String(row.id) === String(pipelineId));
  const maxGroup = Math.max(1, ...(overview?.groups || []).map((item) => item.count));
  const series = (detail?.series || []).filter((item) => !focusSubject || item.subject === focusSubject);
  const creating = !pipelines.length || pipelineId === "new";

  async function ensurePipeline() {
    if (pipelineId && pipelineId !== "new") return pipelineId;
    const created = await api("/api/features/pipelines", { method: "POST", body: pipelinePayload(form) });
    setPipelineId(String(created.id));
    return String(created.id);
  }

  async function extract(event) {
    event.preventDefault();
    if (!(await confirmHeavy())) return;
    setBusy("extract");
    setError("");
    setNote("");
    try {
      const id = await ensurePipeline();
      const report = await api("/api/features/extract", {
        method: "POST",
        body: { dataset_id: Number(datasetId), pipeline_version_id: Number(id) },
      });
      setNote(`Extracted ${report.rows} windows from ${report.subjects} subjects.`);
      setRevision((value) => value + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function reportCache() {
    if (!(await confirmHeavy())) return;
    setBusy("cache");
    setError("");
    try {
      const id = await ensurePipeline();
      const report = await api("/api/features/cache", {
        method: "POST",
        body: { dataset_id: Number(datasetId), pipeline_version_id: Number(id) },
      });
      setNote(`A new extraction took ${Number(report.uncached_seconds).toFixed(1)}s. The saved result took ${Number(report.cached_seconds).toFixed(1)}s.`);
      setRevision((value) => value + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function applyPerturbation() {
    if (!(await confirmHeavy())) return;
    setBusy("perturb");
    setError("");
    try {
      const id = await ensurePipeline();
      const report = await api("/api/features/perturb", {
        method: "POST",
        body: {
          dataset_id: Number(datasetId),
          pipeline_version_id: Number(id),
          kind: perturb.kind,
          severity: Number(perturb.severity),
          modality: perturb.modality,
          feature,
        },
      });
      const compared = report.compared || {};
      const from = compared.baseline_mean == null ? "—" : num(compared.baseline_mean, 4);
      const to = compared.perturbed_mean == null ? "—" : num(compared.perturbed_mean, 4);
      setNote(`${report.kind} on ${report.rows} windows. ${compared.feature || "Feature"} mean moved from ${from} to ${to}. Perturbed tables are not written to the cache.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function runBenchmark() {
    if (!(await confirmHeavy())) return;
    setBusy("benchmark");
    setError("");
    try {
      const counts = scale.counts.split(",").map((item) => Number(item.trim())).filter((item) => Number.isFinite(item));
      const report = await api("/api/features/benchmarks/scalability", {
        method: "POST",
        body: { n_subjects: counts, duration_sec: Number(scale.duration) },
      });
      setBenchmark(report);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <Page kicker="Features" title="Feature explorer" lead="Extract features for a dataset and pipeline, then compare how they vary across windows and subjects.">
      <Banner error={error} note={error ? "" : note} />
      {!listsReady && <Loading label="Loading datasets and pipelines…" />}
      {overviewLoading && <Loading label="Loading features…" />}
      {detailLoading && <Loading label="Loading this feature…" />}
      {chartsLoading && <Loading label="Comparing features…" />}

      <form className={card} onSubmit={extract}>
        <h2>Extract</h2>
        <div className={row}>
          <label>Dataset
            <select value={datasetId} onChange={(event) => setDatasetId(event.target.value)}>
              {!datasets.length && <option value="">No datasets</option>}
              {datasets.map((row) => (
                <option key={row.id} value={row.id}>{row.name} · {row.version}</option>
              ))}
            </select>
          </label>
          <label>Pipeline
            <select value={creating ? "new" : pipelineId} onChange={(event) => setPipelineId(event.target.value)}>
              {pipelines.map((row) => (
                <option key={row.id} value={row.id}>{row.name} {row.version}</option>
              ))}
              <option value="new">New pipeline</option>
            </select>
          </label>
          <button className={btnPrimary} disabled={busy !== "" || !datasetId}><Sparkles size={16} aria-hidden="true" />{busy === "extract" ? "Extracting…" : "Extract features"}</button>
          <button className={btnGhost} type="button" disabled={busy !== "" || !datasetId} onClick={reportCache}>{busy === "cache" ? "Checking…" : "Compare saved results"}</button>
        </div>
        {selectedPipeline && !creating && (
          <p className={muted}>{selectedPipeline.name} · version {selectedPipeline.version}</p>
        )}
        {creating && (
          <>
            <div className={`${row} mt-3`}>
              <label>Name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
              <label>Version<input value={form.version} onChange={(event) => setForm({ ...form, version: event.target.value })} /></label>
              <label>Window seconds<input type="number" value={form.duration} onChange={(event) => setForm({ ...form, duration: event.target.value })} /></label>
              <label>Overlap<input type="number" step="0.05" value={form.overlap} onChange={(event) => setForm({ ...form, overlap: event.target.value })} /></label>
              <label>Feature set<input value={form.feature_set} onChange={(event) => setForm({ ...form, feature_set: event.target.value })} /></label>
            </div>
            <div className={checks}>
              {SIGNALS.map((signal) => (
                <label key={signal}>
                  <input
                    type="checkbox"
                    checked={form.signals.includes(signal)}
                    onChange={() => setForm({
                      ...form,
                      signals: form.signals.includes(signal) ? form.signals.filter((item) => item !== signal) : [...form.signals, signal],
                    })}
                  />
                  {friendlySignal(signal)}
                </label>
              ))}
            </div>
          </>
        )}
      </form>

      {overview?.ready && (
        <>
          <div className={`${featureStats} ${sectionGap}`}>
            <article className={card}><strong className={featureStatValue}>{overview.summary.n_features}</strong><span className={statLabel}>Extracted features</span></article>
            <article className={card}><strong className={featureStatValue}>{overview.summary.n_rows}</strong><span className={statLabel}>Windows</span></article>
            <article className={card}><strong className={featureStatValue}>{overview.summary.n_subjects}</strong><span className={statLabel}>Subjects</span></article>
            <article className={card}><strong className={featureStatValue}>{overview.summary.n_groups}</strong><span className={statLabel}>Feature groups</span></article>
            <article className={card}><strong className={featureStatValue}>{overview.summary.dataset_version || "—"}</strong><span className={statLabel}>Dataset version</span></article>
            <article className={card}><strong className={featureStatValue}>{overview.summary.feature_set}</strong><span className={statLabel}>Feature set</span></article>
          </div>

          <section className={sectionGap}>
            <h2>Feature groups</h2>
            <div className={groupGrid}>
              {overview.groups.filter((item) => ["bvp", "acc", "eda", "temp"].includes(item.id) || item.count > 0).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={group === item.id ? groupCardActive : groupCard}
                  onClick={() => setGroup(group === item.id ? "" : item.id)}
                >
                  <span>{item.label}</span>
                  <strong>{item.count}</strong>
                  <small className={muted}>{item.title}</small>
                  <div className={groupTrack}><div className={`h-full bg-teal ${meterClass((item.count / maxGroup) * 100)}`} /></div>
                </button>
              ))}
            </div>
          </section>

          <section className={sectionGap}>
            <h2>Feature explorer</h2>
            <div className={featureLayout}>
              <div className={card}>
                <label>Search
                  <span className={fieldIcon}>
                    <Search size={16} aria-hidden="true" />
                    <input value={query} placeholder="Heart rate, mean, blood volume…" onChange={(event) => setQuery(event.target.value)} />
                  </span>
                </label>
                <p className={muted}>{visible.length} feature{visible.length === 1 ? "" : "s"}</p>
                <div className={featureList}>
                  {visible.map((item) => (
                    <button key={item.name} type="button" className={item.name === feature ? featureButtonActive : featureButton} onClick={() => setFeature(item.name)}>
                      <span>{friendlyFeature(item.name)}</span>
                    </button>
                  ))}
                  {!visible.length && <p className={empty}>No features match this search.</p>}
                </div>
              </div>
              <div className={card}>
                <h3>{feature ? friendlyFeature(feature) : "Select a feature"}</h3>
                {selected ? (
                  <div className={metricGrid}>
                    <div><span>Mean</span><strong>{num(selected.mean, 4)}</strong></div>
                    <div><span>Standard deviation</span><strong>{num(selected.std, 4)}</strong></div>
                    <div><span>Minimum</span><strong>{num(selected.min, 4)}</strong></div>
                    <div><span>Maximum</span><strong>{num(selected.max, 4)}</strong></div>
                    <div><span>Median</span><strong>{num(selected.median, 4)}</strong></div>
                    <div><span>Missing values</span><strong>{selected.missing ?? 0}</strong></div>
                  </div>
                ) : <p className={empty}>Choose a feature to see its statistics.</p>}
              </div>
            </div>
          </section>

          <section className={sectionGap}>
            <h2>Distribution</h2>
            <p className={muted}>How often values of the selected feature occur across extracted windows.</p>
            {detail?.histogram?.counts?.length ? (
              <div className={card}>
                <Chart
                  data={[{ type: "bar", x: detail.histogram.centers, y: detail.histogram.counts, marker: { color: "#1d6b64" }, name: "Windows" }]}
                  layout={{ bargap: 0.08, xaxis: { title: "Feature values" }, yaxis: { title: "Number of windows" } }}
                />
              </div>
            ) : <p className={empty}>This feature has no finite values to plot.</p>}
          </section>

          <section className={sectionGap}>
            <h2>Subject comparison</h2>
            <p className={muted}>Each box shows the median, interquartile range, whiskers, and outliers for one subject.</p>
            {detail?.boxes?.length ? (
              <div className={card}>
                <Chart
                  data={detail.boxes.map((box, index) => ({
                    type: "box",
                    name: box.subject,
                    y: box.values,
                    boxpoints: "outliers",
                    marker: { color: COLORS[index % COLORS.length] },
                  }))}
                  layout={{ showlegend: false, xaxis: { title: "Subject" }, yaxis: { title: friendlyFeature(feature) } }}
                />
              </div>
            ) : <p className={empty}>Subject boxes appear after a feature is selected.</p>}
          </section>

          <section className={sectionGap}>
            <div className={pageHead}>
              <h2>Correlation</h2>
              <label>Method
                <select value={method} onChange={(event) => setMethod(event.target.value)}>
                  <option value="pearson">Pearson</option>
                  <option value="spearman">Spearman</option>
                </select>
              </label>
            </div>
            <p className={muted}>Color shows correlation strength. The selected feature group limits the heatmap.</p>
            {correlation?.matrix?.length ? (
              <div className={card}>
                <Chart
                  height={460}
                  data={[{
                    type: "heatmap",
                    z: correlation.matrix,
                    x: correlation.features.map((name) => friendlyFeature(name)),
                    y: correlation.features.map((name) => friendlyFeature(name)),
                    colorscale: [[0, "#8d261c"], [0.5, "#fffdf8"], [1, "#1d6b64"]],
                    zmin: -1,
                    zmax: 1,
                    hovertemplate: "%{y} vs %{x}: %{z:.2f}<extra></extra>",
                  }]}
                  layout={{ margin: { t: 24, r: 16, b: 130, l: 150 }, xaxis: { tickangle: -35 }, yaxis: { autorange: "reversed" } }}
                />
              </div>
            ) : <p className={empty}>{correlation?.message || "Correlation appears when at least two features vary."}</p>}
          </section>

          <section className={sectionGap}>
            <div className={pageHead}>
              <h2>Temporal variation</h2>
              <label>Subject
                <select value={focusSubject} onChange={(event) => setFocusSubject(event.target.value)}>
                  <option value="">All subjects</option>
                  {(detail?.series || []).map((item) => <option key={item.subject} value={item.subject}>{item.subject}</option>)}
                </select>
              </label>
            </div>
            {series.length ? (
              <div className={card}>
                <Chart
                  data={series.map((item, index) => ({
                    type: "scatter",
                    mode: "lines",
                    name: item.subject,
                    x: item.x,
                    y: item.y,
                    line: { color: COLORS[index % COLORS.length], width: 2 },
                  }))}
                  layout={{ xaxis: { title: "Window" }, yaxis: { title: friendlyFeature(feature) } }}
                />
              </div>
            ) : <p className={empty}>No window sequence is available for this feature.</p>}
          </section>

          {importance?.available && (
            <section className={sectionGap}>
              <h2>Feature importance</h2>
              <p className={muted}>How much each feature contributed to the trained model.</p>
              <div className={card}>
                <Chart
                  height={Math.max(280, importance.scores.length * 28)}
                  data={[{
                    type: "bar",
                    orientation: "h",
                    y: importance.scores.map((item) => friendlyFeature(item.feature)),
                    x: importance.scores.map((item) => item.importance),
                    marker: { color: "#c4622d" },
                    hovertemplate: "%{y}: %{x:.4f}<extra></extra>",
                  }]}
                  layout={{ margin: { t: 16, r: 16, b: 48, l: 210 }, yaxis: { autorange: "reversed", title: "" }, xaxis: { title: "Contribution" } }}
                />
              </div>
            </section>
          )}
        </>
      )}

      {!overviewLoading && !overview?.ready && datasetId && pipelineId && pipelineId !== "new" && (
        <p className={empty}>Extract features for this dataset and pipeline to open the explorer.</p>
      )}
      
    </Page>
  );
}
