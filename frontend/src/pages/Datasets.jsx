import { useEffect, useState } from "react";
import { Folder, FolderOpen, Plus, X } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Banner, Loading, Page, Pill } from "../components";
import JsonEditor from "../JsonEditor";
import {
  btnGhost,
  btnPrimary,
  card,
  crumbs,
  empty,
  folderList,
  homeCardHead,
  homeRow,
  modal,
  modalActions,
  modalBackdrop,
  modalHead,
  muted,
  row,
} from "../ui";

const EMPTY = {
  name: "",
  version: "1.0.0",
  drive_folder_id: "",
  description: "",
};

const MAPPING_TEMPLATE = `{
  "source file name without .csv, such as bvp_signal": "canonical name: physio.bvp, physio.eda, physio.temperature, physio.acc, physio.hr, physio.ibi, neuro.eeg, neuro.fnirs, or behavior.eye"
}`;

export default function Datasets() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(EMPTY);
  const [folders, setFolders] = useState([]);
  const [browserOpen, setBrowserOpen] = useState(false);
  const [folderStack, setFolderStack] = useState([
    { id: "root", name: "My Drive" },
  ]);
  const [selectedFolderName, setSelectedFolderName] = useState("");
  const [mappingText, setMappingText] = useState(MAPPING_TEMPLATE);

  async function load() {
    try {
      setRows(await api("/api/datasets"));
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    load();
  }, []);
  useEffect(() => {
    if (!browserOpen) return undefined;
    function onKey(event) {
      if (event.key === "Escape") setBrowserOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [browserOpen]);

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function parseMapping() {
    let parsed;
    try {
      parsed = JSON.parse(mappingText);
    } catch (err) {
      throw new Error(err.message || "The schema mapping is not valid JSON.");
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("The schema mapping must be a JSON object.");
    }
    return parsed;
  }

  function payload(name, version, schemaMapping) {
    return {
      name,
      version,
      description: form.description.trim() || name,
      drive_folder_id: form.drive_folder_id.trim(),
      metadata: { schema_mapping: schemaMapping },
    };
  }

  async function browse(folderId, stack) {
    setBusy(true);
    setError("");
    setNote("");
    try {
      const result = await api("/api/datasets/drive/folders", {
        method: "POST",
        body: { folder_id: folderId },
      });
      const next = result.folders || [];
      setFolders(next);
      setFolderStack(stack);
      setBrowserOpen(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function register() {
    const folderId = form.drive_folder_id.trim();
    const selected = folderStack[folderStack.length - 1];
    const folderName =
      selected && selected.id !== "root" && selected.id === folderId
        ? selected.name
        : "";
    const name = form.name.trim() || folderName;
    const version = (form.version || "").trim() || "1.0.0";
    if (!folderId) {
      setError("Choose a Drive folder before registration.");
      return;
    }
    if (!name) {
      setError("Enter a dataset name before registration.");
      return;
    }
    let schemaMapping;
    try {
      schemaMapping = parseMapping();
    } catch (err) {
      setError(err.message);
      return;
    }
    if (name !== form.name || version !== form.version) {
      setForm((current) => ({ ...current, name, version }));
    }
    setBusy(true);
    setError("");
    setNote("");
    try {
      const created = await api("/api/datasets", {
        method: "POST",
        body: payload(name, version, schemaMapping),
      });
      navigate(`/datasets/${created.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  const current = folderStack[folderStack.length - 1];

  function selectFolder() {
    if (!current || current.id === "root") return;
    setForm((currentForm) => ({
      ...currentForm,
      drive_folder_id: current.id,
      name: currentForm.name.trim() ? currentForm.name : current.name,
      version: (currentForm.version || "").trim() || "1.0.0",
    }));
    setSelectedFolderName(current.name);
    setBrowserOpen(false);
    setNote(`Selected “${current.name}”.`);
  }

  return (
    <Page
      title="Datasets"
      lead="Register a Drive folder, then open a dataset to synchronize it and check its quality."
    >
      <Banner error={error} note={note} />
      <section className={card}>
        <div className={homeCardHead}>
          <h2>Your datasets</h2>
        </div>
        {loading && <Loading label="Loading datasets…" />}
        {!loading && rows.map((dataset) => (
          <Link
            className={homeRow}
            key={dataset.id}
            to={`/datasets/${dataset.id}`}
          >
            <span>
              <strong>{dataset.name}</strong>
              <small>
                Version {dataset.version} · {dataset.subjects_discovered ?? 0}{" "}
                subjects · {dataset.files_downloaded ?? 0} files
                {dataset.subjects_failed
                  ? ` · ${dataset.subjects_failed} failed`
                  : ""}
              </small>
            </span>
            <Pill value={dataset.status} />
          </Link>
        ))}
        {!loading && !rows.length && (
          <p className={muted}>No datasets yet. Register one below.</p>
        )}
      </section>
      <form
        className={`${card} mt-4`}
        onSubmit={(event) => {
          event.preventDefault();
          register();
        }}
      >
        <h2>Register dataset</h2>
        <p className={muted}>
          {user?.drive_connected
            ? "Google Drive is connected. Enter the dataset details, the schema mapping, and the Drive folder."
            : "Google Drive is not connected. Sign in with Google before selecting a folder."}{" "}
          Registration saves this entry. Synchronization downloads the folder
          when you open the dataset.
        </p>
        <div className={row}>
          <label>
            Name
            <input
              value={form.name}
              onChange={(event) => update("name", event.target.value)}
            />
          </label>
          <label>
            Version
            <input
              value={form.version || ""}
              onChange={(event) => update("version", event.target.value)}
              maxLength={40}
            />
          </label>
          <label>
            Drive folder
            <input
              value={form.drive_folder_id}
              onChange={(event) => {
                setSelectedFolderName("");
                update("drive_folder_id", event.target.value);
              }}
              placeholder="Browse or paste a folder id"
            />
          </label>
        </div>
        {selectedFolderName && (
          <p className={muted}>Selected folder: {selectedFolderName}</p>
        )}
        <label>
          Description
          <textarea
            value={form.description}
            onChange={(event) => update("description", event.target.value)}
          />
        </label>
        <div className={row}>
          <button
            className={`${btnGhost} my-2.5`}
            type="button"
            disabled={busy || !user?.drive_connected}
            onClick={() => browse(current.id, folderStack)}
          >
            <FolderOpen size={16} aria-hidden="true" />
            Browse Drive
          </button>
        </div>
        {browserOpen && (
          <div className={modalBackdrop} role="presentation">
            <div
              className={modal}
              role="dialog"
              aria-modal="true"
              aria-labelledby="drive-browser-title"
            >
              <div className={modalHead}>
                <div>
                  <h2 id="drive-browser-title">Choose a folder</h2>
                  <p className={muted}>
                    Open a folder to look inside it. The window stays open until
                    you select a folder or close it.
                  </p>
                </div>
                <button
                  className={btnGhost}
                  type="button"
                  onClick={() => setBrowserOpen(false)}
                >
                  <X size={16} aria-hidden="true" />
                  Close
                </button>
              </div>
              <div className={crumbs}>
                {folderStack.map((folder, index) => (
                  <button
                    key={`${folder.id}-${index}`}
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      browse(folder.id, folderStack.slice(0, index + 1))
                    }
                  >
                    {folder.name}
                  </button>
                ))}
              </div>
              {busy ? (
                <Loading label="Loading folders…" />
              ) : folders.length > 0 ? (
                <div className={folderList}>
                  {folders.map((folder) => (
                    <button
                      key={folder.id}
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        browse(folder.id, [...folderStack, folder])
                      }
                    >
                      <Folder size={16} aria-hidden="true" />
                      {folder.name}
                    </button>
                  ))}
                </div>
              ) : (
                <p className={empty}>
                  {current.id === "root"
                    ? "No folders were returned. Sign out and sign in with Google again so Drive folders can be listed."
                    : "This folder has no subfolders. You can select it."}
                </p>
              )}
              <div className={modalActions}>
                <button
                  className={btnGhost}
                  type="button"
                  onClick={() => setBrowserOpen(false)}
                >
                  Cancel
                </button>
                <button
                  className={btnPrimary}
                  type="button"
                  disabled={busy || current.id === "root"}
                  onClick={selectFolder}
                >
                  <FolderOpen size={16} aria-hidden="true" />
                  Select this folder
                </button>
              </div>
            </div>
          </div>
        )}
        <JsonEditor
          label="Schema mapping"
          value={mappingText}
          onChange={setMappingText}
        />
        <p className={muted}>
          Each key is a signal file name without .csv. Each value is the
          application signal name, such as physio.bvp. Subject folders on Drive
          already contain meta.json and those CSV files.
        </p>
        <div className={row}>
          <button
            className={btnPrimary}
            type="button"
            disabled={
              busy || !form.drive_folder_id.trim() || !mappingText.trim()
            }
            onClick={register}
          >
            <Plus size={16} aria-hidden="true" />
            {busy ? "Registering…" : "Register"}
          </button>
        </div>
      </form>
    </Page>
  );
}
