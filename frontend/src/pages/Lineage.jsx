import { useEffect, useState } from "react";
import { Box, Database, FlaskConical, GitBranch, Layers, ShieldCheck, Waypoints } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Banner, Page } from "../components";
import { LINEAGE_LABELS, humanize } from "../labels";

const TYPE_ICONS = {
  dataset: Database,
  dataset_version: Database,
  schema_mapping: Waypoints,
  pipeline_version: GitBranch,
  feature_set: Layers,
  feature_artifact: Layers,
  experiment: FlaskConical,
  model_version: Box,
  validation: ShieldCheck,
};

function typeLabel(type) {
  return LINEAGE_LABELS[type] || humanize(type);
}

function lineageIcon(type) {
  const Icon = TYPE_ICONS[type] || Waypoints;
  return <Icon size={14} aria-hidden="true" />;
}

function relationBetween(links, parent, child) {
  if (!parent || !child) return "";
  const from = `${parent.type}:${parent.id}`;
  const to = `${child.type}:${child.id}`;
  const link = (links || []).find((item) => item.parent === from && item.child === to);
  return link?.relation ? humanize(link.relation) : "Leads to";
}

export default function Lineage() {
  const [models, setModels] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [modelId, setModelId] = useState("");
  const [pipelineId, setPipelineId] = useState("");
  const [graph, setGraph] = useState(null);
  const [affected, setAffected] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api("/api/models"), api("/api/features/pipelines")]).then(([mods, pipes]) => {
      setModels(mods);
      setPipelines(pipes);
      if (mods[0]) setModelId(String(mods[0].id));
      if (pipes[0]) setPipelineId(String(pipes[0].id));
    }).catch((err) => setError(err.message));
  }, []);

  async function show() {
    try {
      setGraph(await api(`/api/datasets/lineage?entity_type=model_version&entity_id=${modelId}`));
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }

  async function impact() {
    try {
      setAffected(await api(`/api/datasets/lineage/affected?entity_type=pipeline_version&entity_id=${pipelineId}`));
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }

  const impactGroups = [
    ["experiment", "Experiments"],
    ["model_version", "Models"],
    ["validation", "Checks"],
  ];

  return (
    <Page kicker="Lineage" title="How a model was made" lead="Follow a saved model back through the experiment, features, pipeline, and dataset that produced it.">
      <Banner error={error} />
      <div className="card">
        <div className="row">
          <label>Model
            <select value={modelId} onChange={(event) => setModelId(event.target.value)}>
              {!models.length && <option value="">No models yet</option>}
              {models.map((model) => <option key={model.id} value={model.id}>{model.name} {model.version}</option>)}
            </select>
          </label>
          <button className="primary with-icon" onClick={show} disabled={!modelId}><Waypoints size={16} aria-hidden="true" />Show path</button>
        </div>
      </div>
      {graph && (
        graph.nodes?.length ? (
          <div className="lineage">
            {graph.nodes.map((node, index) => (
              <div className="lineage-step" key={`${node.type}-${node.id}-${index}`}>
                {index > 0 && <div className="lineage-link"><span>{relationBetween(graph.links, graph.nodes[index - 1], node)}</span></div>}
                <Link className="lineage-card" to={node.href || "/"}>
                  <small>{lineageIcon(node.type)}Step {index + 1} · {typeLabel(node.type)}</small>
                  <strong>{node.title}</strong>
                  <span>Open</span>
                </Link>
              </div>
            ))}
          </div>
        ) : (
          <p className="empty">This model has no recorded path yet.</p>
        )
      )}
      <div className="card section-gap">
        <h2>What a pipeline change affects</h2>
        <p className="muted">See the experiments, models, and checks that depend on a pipeline.</p>
        <div className="row">
          <label>Pipeline
            <select value={pipelineId} onChange={(event) => setPipelineId(event.target.value)}>
              {!pipelines.length && <option value="">No pipelines yet</option>}
              {pipelines.map((pipeline) => <option key={pipeline.id} value={pipeline.id}>{pipeline.name} {pipeline.version}</option>)}
            </select>
          </label>
          <button className="ghost" onClick={impact} disabled={!pipelineId}>See what is affected</button>
        </div>
        {affected && (
          <div className="impact-grid">
            {impactGroups.map(([kind, label]) => {
              const items = affected[kind] || [];
              return (
                <article key={kind}>
                  <h3>{label}</h3>
                  {items.length ? (
                    <ul>
                      {items.map((node) => (
                        <li key={`${node.type}-${node.id}`}>
                          <Link to={node.href || "/"}>{node.title}</Link>
                          <small>{typeLabel(node.type)}</small>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">None yet.</p>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </div>
    </Page>
  );
}
