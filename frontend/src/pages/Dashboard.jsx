import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, ArrowRight, Box, Database, FlaskConical, Plus, Users, Workflow } from "lucide-react";
import { api, num } from "../api";
import { useAuth } from "../auth";
import { Banner, Page, Pill } from "../components";
import { friendlyModel, metricColor } from "../labels";

const STEPS = [
  { href: "/datasets", icon: Database, title: "Bring in a dataset", text: "Choose a Drive folder and synchronize the recordings." },
  { href: "/signals", icon: Activity, title: "Review the signals", text: "Check that the traces look right before you go further." },
  { href: "/pipelines", icon: Workflow, title: "Set the pipeline", text: "Choose the window, overlap, and how values are scaled." },
  { href: "/experiments", icon: FlaskConical, title: "Train a model", text: "Run a subject-independent experiment and read the scores." },
];

export default function Dashboard() {
  const { user } = useAuth();
  const [summary, setSummary] = useState(null);
  const [datasets, setDatasets] = useState([]);
  const [experiments, setExperiments] = useState([]);
  const [models, setModels] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancel = false;
    async function load() {
      const [platformResult, catalogResult, datasetRows, experimentRows, modelRows] = await Promise.all([
        api("/api/dashboard").catch((err) => err),
        api("/api/datasets/dashboard").catch((err) => err),
        api("/api/datasets").catch(() => []),
        api("/api/experiments").catch(() => []),
        api("/api/models").catch(() => []),
      ]);
      if (cancel) return;
      const platform = platformResult instanceof Error ? {} : platformResult;
      const catalog = catalogResult instanceof Error ? null : catalogResult;
      if (catalogResult instanceof Error && platformResult instanceof Error && !datasetRows.length) {
        setError(catalogResult.message || platformResult.message);
      } else {
        setError("");
      }
      setSummary({
        ...platform,
        ...(catalog
          ? {
              datasets: catalog.datasets,
              processed_subjects: catalog.processed_subjects,
              recent_audits: catalog.recent_audits || [],
            }
          : {}),
      });
      setDatasets(Array.isArray(datasetRows) ? datasetRows : []);
      setExperiments(Array.isArray(experimentRows) ? experimentRows : []);
      setModels(Array.isArray(modelRows) ? modelRows : []);
    }
    load();
    return () => { cancel = true; };
  }, []);

  const first = String(user?.name || "").trim().split(/\s+/)[0];
  const experimentCounts = summary?.experiments_by_status || {};
  const datasetCount = summary?.datasets ?? datasets.length;
  const subjectCount = summary?.processed_subjects ?? datasets.reduce((sum, row) => sum + Number(row.subjects_discovered || 0), 0);
  const experimentCount = summary?.experiments ?? experiments.length;
  const modelCount = summary?.models ?? models.length;
  const completed = experimentCounts.COMPLETED || experiments.filter((row) => row.status === "COMPLETED").length;
  const failed = experimentCounts.FAILED || experiments.filter((row) => row.status === "FAILED").length;
  const validated = summary?.validated ?? models.filter((row) => String(row.status || "").includes("VALIDATED")).length;
  const recentExperiments = [...experiments].sort((a, b) => Number(b.id) - Number(a.id)).slice(0, 4);
  const recentDatasets = [...datasets].slice(0, 4);
  const activity = (summary?.recent_audits || []).slice(0, 6);

  return (
    <Page
      title={first ? `Welcome, ${first}` : "Welcome"}
      lead="Start with a recording, shape it into features, then see how a model holds up on people it has not trained on."
      action={<Link className="primary with-icon" to="/datasets"><Plus size={16} aria-hidden="true" />Register a dataset</Link>}
    >
      <Banner error={error} />

      <div className="home-stats">
        <Stat icon={Database} value={datasetCount} label="Datasets" detail={datasetCount ? "Registered for this account" : "None registered yet"} />
        <Stat icon={Users} value={subjectCount} label="Subjects" detail="Recordings downloaded and ready" />
        <Stat icon={FlaskConical} value={experimentCount} label="Experiments" detail={`${completed} finished · ${failed} failed`} />
        <Stat icon={Box} value={modelCount} label="Models" detail={`${validated} marked validated`} />
      </div>

      <section className="section-gap">
        <h2>Start here</h2>
        <div className="home-steps">
          {STEPS.map((step, index) => {
            const Icon = step.icon;
            return (
              <Link key={step.href} className="home-step" to={step.href}>
                <span className="home-step-index">{index + 1}</span>
                <Icon size={18} aria-hidden="true" />
                <strong>{step.title}</strong>
                <span>{step.text}</span>
                <em>Open <ArrowRight size={14} aria-hidden="true" /></em>
              </Link>
            );
          })}
        </div>
      </section>

      <div className="home-split">
        <section className="card">
          <div className="home-card-head">
            <h2>Recent datasets</h2>
            <Link to="/datasets">View all</Link>
          </div>
          {recentDatasets.length ? recentDatasets.map((dataset) => (
            <Link className="home-row" key={dataset.id} to={`/datasets/${dataset.id}`}>
              <span>
                <strong>{dataset.name}</strong>
                <small>Version {dataset.version} · {dataset.subjects_discovered ?? 0} subjects</small>
              </span>
              <Pill value={dataset.status} />
            </Link>
          )) : <p className="muted">Your first dataset will show up here after you register one.</p>}
        </section>

        <section className="card">
          <div className="home-card-head">
            <h2>Recent experiments</h2>
            <Link to="/experiments">View all</Link>
          </div>
          {recentExperiments.length ? recentExperiments.map((experiment) => (
            <Link className="home-row" key={experiment.id} to={`/experiments/${experiment.id}`}>
              <span>
                <strong>{experiment.name}</strong>
                <small>{friendlyModel(experiment.model_type)}</small>
              </span>
              <span className="home-score" style={{ color: metricColor("f1_macro", experiment.f1_macro) }}>{num(experiment.f1_macro)}</span>
              <Pill value={experiment.status} />
            </Link>
          )) : <p className="muted">Training results will appear here after the first experiment.</p>}
        </section>
      </div>

      <section className="card section-gap">
        <div className="home-card-head">
          <h2>Recent activity</h2>
          <Link to="/audit">Full record</Link>
        </div>
        {activity.length ? (
          <ol className="timeline">
            {activity.map((event) => (
              <li key={event.id}>
                <span className={`timeline-dot ${tone(event.action)}`} />
                <div>
                  <strong>{actionLabel(event.action)}</strong>
                  <small>{entityLabel(event)}{event.created_at ? ` · ${when(event.created_at)}` : ""}</small>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">Nothing has been recorded yet. Register a dataset to start the history.</p>
        )}
        {summary?.drift_runs > 0 && (
          <p className="home-note">
            {summary.drift_runs} shift {summary.drift_runs === 1 ? "check" : "checks"}
            {summary.high_drift ? `, ${summary.high_drift} needing another look` : ""}. <Link to="/drift">Review drift</Link>
          </p>
        )}
      </section>
    </Page>
  );
}

function Stat({ icon: Icon, value, label, detail }) {
  return (
    <article className="home-stat">
      <span className="home-icon"><Icon size={18} aria-hidden="true" /></span>
      <strong>{value ?? "—"}</strong>
      <span>{label}</span>
      <small>{detail}</small>
    </article>
  );
}

function actionLabel(action) {
  const known = {
    DATA_VALIDATED: "Quality scored",
    INTEGRITY_VERIFIED: "Files checked",
    INTEGRITY_MISMATCH: "Files changed",
    EXPERIMENT_STARTED: "Training started",
    EXPERIMENT_COMPLETED: "Training finished",
    EXPERIMENT_FAILED: "Training failed",
  };
  if (known[action]) return known[action];
  const text = String(action || "Update").replaceAll("_", " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function entityLabel(event) {
  const kind = String(event.entity_type || "item").replaceAll("_", " ");
  return `${kind.charAt(0).toUpperCase()}${kind.slice(1)} ${event.entity_id ?? ""}`.trim();
}

function tone(action) {
  const text = String(action || "").toUpperCase();
  if (/FAIL|MISMATCH|ERROR/.test(text)) return "bad";
  if (/WARN/.test(text)) return "warn";
  return "good";
}

function when(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}
