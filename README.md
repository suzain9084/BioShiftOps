# BioShiftOps

BioShiftOps is a web-based MLOps platform for biomedical time-series experiments. It registers datasets, checks integrity and quality, versions preprocessing, stores features, runs subject-independent models, and measures whether a new cohort has drifted enough to require revalidation.

Stress recognition is the workload used to exercise the platform. The project itself is the platform: dataset lineage, drift, and the decision to revalidate.

Revalidation labels are experimental software states. They are not a medical device certification and not a clinical safety claim.

## What the platform does

1. Register a dataset version and keep its checksum.
2. Ingest subject folders into a manifest, with resume checkpoints.
3. Map raw filenames onto a canonical schema (`physio.bvp`, `physio.eda`, and the rest).
4. Score missing files, sampling-rate mismatches, gaps, extreme values, and checksum changes.
5. Save a versioned preprocessing pipeline and hash it with the code version.
6. Cache windowed features per subject.
7. Train logistic regression, random forest, or a compact neural model with participant-grouped splits.
8. Register the model and keep the chain dataset → schema → pipeline → features → experiment → model → validation.
9. Compare a reference dataset with a target dataset, a cohort split, a condition split, or a controlled perturbation.
10. Report Kolmogorov-Smirnov, population stability index, Jensen-Shannon divergence, and Wasserstein distance, plus representation and prediction shift.
11. Combine those scores into VALIDATED, VALIDATED WITH WARNING, REVALIDATION REQUIRED, or INCOMPATIBLE.

## Layout

```text
backend/     FastAPI, SQLite, feature extraction, training, drift
frontend/    React interface
docs/        8-month plan, technical report, demonstration script
data/        created locally; raw files, artifacts, and the database
```

The notebook `suzain_and_team_project_proposal_year_4.ipynb` is the original proposal. `docs/eight-month-plan.md` is the week-by-week plan for the two-student, eight-month delivery. The same plan is available in the web app under **8-month plan**.

## Run it locally

From PowerShell, in two terminals.

```powershell
cd e:\projects\BioShiftOps\backend
python -m pip install -r requirements.txt
python -m app.cli seed
python -m uvicorn app.main:app --reload --port 8000
```

```powershell
cd e:\projects\BioShiftOps\frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). API docs are at [http://localhost:8000/docs](http://localhost:8000/docs).

`python -m app.cli seed` builds a small synthetic workload with the file layout of the two PhysioNet datasets named in the proposal. It does not download those archives. The first dataset stands in for the 247.4 MB wearable release (`10.13026/he0v-tf17`). The second stands in for the 19.1 GB stress-resilience release (`10.13026/x3vc-p627`) and uses different filenames, a different sampling rate, and a missing modality.

To use a real download, register its folder as the storage path. Subject folders should contain one CSV per signal plus an optional `meta.json`:

```json
{
  "participant": "S01",
  "condition": "stress",
  "label": 1,
  "sampling_rates": {"BVP": 64, "EDA": 4}
}
```

CSV files use `time_sec` and `value`, or `time_sec,x,y,z` for the accelerometer. Ingestion is per subject and can resume after a failed subject, so a multi-gigabyte tree does not have to be loaded into memory at once.

## Tests

```powershell
cd e:\projects\BioShiftOps\backend
python -m pytest tests -q
```

## Docker

```powershell
docker compose up --build
```

The web app is published on port 8080 and the API on port 8000. Metadata stays in the `bioshift-data` volume. Set `BIOSHIFT_DATABASE_URL` to a PostgreSQL URL when you move off SQLite; the services talk to SQLAlchemy, not to SQLite-specific SQL.

## Models

| Name | Role |
|---|---|
| Logistic regression | Linear baseline |
| Random forest | Non-linear baseline |
| Compact neural net | scikit-learn MLP, always available |
| PyTorch MLP | Available when `torch` is installed |

Grouped evaluation refuses to place windows from the same participant in both training and test. Supported strategies are GroupKFold, GroupShuffleSplit, and leave-one-subject-out.

## Drift and revalidation

Feature drift is the mean Kolmogorov-Smirnov statistic across feature columns. A missing column counts as a large shift. Representation drift compares a PCA projection fitted on the reference features. Prediction drift compares the model's positive-class probabilities. Quality drift compares missingness and, across datasets, the quality-component scores.

The risk score is a weighted sum of the available components (feature 0.35, latent 0.20, prediction 0.25, quality 0.20, renormalized if a component is absent). Thresholds are project settings in `backend/app/config.py`. They are empirical display rules for this study, not universal PSI or KS cut-offs.

A controlled sweep (noise, missing samples, dropped modality, amplitude scaling, resampling) is on the Simulator page. Spearman correlation between each drift component and performance loss is on the Drift page.
