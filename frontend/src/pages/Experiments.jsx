import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { Link } from "react-router-dom";
import { api, num } from "../api";
import { Banner, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import { SPLIT_LABELS, friendlyModel } from "../labels";
import { btnPrimary, card, homeCardHead, homeRow, homeScore, metricTextClass, muted, row, sectionGap } from "../ui";

export default function Experiments() {
  const { confirmHeavy } = useToast();
  const [rows, setRows] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [form, setForm] = useState({
    name: "Stress-RF",
    dataset_id: "",
    pipeline_version_id: "",
    model_type: "random_forest",
    split_strategy: "group_kfold",
    n_splits: 4,
    seed: 42,
  });

  async function load() {
    const failures = [];
    const [experiments, sets, pipes] = await Promise.all([
      api("/api/experiments").catch((err) => { failures.push(err.message); return []; }),
      api("/api/datasets").catch((err) => { failures.push(err.message); return []; }),
      api("/api/features/pipelines").catch((err) => { failures.push(err.message); return []; }),
    ]);
    const datasetRows = Array.isArray(sets) ? sets : [];
    const pipelineRows = Array.isArray(pipes) ? pipes : [];
    setRows(Array.isArray(experiments) ? experiments : []);
    setDatasets(datasetRows);
    setPipelines(pipelineRows);
    setError(failures.join(" "));
    setLoading(false);
    setForm((current) => ({
      ...current,
      dataset_id: current.dataset_id || String(datasetRows[0]?.id || ""),
      pipeline_version_id: current.pipeline_version_id || String(pipelineRows[0]?.id || ""),
    }));
  }
  useEffect(() => { load().catch((err) => setError(err.message)); }, []);
  useEffect(() => {
    if (!rows.some((row) => row.status === "QUEUED" || row.status === "RUNNING")) return undefined;
    const timer = setInterval(() => load().catch(() => {}), 2000);
    return () => clearInterval(timer);
  }, [rows]);

  async function submit(event) {
    event.preventDefault();
    if (!(await confirmHeavy())) return;
    setStarting(true);
    try {
      const folds = Math.min(50, Math.max(2, Number(form.n_splits) || 4));
      await api("/api/experiments?sync=false", { method: "POST", body: { ...form, dataset_id: Number(form.dataset_id), pipeline_version_id: Number(form.pipeline_version_id), n_splits: folds, seed: Number(form.seed) } });
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setStarting(false);
    }
  }

  return (
    <Page kicker="Training" title="Experiments" lead="Train a model on one dataset and pipeline. People stay wholly in training or wholly in testing.">
      <Banner error={error} />
      <form className={card} onSubmit={submit}>
        <h2>New experiment</h2>
        <div className={row}>
          <label>Name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
          <label>Dataset
            <select value={form.dataset_id} onChange={(event) => setForm({ ...form, dataset_id: event.target.value })}>
              {!datasets.length && <option value="">No datasets</option>}
              {datasets.map((dataset) => (
                <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.version}</option>
              ))}
            </select>
          </label>
          <label>Pipeline
            <select value={form.pipeline_version_id} onChange={(event) => setForm({ ...form, pipeline_version_id: event.target.value })}>
              {!pipelines.length && <option value="">No pipelines</option>}
              {pipelines.map((pipeline) => <option key={pipeline.id} value={pipeline.id}>{pipeline.name} {pipeline.version}</option>)}
            </select>
          </label>
          <label>Model
            <select value={form.model_type} onChange={(event) => setForm({ ...form, model_type: event.target.value })}>
              <option value="logistic_regression">Logistic regression</option>
              <option value="random_forest">Random forest</option>
              <option value="compact_nn">Compact neural net</option>
              <option value="torch_mlp">PyTorch MLP</option>
            </select>
          </label>
          <label>Evaluation
            <select value={form.split_strategy} onChange={(event) => setForm({ ...form, split_strategy: event.target.value })}>
              <option value="group_kfold">{SPLIT_LABELS.group_kfold}</option>
              <option value="group_shuffle_split">{SPLIT_LABELS.group_shuffle_split}</option>
              <option value="leave_one_subject_out">{SPLIT_LABELS.leave_one_subject_out}</option>
            </select>
          </label>
          {form.split_strategy === "group_kfold" && (
            <label>Evaluation folds
              <input
                type="number"
                min={2}
                max={50}
                required
                value={form.n_splits}
                onChange={(event) => setForm({ ...form, n_splits: event.target.value })}
              />
            </label>
          )}
          <label>Seed<input type="number" value={form.seed} onChange={(event) => setForm({ ...form, seed: event.target.value })} /></label>
        </div>
        <button className={`${btnPrimary} mt-2.5`} disabled={starting}><Play size={16} aria-hidden="true" />{starting ? "Starting…" : "Run experiment"}</button>
      </form>
      <section className={`${card} ${sectionGap}`}>
        <div className={homeCardHead}><h2>Runs</h2></div>
        {loading && <Loading label="Loading experiments…" />}
        {!loading && rows.map((row) => (
          <Link className={homeRow} key={row.id} to={`/experiments/${row.id}`}>
            <span>
              <strong>{row.name}</strong>
              <small>{friendlyModel(row.model_type)}</small>
            </span>
            <span className={`${homeScore} ${metricTextClass("f1_macro", row.f1_macro)}`}>{num(row.f1_macro)}</span>
            <Pill value={row.status} />
          </Link>
        ))}
        {!loading && !rows.length && <p className={muted}>No experiments yet. Start one with the form above.</p>}
      </section>
    </Page>
  );
}
