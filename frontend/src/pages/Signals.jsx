import { useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../api";
import { Banner, Page } from "../components";
import { friendlySignal } from "../labels";
import SignalChart from "../SignalChart";

function signalLabel(signal) {
  const name = friendlySignal(signal.canonical_name || signal.signal_name);
  if (signal.channel_count > 1) return `${name} · ${signal.channel_count} channels`;
  return name;
}

function GraphPanel({ datasetId, subjects, panel, onChange, onRemove, canRemove }) {
  const subject = subjects.find((item) => String(item.id) === String(panel.subjectId));
  const available = subject?.signals || [];
  const [series, setSeries] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const selection = panel.signals.join("\n");

  useEffect(() => {
    if (!datasetId || !panel.subjectId || !panel.signals.length) {
      setSeries([]);
      setLoading(false);
      return undefined;
    }
    let cancelled = false;
    setSeries([]);
    setLoading(true);
    Promise.all(
      panel.signals.map((name) =>
        api(`/api/datasets/${datasetId}/signals?subject_id=${panel.subjectId}&signal=${encodeURIComponent(name)}`),
      ),
    )
      .then((rows) => {
        if (cancelled) return;
        setSeries(rows);
        setError("");
      })
      .catch((err) => {
        if (cancelled) return;
        setSeries([]);
        setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, panel.subjectId, selection]);

  function changeSubject(subjectId) {
    const next = subjects.find((item) => String(item.id) === subjectId);
    const names = new Set((next?.signals || []).map((item) => item.signal_name));
    const kept = panel.signals.filter((name) => names.has(name));
    const signals = kept.length ? kept : next?.signals?.[0] ? [next.signals[0].signal_name] : [];
    onChange({ ...panel, subjectId, signals });
  }

  function toggle(name) {
    const signals = panel.signals.includes(name)
      ? panel.signals.filter((item) => item !== name)
      : [...panel.signals, name];
    onChange({ ...panel, signals });
  }

  return (
    <article className="card signal-card">
      <div className="row">
        <label>Subject
          <select value={panel.subjectId} onChange={(event) => changeSubject(event.target.value)}>
            {subjects.map((item) => (
              <option key={item.id} value={item.id}>{item.original_subject_id}</option>
            ))}
          </select>
        </label>
        {canRemove && <button className="ghost" type="button" onClick={onRemove}>Remove graph</button>}
      </div>
      <div className="checks">
        {available.map((signal) => (
          <label key={signal.id}>
            <input
              type="checkbox"
              checked={panel.signals.includes(signal.signal_name)}
              onChange={() => toggle(signal.signal_name)}
            />
            {signalLabel(signal)}
          </label>
        ))}
      </div>
      {!available.length && <p className="muted">This subject has no ingested signals yet.</p>}
      {available.length > 0 && <p className="muted">Drag to zoom into a time range. Double-click to reset. Scroll to zoom.</p>}
      <Banner error={error} />
      {loading && <p className="muted">Loading traces…</p>}
      {series.map((item) => (
        <div className="chart-block" key={`${item.subject_id}-${item.signal_name}`}>
          <h3>{friendlySignal(item.canonical_name || item.signal_name)}</h3>
          <p className="muted">
            {item.original_subject_id}
            {item.condition ? ` · ${item.condition}` : ""}
            {item.sampling_frequency ? ` · ${item.sampling_frequency} Hz` : ""}
            {` · ${item.plotted_points} of ${item.n_rows} samples`}
          </p>
          <SignalChart time={item.time} channels={item.channels} />
        </div>
      ))}
    </article>
  );
}

export default function Signals() {
  const [datasets, setDatasets] = useState([]);
  const [datasetId, setDatasetId] = useState("");
  const [subjects, setSubjects] = useState([]);
  const [panels, setPanels] = useState([]);
  const [error, setError] = useState("");
  const nextKey = useRef(1);

  useEffect(() => {
    api("/api/datasets")
      .then((rows) => {
        setDatasets(rows);
        if (rows[0]) setDatasetId(String(rows[0].id));
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!datasetId) return undefined;
    let cancelled = false;
    api(`/api/datasets/${datasetId}/subjects`)
      .then((rows) => {
        if (cancelled) return;
        setSubjects(rows);
        const first = rows[0];
        nextKey.current = 2;
        setPanels([{
          key: 1,
          subjectId: first ? String(first.id) : "",
          signals: first?.signals?.[0] ? [first.signals[0].signal_name] : [],
        }]);
        setError("");
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId]);

  function addGraph() {
    const used = new Set(panels.map((panel) => panel.subjectId));
    const next = subjects.find((item) => !used.has(String(item.id))) || subjects[0];
    const names = new Set((next?.signals || []).map((item) => item.signal_name));
    const template = (panels[0]?.signals || []).filter((name) => names.has(name));
    const signals = template.length ? template : next?.signals?.[0] ? [next.signals[0].signal_name] : [];
    const key = nextKey.current;
    nextKey.current += 1;
    setPanels((current) => [...current, { key, subjectId: next ? String(next.id) : "", signals }]);
  }

  return (
    <Page
      kicker="Signals"
      title="Recordings"
      lead="Compare subjects on the same signals. Drag to zoom, double-click to reset, and scroll to zoom further."
      action={<button className="primary with-icon" type="button" onClick={addGraph} disabled={!subjects.length}><Plus size={16} aria-hidden="true" />Add graph</button>}
    >
      <Banner error={error} />
      <div className="row">
        <label>Dataset
          <select value={datasetId} onChange={(event) => setDatasetId(event.target.value)}>
            {datasets.map((dataset) => (
              <option key={dataset.id} value={dataset.id}>{dataset.name} {dataset.version}</option>
            ))}
          </select>
        </label>
      </div>
      {!datasets.length && <p className="muted">Register a dataset before plotting signals.</p>}
      {datasetId && !subjects.length && <p className="muted">Synchronize the dataset to ingest subject signals.</p>}
      <div className="signal-board">
        {panels.map((panel) => (
          <GraphPanel
            key={panel.key}
            datasetId={datasetId}
            subjects={subjects}
            panel={panel}
            canRemove={panels.length > 1}
            onChange={(next) => setPanels((current) => current.map((item) => (item.key === next.key ? next : item)))}
            onRemove={() => setPanels((current) => current.filter((item) => item.key !== panel.key))}
          />
        ))}
      </div>
    </Page>
  );
}
