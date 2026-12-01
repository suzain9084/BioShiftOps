export const SIGNAL_LABELS = {
  "physio.bvp": "Blood volume pulse",
  "physio.eda": "Electrodermal activity",
  "physio.temperature": "Temperature",
  "physio.temp": "Temperature",
  "physio.acc": "Accelerometer",
  "physio.hr": "Heart rate",
  "physio.ibi": "Beat interval",
  "neuro.eeg": "EEG",
  "neuro.fnirs": "fNIRS",
  "behavior.eye": "Eye tracking",
};

export const METRIC_LABELS = {
  f1_macro: "F1 score",
  precision_macro: "Precision",
  recall_macro: "Recall",
  roc_auc: "ROC AUC",
  average_precision: "Average precision",
  balanced_accuracy: "Balanced accuracy",
  brier: "Brier score",
  fit_seconds: "Training time",
};

export const MODEL_LABELS = {
  logistic_regression: "Logistic regression",
  random_forest: "Random forest",
  compact_nn: "Compact neural network",
  torch_mlp: "Neural network",
};

export const SPLIT_LABELS = {
  group_kfold: "Grouped cross-validation",
  group_shuffle_split: "Grouped shuffle",
  leave_one_subject_out: "Leave one subject out",
};

export const DRIFT_SCORE_LABELS = {
  quality: "Quality drift",
  raw: "Raw-signal drift",
  feature: "Feature drift",
  latent: "Representation drift",
  prediction: "Prediction drift",
};

export const DRIFT_PART_LABELS = {
  ks: "Kolmogorov–Smirnov",
  psi: "Population stability",
  js_divergence: "Jensen–Shannon",
  wasserstein: "Wasserstein",
  component_shift: "Component shift",
  centroid: "Centroid distance",
  missing: "Missing files",
  range: "Value range",
  continuity: "Continuity",
  schema: "Schema",
  integrity: "Integrity",
  missingness: "Missing values",
  report: "Quality report",
};

export const LINEAGE_LABELS = {
  dataset: "Dataset",
  dataset_version: "Dataset",
  schema_mapping: "Schema mapping",
  pipeline_version: "Pipeline",
  feature_set: "Feature set",
  feature_artifact: "Extracted features",
  experiment: "Experiment",
  model_version: "Trained model",
  validation: "Validation",
};

export function friendlySignal(name) {
  const key = String(name || "").trim();
  if (!key) return "Signal";
  return SIGNAL_LABELS[key] || SIGNAL_LABELS[key.toLowerCase()] || key.replaceAll("_", " ").replaceAll(".", " · ");
}

export function friendlyFeature(name) {
  const text = String(name || "");
  const splitAt = text.indexOf("__");
  if (splitAt < 0) return friendlySignal(text);
  const signal = friendlySignal(text.slice(0, splitAt));
  const stat = text.slice(splitAt + 2).replaceAll("_", " ");
  const titled = stat ? stat.charAt(0).toUpperCase() + stat.slice(1) : "";
  return titled ? `${signal} · ${titled}` : signal;
}

export function friendlyModel(value) {
  return MODEL_LABELS[value] || humanize(value);
}

export function humanize(value) {
  const text = String(value || "").replaceAll("_", " ").trim();
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatDuration(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value) || value < 0) return "—";
  if (value < 60) return `${value < 10 ? value.toFixed(1) : Math.round(value)} seconds`;
  const minutes = Math.floor(value / 60);
  const rest = Math.round(value % 60);
  if (minutes < 60) return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return `${hours} h ${minutes % 60} min`;
}

export function describeNormalization(method) {
  if (!method || method === "none") return "None";
  if (method === "zscore") return "Z-score";
  return humanize(method);
}
