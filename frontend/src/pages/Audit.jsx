import { useEffect, useState } from "react";
import { api } from "../api";
import { Banner, Loading, Page } from "../components";
import { card, muted, timeline, timelineDotClass } from "../ui";

export default function Audit() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    api("/api/datasets/audit").then(setRows).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);
  return (
    <Page kicker="History" title="What happened" lead="A plain record of registrations, quality checks, and training runs.">
      <Banner error={error} />
      <section className={card}>
        {loading ? <Loading label="Loading the record…" /> : rows.length ? (
          <ol className={timeline}>
            {rows.map((row) => (
              <li key={row.id}>
                <span className={timelineDotClass(tone(row.action))} />
                <div>
                  <strong>{actionLabel(row.action)}</strong>
                  <small>{entityLabel(row)}{row.created_at ? ` · ${when(row.created_at)}` : ""}</small>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <p className={muted}>Nothing has been recorded yet.</p>
        )}
      </section>
    </Page>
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
