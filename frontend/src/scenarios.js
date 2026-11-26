export const SCENARIO_GROUPS = [
  {
    id: "validation",
    title: "Real-world validation",
    question: "Does the model generalize to new data?",
    note: "Uses recorded windows only. A high score is about a new dataset, a held-out cohort, or another experimental condition.",
    scenarios: [
      { id: "cross_dataset", label: "Cross dataset", detail: "Compare two recorded datasets extracted with the same pipeline." },
      { id: "cohort_split", label: "Cohort split", detail: "Hold out half of the participants and ask whether the model still holds." },
      { id: "context_shift", label: "Context shift", detail: "Compare conditions inside one dataset, such as rest against stress." },
    ],
  },
  {
    id: "robustness",
    title: "Controlled robustness testing",
    question: "How does the model behave when data quality or sensor characteristics change?",
    note: "The target is a damaged copy of the reference table. This is a simulated probe, not drift in a new deployment cohort.",
    scenarios: [
      { id: "gaussian_noise", label: "Gaussian noise", detail: "Add noise scaled to each feature." },
      { id: "missing_data", label: "Missing data", detail: "Blank a fraction of feature cells." },
      { id: "drop_modality", label: "Drop modality", detail: "Remove one signal family, such as EDA." },
      { id: "amplitude_scale", label: "Amplitude scale", detail: "Multiply feature values by the severity." },
      { id: "resample", label: "Resample", detail: "Keep a random fraction of windows." },
    ],
  },
  {
    id: "diagnostic",
    title: "Diagnostic testing",
    question: "Does the drift detection pipeline work correctly?",
    note: "Compares a table with itself. Expect near-zero drift. This checks the service, not a new population.",
    scenarios: [
      { id: "identical", label: "Identical", detail: "The target is a copy of the reference table." },
    ],
  },
];

export function scenarioInfo(name) {
  const id = String(name || "").split(":")[0];
  for (const group of SCENARIO_GROUPS) {
    const scenario = group.scenarios.find((item) => item.id === id);
    if (scenario) return { ...scenario, group };
  }
  return null;
}

export function heatmapGroups(heatmap) {
  if (!heatmap?.scenarios?.length) return [];
  if (heatmap.groups?.length) return heatmap.groups;
  return SCENARIO_GROUPS.map((group) => ({
    ...group,
    scenarios: heatmap.scenarios.filter((label) => scenarioInfo(label)?.group.id === group.id),
  })).filter((group) => group.scenarios.length);
}
