import { Fragment, useEffect, useState } from "react";
import { RotateCcw, Save } from "lucide-react";
import { useParams } from "react-router-dom";
import { api, bytes, num } from "../api";
import { Banner, Chart, Loading, Page, Pill } from "../components";
import { useToast } from "../toast";
import { METRIC_LABELS, formatDuration, friendlyModel } from "../labels";
import {
  btnGhost,
  btnPrimary,
  card,
  empty,
  grid,
  matrixAxis,
  matrixCaption,
  matrixCell,
  matrixCellClass,
  matrixGridClass,
  matrixWrap,
  metricTextClass,
  muted,
  row,
  sectionGap,
  statLabel,
  statValue,
  stats,
} from "../ui";

const SCORE_KEYS = ["f1_macro", "precision_macro", "recall_macro", "roc_auc", "average_precision", "balanced_accuracy", "brier"];

function trainingPoints(row, logs) {
  const folds = Array.isArray(row.summary?.folds) ? row.summary.folds : [];
  const fromFolds = folds
    .map((fold, index) => ({
      step: Number.isFinite(Number(fold.split_index)) ? Number(fold.split_index) + 1 : index + 1,
      f1: fold.f1_macro,
      precision: fold.precision_macro,
      recall: fold.recall_macro,
    }))
    .filter((point) => [point.f1, point.precision, point.recall].some((value) => value != null));
  if (fromFolds.length) return fromFolds;
  const pattern = /Fold\s+(\d+):\s*F1\s+([0-9.]+),\s*precision\s+([0-9.]+),\s*recall\s+([0-9.]+)/i;
  return (logs || []).flatMap((line) => {
    const match = String(line.message || "").match(pattern);
    if (!match) return [];
    return [{ step: Number(match[1]), f1: Number(match[2]), precision: Number(match[3]), recall: Number(match[4]) }];
  });
}

function trainingSeconds(row) {
  const fit = row.summary?.metrics?.fit_seconds;
  if (fit != null && Number.isFinite(Number(fit))) return Number(fit);
  if (row.started_at && row.finished_at) {
    const delta = (new Date(row.finished_at).getTime() - new Date(row.started_at).getTime()) / 1000;
    if (Number.isFinite(delta) && delta >= 0) return delta;
  }
  return null;
}

function ConfusionMatrix({ matrix, labels }) {
  const size = matrix.length;
  const max = Math.max(1, ...matrix.flat());
  const names = labels.length === size ? labels : matrix.map((_, index) => `Class ${index + 1}`);
  return (
    <div className={matrixWrap}>
      <p className={matrixCaption}>Predicted class</p>
      <div className={matrixGridClass(size)}>
        <div className={matrixAxis}>Actual</div>
        {names.map((label, index) => <div key={`predicted-${index}`} className={matrixAxis}>{label}</div>)}
        {matrix.map((row, rowIndex) => (
          <Fragment key={names[rowIndex]}>
            <div className={matrixAxis}>{names[rowIndex]}</div>
            {row.map((count, columnIndex) => (
              <div
                key={`${rowIndex}-${columnIndex}`}
                className={`${matrixCell} ${matrixCellClass(Number(count) || 0, max)}`}
                title={`Actual ${names[rowIndex]}, predicted ${names[columnIndex]}: ${count}`}
              >
                {count}
              </div>
            ))}
          </Fragment>
        ))}
      </div>
      <p className={muted}>Each number is how many windows had that actual class and that prediction. Darker cells have more windows.</p>
    </div>
  );
}

export default function ExperimentDetail() {
  const { confirmHeavy } = useToast();
  const { id } = useParams();
  const [row, setRow] = useState(null);
  const [logs, setLogs] = useState([]);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [modelName, setModelName] = useState("Stress-RF");
  const [version, setVersion] = useState("v1");
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");

  async function load() {
    try {
      const [experiment, lines] = await Promise.all([
        api(`/api/experiments/${id}`),
        api(`/api/experiments/${id}/logs`),
      ]);
      setRow(experiment);
      setLogs(lines);
      setModelName(experiment.name);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    setRow(null);
    setLoading(true);
    load().catch((err) => setError(err.message));
  }, [id]);
  useEffect(() => {
    if (!row || !["QUEUED", "RUNNING"].includes(row.status)) return undefined;
    const timer = setInterval(() => load().catch(() => {}), 2000);
    return () => clearInterval(timer);
  }, [row]);

  async function register() {
    setWorking("Saving the model…");
    try {
      await api("/api/models", { method: "POST", body: { experiment_id: Number(id), name: modelName, version, status: "CANDIDATE" } });
      setError("");
      setNote("Model saved to the registry.");
    } catch (err) {
      setError(err.message);
    } finally {
      setWorking("");
    }
  }

  async function reproduce() {
    if (!(await confirmHeavy())) return;
    setWorking("Repeating the experiment…");
    try {
      const result = await api(`/api/experiments/${id}/reproduce`, { method: "POST", body: {} });
      const matched = result.config_match ? "The settings matched." : "The settings differed.";
      setNote(`${matched} F1 score changed by ${num(result.absolute_f1_delta)}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setWorking("");
    }
  }

  if (loading && !row) return <Page title="Experiment"><Banner error={error} /><Loading label="Loading experiment…" /></Page>;
  if (!row) return <Page title="Experiment"><Banner error={error} /></Page>;
  const metrics = row.summary?.metrics || {};
  const matrix = row.summary?.confusion_matrix || [];
  const labels = (row.summary?.labels || []).map((label) => String(label));
  const points = trainingPoints(row, logs);
  const seconds = trainingSeconds(row);
  const size = row.summary?.model_size_bytes;
  const failure = row.status === "FAILED" ? row.error_message : "";

  return (
    <Page kicker="Experiment" title={row.name} lead={`${friendlyModel(row.model_type)} · ${row.dataset_version || "Recorded dataset"}`} action={<Pill value={row.status} />}>
      <Banner error={error || failure} note={note} />
      {working && <Loading label={working} />}
      <div className={`${grid} ${stats}`}>
        {SCORE_KEYS.map((key) => (
          <article className={card} key={key}>
            <strong className={`${statValue} ${metricTextClass(key, metrics[key])}`}>{num(metrics[key])}</strong>
            <span className={statLabel}>{METRIC_LABELS[key]}</span>
          </article>
        ))}
      </div>

      <section className={sectionGap}>
        <h2>Training</h2>
        <div className={`${grid} ${stats}`}>
          <article className={card}>
            <strong className={statValue}>{formatDuration(seconds)}</strong>
            <span className={statLabel}>Total training time</span>
          </article>
          <article className={card}>
            <strong className={statValue}>{bytes(size)}</strong>
            <span className={statLabel}>Model size</span>
          </article>
          <article className={card}>
            <strong className={statValue}>{points.length || "—"}</strong>
            <span className={statLabel}>Evaluation folds</span>
          </article>
        </div>
        {points.length > 0 ? (
          <div className={`${card} mt-3.5`}>
            <Chart
              data={[
                { type: "scatter", mode: "lines+markers", name: "F1 score", x: points.map((point) => `Fold ${point.step}`), y: points.map((point) => point.f1), line: { color: "#1d6b64", width: 2 } },
                { type: "scatter", mode: "lines+markers", name: "Precision", x: points.map((point) => `Fold ${point.step}`), y: points.map((point) => point.precision), line: { color: "#c4622d", width: 2 } },
                { type: "scatter", mode: "lines+markers", name: "Recall", x: points.map((point) => `Fold ${point.step}`), y: points.map((point) => point.recall), line: { color: "#1a4f8b", width: 2 } },
              ]}
              layout={{
                margin: { t: 16, r: 16, b: 48, l: 48 },
                xaxis: { title: "Evaluation fold" },
                yaxis: { title: "Score", range: [0, 1] },
              }}
            />
          </div>
        ) : (
          <p className={empty}>{["QUEUED", "RUNNING"].includes(row.status) ? "Scores will appear as training finishes." : "No fold scores were recorded for this run."}</p>
        )}
      </section>

      {matrix.length > 0 && (
        <section className={sectionGap}>
          <h2>Confusion matrix</h2>
          <div className={card}>
            <ConfusionMatrix matrix={matrix} labels={labels} />
          </div>
        </section>
      )}

      <div className={`${card} mt-3.5`}>
        <h2>Save model</h2>
        <p className={muted}>Keep this trained model so it can be compared and checked against new recordings.</p>
        <div className={row}>
          <label>Name<input value={modelName} onChange={(event) => setModelName(event.target.value)} /></label>
          <label>Version<input value={version} onChange={(event) => setVersion(event.target.value)} /></label>
          <button className={btnPrimary} style={{ marginTop: "10px" }} onClick={register} disabled={row.status !== "COMPLETED"}><Save size={16} aria-hidden="true" />Save</button>
          <button className={btnGhost} style={{ marginTop: "10px", marginLeft: "10px" }} onClick={reproduce}><RotateCcw size={16} aria-hidden="true" />Run again</button>
        </div>
      </div>
    </Page>
  );
}
