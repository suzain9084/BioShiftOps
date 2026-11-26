import { Fragment, useEffect, useState } from "react";
import { RotateCcw, Save } from "lucide-react";
import { useParams } from "react-router-dom";
import { api, bytes, num } from "../api";
import { Banner, Chart, Page, Pill } from "../components";
import { METRIC_LABELS, formatDuration, friendlyModel, metricColor } from "../labels";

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

function cellStyle(count, max) {
  const ratio = max > 0 ? count / max : 0;
  return {
    background: `color-mix(in srgb, #1d6b64 ${Math.round(ratio * 100)}%, #f6f1e8)`,
    color: ratio > 0.62 ? "#f4efe6" : "#14211e",
  };
}

function ConfusionMatrix({ matrix, labels }) {
  const size = matrix.length;
  const max = Math.max(1, ...matrix.flat());
  const names = labels.length === size ? labels : matrix.map((_, index) => `Class ${index + 1}`);
  return (
    <div className="matrix-wrap">
      <p className="matrix-caption">Predicted class</p>
      <div className="matrix" style={{ gridTemplateColumns: `96px repeat(${size}, minmax(72px, 1fr))` }}>
        <div className="matrix-corner">Actual</div>
        {names.map((label, index) => <div key={`predicted-${index}`} className="matrix-axis">{label}</div>)}
        {matrix.map((row, rowIndex) => (
          <Fragment key={names[rowIndex]}>
            <div className="matrix-axis">{names[rowIndex]}</div>
            {row.map((count, columnIndex) => (
              <div
                key={`${rowIndex}-${columnIndex}`}
                className="matrix-cell"
                style={cellStyle(Number(count) || 0, max)}
                title={`Actual ${names[rowIndex]}, predicted ${names[columnIndex]}: ${count}`}
              >
                {count}
              </div>
            ))}
          </Fragment>
        ))}
      </div>
      <p className="muted">Each number is how many windows had that actual class and that prediction. Darker cells have more windows.</p>
    </div>
  );
}

export default function ExperimentDetail() {
  const { id } = useParams();
  const [row, setRow] = useState(null);
  const [logs, setLogs] = useState([]);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [modelName, setModelName] = useState("Stress-RF");
  const [version, setVersion] = useState("v1");

  async function load() {
    const [experiment, lines] = await Promise.all([
      api(`/api/experiments/${id}`),
      api(`/api/experiments/${id}/logs`),
    ]);
    setRow(experiment);
    setLogs(lines);
    setModelName(experiment.name);
  }
  useEffect(() => { load().catch((err) => setError(err.message)); }, [id]);
  useEffect(() => {
    if (!row || !["QUEUED", "RUNNING"].includes(row.status)) return undefined;
    const timer = setInterval(() => load().catch(() => {}), 2000);
    return () => clearInterval(timer);
  }, [row]);

  async function register() {
    try {
      await api("/api/models", { method: "POST", body: { experiment_id: Number(id), name: modelName, version, status: "CANDIDATE" } });
      setError("");
      setNote("Model saved to the registry.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function reproduce() {
    try {
      const result = await api(`/api/experiments/${id}/reproduce`, { method: "POST", body: {} });
      const matched = result.config_match ? "The settings matched." : "The settings differed.";
      setNote(`${matched} F1 score changed by ${num(result.absolute_f1_delta)}.`);
    } catch (err) {
      setError(err.message);
    }
  }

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
      <div className="grid stats">
        {SCORE_KEYS.map((key) => (
          <article className="card stat" key={key}>
            <strong style={{ color: metricColor(key, metrics[key]) }}>{num(metrics[key])}</strong>
            <span>{METRIC_LABELS[key]}</span>
          </article>
        ))}
      </div>

      <section className="section-gap">
        <h2>Training</h2>
        <div className="grid stats">
          <article className="card stat">
            <strong>{formatDuration(seconds)}</strong>
            <span>Total training time</span>
          </article>
          <article className="card stat">
            <strong>{bytes(size)}</strong>
            <span>Model size</span>
          </article>
          <article className="card stat">
            <strong>{points.length || "—"}</strong>
            <span>Evaluation folds</span>
          </article>
        </div>
        {points.length > 0 ? (
          <div className="card" style={{ marginTop: 14 }}>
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
          <p className="empty">{["QUEUED", "RUNNING"].includes(row.status) ? "Scores will appear as training finishes." : "No fold scores were recorded for this run."}</p>
        )}
      </section>

      {matrix.length > 0 && (
        <section className="section-gap">
          <h2>Confusion matrix</h2>
          <div className="card">
            <ConfusionMatrix matrix={matrix} labels={labels} />
          </div>
        </section>
      )}

      <div className="card" style={{ marginTop: 14 }}>
        <h2>Save model</h2>
        <p className="muted">Keep this trained model so it can be compared and checked against new recordings.</p>
        <div className="row">
          <label>Name<input value={modelName} onChange={(event) => setModelName(event.target.value)} /></label>
          <label>Version<input value={version} onChange={(event) => setVersion(event.target.value)} /></label>
          <button className="primary with-icon" onClick={register} disabled={row.status !== "COMPLETED"}><Save size={16} aria-hidden="true" />Save</button>
          <button className="ghost with-icon" onClick={reproduce}><RotateCcw size={16} aria-hidden="true" />Run again</button>
        </div>
      </div>
    </Page>
  );
}
