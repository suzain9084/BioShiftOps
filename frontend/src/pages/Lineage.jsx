import { useEffect, useMemo, useState } from "react";
import { Box, Database, FlaskConical, GitBranch, Layers, ShieldCheck, Waypoints } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Banner, Loading, Page } from "../components";
import { LINEAGE_LABELS, humanize } from "../labels";
import { btnGhost, card, empty, impactGrid, lineageBoard, lineageNode, lineageNodeActive, muted, row, sectionGap } from "../ui";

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

const STAGE = {
  dataset: 0,
  dataset_version: 0,
  schema_mapping: 1,
  pipeline_version: 2,
  feature_set: 3,
  feature_artifact: 3,
  experiment: 4,
  model_version: 5,
  validation: 6,
};

const NODE_W = 210;
const NODE_H = 104;
const GAP_X = 40;
const GAP_Y = 64;
const PAD = 28;

function typeLabel(type) {
  return LINEAGE_LABELS[type] || humanize(type);
}

function lineageIcon(type) {
  const Icon = TYPE_ICONS[type] || Waypoints;
  return <Icon size={14} aria-hidden="true" />;
}

function nodeKey(node) {
  return `${node.type}:${node.id}`;
}

function linkEnds(link) {
  const parentType = link.parent.slice(0, link.parent.indexOf(":"));
  const childType = link.child.slice(0, link.child.indexOf(":"));
  return { parentType, childType };
}

function shapeChain(graph) {
  const sourceNodes = graph?.nodes || [];
  const sourceLinks = graph?.links || [];
  if (!sourceNodes.length) return { nodes: [], links: [] };

  const byKey = new Map(sourceNodes.map((node) => [nodeKey(node), node]));
  const hidden = new Set(["feature_artifact", "drift_run"]);
  const visible = [];
  const artifactSources = new Map();
  const artifactTargets = new Map();
  sourceLinks.forEach((link) => {
    const { parentType, childType } = linkEnds(link);
    if (hidden.has(parentType) || hidden.has(childType)) {
      if (childType === "feature_artifact" && !hidden.has(parentType)) {
        if (!artifactSources.has(link.child)) artifactSources.set(link.child, []);
        artifactSources.get(link.child).push(link.parent);
      }
      if (parentType === "feature_artifact" && !hidden.has(childType)) {
        if (!artifactTargets.has(link.parent)) artifactTargets.set(link.parent, []);
        artifactTargets.get(link.parent).push(link);
      }
      return;
    }
    visible.push(link);
  });
  artifactTargets.forEach((children, artifact) => {
    const origins = (artifactSources.get(artifact) || []).filter((key) => key.startsWith("feature_set:"));
    const from = origins.length ? origins : (artifactSources.get(artifact) || []);
    from.forEach((parent) => {
      children.forEach((link) => {
        if (parent !== link.child) visible.push({ parent, child: link.child, relation: link.relation || "derived_from" });
      });
    });
  });

  const childrenOf = new Map();
  const parentsOf = new Map();
  visible.forEach((link) => {
    if (!childrenOf.has(link.parent)) childrenOf.set(link.parent, []);
    if (!parentsOf.has(link.child)) parentsOf.set(link.child, []);
    childrenOf.get(link.parent).push(link.child);
    parentsOf.get(link.child).push(link.parent);
  });

  function downstream(start) {
    const seen = new Set();
    const stack = [start];
    while (stack.length) {
      const node = stack.pop();
      if (seen.has(node)) continue;
      seen.add(node);
      (childrenOf.get(node) || []).forEach((child) => stack.push(child));
    }
    return seen;
  }

  const present = new Set(byKey.keys());
  visible.forEach((link) => {
    present.add(link.parent);
    present.add(link.child);
  });
  const drop = new Set();
  const extra = [];
  [...present].filter((key) => key.startsWith("dataset:") || key.startsWith("dataset_version:")).forEach((datasetKey) => {
    const reached = downstream(datasetKey);
    const featureSets = [...reached].filter((key) => key.startsWith("feature_set:"));
    const pipelines = new Set([...reached].filter((key) => key.startsWith("pipeline_version:")));
    featureSets.forEach((feature) => {
      (parentsOf.get(feature) || []).forEach((parent) => {
        if (parent.startsWith("pipeline_version:")) pipelines.add(parent);
      });
    });
    const schemas = (childrenOf.get(datasetKey) || []).filter((key) => key.startsWith("schema_mapping:"));
    [...reached].forEach((key) => {
      if (key.startsWith("schema_mapping:") && !schemas.includes(key)) schemas.push(key);
    });
    const datasetId = datasetKey.slice(datasetKey.indexOf(":") + 1);
    const schemaKey = schemas[0] || `schema_mapping:ds${datasetId}`;
    const datasetTitle = byKey.get(datasetKey)?.title || "";
    const schemaVersion = datasetTitle.match(/(?:^|\s)(v?\d+\.\d+(?:\.\d+)?)$/i)?.[1] || "";
    if (!pipelines.size && !featureSets.length && !present.has(schemaKey) && !schemas.length) return;
    (childrenOf.get(datasetKey) || []).forEach((child) => {
      if (child !== schemaKey) drop.add(`${datasetKey}->${child}`);
    });
    if (pipelines.size) {
      (childrenOf.get(schemaKey) || []).forEach((child) => {
        if (child.startsWith("feature_set:")) drop.add(`${schemaKey}->${child}`);
      });
    }
    extra.push({ parent: datasetKey, child: schemaKey, relation: "mapped_by" });
    [...(pipelines.size ? pipelines : featureSets)].forEach((target) => {
      extra.push({
        parent: schemaKey,
        child: target,
        relation: target.startsWith("pipeline_version:") ? "preprocessed_by" : "derived_from",
      });
    });
    if (!byKey.has(schemaKey)) {
      byKey.set(schemaKey, {
        type: "schema_mapping",
        id: schemaKey.slice("schema_mapping:".length),
        title: schemaVersion || "Schema mapping",
        href: `/datasets/${datasetId}`,
      });
    }
  });

  const links = [];
  const seen = new Set();
  [...visible, ...extra].forEach((link) => {
    const pair = `${link.parent}->${link.child}`;
    if (drop.has(pair) || link.parent === link.child || seen.has(pair)) return;
    seen.add(pair);
    links.push(link);
  });
  const keep = new Set();
  links.forEach((link) => {
    keep.add(link.parent);
    keep.add(link.child);
  });
  if (!links.length) sourceNodes.forEach((node) => keep.add(nodeKey(node)));
  const nodes = [...keep].map((key) => byKey.get(key)).filter(Boolean).map((node) => (
    node.type === "validation" && /^validation\s/i.test(node.title)
      ? { ...node, title: `Validation V${node.id}` }
      : node
  ));
  return { nodes, links };
}

function layoutGraph(nodes, links) {
  const ranks = new Map();
  nodes.forEach((node) => {
    const rank = STAGE[node.type] ?? 8;
    if (!ranks.has(rank)) ranks.set(rank, []);
    ranks.get(rank).push(node);
  });
  const rankKeys = [...ranks.keys()].sort((left, right) => left - right);
  const index = new Map();
  rankKeys.forEach((rank) => {
    ranks.get(rank).sort((left, right) => nodeKey(left).localeCompare(nodeKey(right)));
    ranks.get(rank).forEach((node, position) => index.set(nodeKey(node), position));
  });
  const parentsOf = new Map();
  links.forEach((link) => {
    if (!parentsOf.has(link.child)) parentsOf.set(link.child, []);
    parentsOf.get(link.child).push(link.parent);
  });
  rankKeys.forEach((rank) => {
    const items = ranks.get(rank);
    items.sort((left, right) => {
      const score = (node) => {
        const parents = parentsOf.get(nodeKey(node)) || [];
        if (!parents.length) return index.get(nodeKey(node)) ?? 0;
        return parents.reduce((sum, parent) => sum + (index.get(parent) ?? 0), 0) / parents.length;
      };
      return score(left) - score(right) || nodeKey(left).localeCompare(nodeKey(right));
    });
    items.forEach((node, position) => index.set(nodeKey(node), position));
  });

  const widest = Math.max(1, ...rankKeys.map((rank) => ranks.get(rank).length));
  const width = PAD * 2 + widest * NODE_W + (widest - 1) * GAP_X;
  const height = PAD * 2 + rankKeys.length * NODE_H + Math.max(0, rankKeys.length - 1) * GAP_Y;
  const positions = new Map();
  rankKeys.forEach((rank, row) => {
    const items = ranks.get(rank);
    const rowWidth = items.length * NODE_W + (items.length - 1) * GAP_X;
    const start = (width - rowWidth) / 2;
    items.forEach((node, column) => {
      positions.set(nodeKey(node), {
        x: start + column * (NODE_W + GAP_X),
        y: PAD + row * (NODE_H + GAP_Y),
      });
    });
  });
  return { width, height, positions };
}

function edgePath(from, to) {
  const x1 = from.x + NODE_W / 2;
  const y1 = from.y + NODE_H;
  const x2 = to.x + NODE_W / 2;
  const y2 = to.y - 2;
  const bend = y1 + Math.max(18, (y2 - y1) / 2);
  return `M ${x1} ${y1} C ${x1} ${bend}, ${x2} ${bend}, ${x2} ${y2}`;
}

export default function Lineage() {
  const [models, setModels] = useState([]);
  const [pipelines, setPipelines] = useState([]);
  const [modelId, setModelId] = useState("");
  const [pipelineId, setPipelineId] = useState("");
  const [graph, setGraph] = useState(null);
  const [affected, setAffected] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [graphLoading, setGraphLoading] = useState(false);
  const [impactLoading, setImpactLoading] = useState(false);

  useEffect(() => {
    Promise.all([api("/api/models"), api("/api/features/pipelines")]).then(([mods, pipes]) => {
      setModels(mods);
      setPipelines(pipes);
      if (mods[0]) setModelId(String(mods[0].id));
      if (pipes[0]) setPipelineId(String(pipes[0].id));
    }).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!modelId) {
      setGraph(null);
      setGraphLoading(false);
      return undefined;
    }
    let cancel = false;
    setGraphLoading(true);
    api(`/api/datasets/lineage?entity_type=model_version&entity_id=${modelId}`)
      .then((data) => {
        if (!cancel) {
          setGraph(data);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancel) setError(err.message);
      })
      .finally(() => {
        if (!cancel) setGraphLoading(false);
      });
    return () => { cancel = true; };
  }, [modelId]);

  async function impact() {
    setImpactLoading(true);
    try {
      setAffected(await api(`/api/datasets/lineage/affected?entity_type=pipeline_version&entity_id=${pipelineId}`));
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setImpactLoading(false);
    }
  }

  const drawn = useMemo(() => {
    const shaped = shapeChain(graph);
    if (!shaped.nodes.length) return null;
    return { ...shaped, ...layoutGraph(shaped.nodes, shaped.links) };
  }, [graph]);

  const impactGroups = [
    ["experiment", "Affected experiments"],
    ["model_version", "Affected models"],
    ["validation", "Affected validations"],
  ];

  return (
    <Page
      kicker="Lineage"
      title="Lineage explorer"
      lead="Pick a model and follow it from the dataset, through schema mapping, the preprocessing pipeline, features, and the experiment, to the model and its validation."
    >
      <Banner error={error} />
      {loading && <Loading label="Loading models and pipelines…" />}
      {graphLoading && <Loading label="Loading lineage…" />}
      {impactLoading && <Loading label="Finding what this pipeline affects…" />}
      <div className={card}>
        <div className={row}>
          <label>Model
            <select value={modelId} onChange={(event) => setModelId(event.target.value)}>
              {!models.length && <option value="">No models yet</option>}
              {models.map((model) => <option key={model.id} value={model.id}>{model.name} {model.version}</option>)}
            </select>
          </label>
        </div>
      </div>
      {drawn ? (
        <div className={`${lineageBoard} ${sectionGap}`}>
          <div className="relative mx-auto" style={{ width: drawn.width, height: drawn.height }}>
            <svg className="pointer-events-none absolute inset-0" width={drawn.width} height={drawn.height} aria-hidden="true">
              <defs>
                <marker id="lineage-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0,0 L8,4 L0,8 Z" fill="#c4622d" />
                </marker>
              </defs>
              {drawn.links.map((link) => {
                const from = drawn.positions.get(link.parent);
                const to = drawn.positions.get(link.child);
                if (!from || !to) return null;
                return (
                  <path
                    key={`${link.parent}->${link.child}`}
                    d={edgePath(from, to)}
                    fill="none"
                    stroke="#c4622d"
                    strokeWidth="2"
                    markerEnd="url(#lineage-arrow)"
                  />
                );
              })}
            </svg>
            {drawn.nodes.map((node) => {
              const position = drawn.positions.get(nodeKey(node));
              if (!position) return null;
              const selected = node.type === "model_version" && String(node.id) === String(modelId);
              return (
                <Link
                  key={nodeKey(node)}
                  className={selected ? lineageNodeActive : lineageNode}
                  style={{ left: position.x, top: position.y, width: NODE_W, height: NODE_H }}
                  to={node.href || "/"}
                >
                  <small>{lineageIcon(node.type)}{typeLabel(node.type)}</small>
                  <strong>{node.title}</strong>
                  <span>Open</span>
                </Link>
              );
            })}
          </div>
        </div>
      ) : graph ? (
        <p className={empty}>This model has no recorded path yet.</p>
      ) : null}
      <div className={`${card} ${sectionGap}`}>
        <h2>What a pipeline change affects</h2>
        <p className={muted}>If a pipeline has a defect, these are the experiments, models, and validations that descend from it.</p>
        <div className={row}>
          <label>Pipeline
            <select value={pipelineId} onChange={(event) => setPipelineId(event.target.value)}>
              {!pipelines.length && <option value="">No pipelines yet</option>}
              {pipelines.map((pipeline) => <option key={pipeline.id} value={pipeline.id}>{pipeline.name} {pipeline.version}</option>)}
            </select>
          </label>
          <button className={btnGhost} onClick={impact} disabled={!pipelineId || impactLoading}>{impactLoading ? "Looking…" : "See what is affected"}</button>
        </div>
        {affected && (
          <div className={impactGrid}>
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
                    <p className={muted}>None yet.</p>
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
