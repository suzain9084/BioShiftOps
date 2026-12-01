import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import Plotly from "plotly.js-dist-min";
import {
  Activity,
  AlertTriangle,
  Box,
  Check,
  Cloud,
  CloudOff,
  Database,
  FlaskConical,
  Layers,
  LayoutDashboard,
  Loader,
  LogOut,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
  Waypoints,
  Workflow,
  X,
} from "lucide-react";
import { subscribePending } from "./api";
import { useAuth } from "./auth";
import { Banner } from "./toast";
import {
  accountCard,
  aside,
  avatar,
  brand,
  brandTag,
  brandTitle,
  btnGhostCompact,
  driveChip,
  driveChipOn,
  empty,
  leadText,
  loading,
  loadingBar,
  mainPane,
  mark,
  nav,
  navLink,
  pageHead,
  pillClass,
  shell,
  topbar,
  who,
  whoEmail,
  whoName,
  workspace,
} from "./ui";

export { Banner };

const NAV = [
  ["Dashboard", "/", LayoutDashboard],
  ["Datasets", "/datasets", Database],
  ["Signals", "/signals", Activity],
  ["Pipelines", "/pipelines", Workflow],
  ["Features", "/features", Layers],
  ["Experiments", "/experiments", FlaskConical],
  ["Models", "/models", Box],
  ["Drift", "/drift", TrendingUp],
  ["Validation", "/validation", ShieldCheck],
  ["Lineage", "/lineage", Waypoints],
  ["Simulator", "/simulator", SlidersHorizontal],
  ["Audit", "/audit", ScrollText],
];

export function usePendingRequests() {
  const [count, setCount] = useState(0);
  const [visible, setVisible] = useState(false);
  useEffect(() => subscribePending(setCount), []);
  useEffect(() => {
    if (count === 0) {
      setVisible(false);
      return undefined;
    }
    if (visible) return undefined;
    const timer = setTimeout(() => setVisible(true), 180);
    return () => clearTimeout(timer);
  }, [count, visible]);
  return visible;
}

export function Loading({ label = "Loading…" }) {
  return (
    <p className={loading} role="status">
      <Loader className="animate-spin" size={16} aria-hidden="true" />
      {label}
    </p>
  );
}

export function Layout() {
  const { user, signOut } = useAuth();
  const pending = usePendingRequests();
  return (
    <div className={shell}>
      {pending && <div className={loadingBar} role="status" aria-label="Loading" />}
      <aside className={aside}>
        <div className={brand}>
          <span className={mark}>Bs</span>
          <div>
            <strong className={brandTitle}>BioShiftOps</strong>
            <small className={brandTag}>Biomedical MLOps</small>
          </div>
        </div>
        <nav className={nav}>
          {NAV.map(([label, href, Icon]) => (
            <NavLink key={href} className={navLink} to={href} end={href === "/"}>
              <Icon size={16} aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className={workspace}>
        <header className={topbar}>
          {user && <AccountCard user={user} onSignOut={signOut} />}
        </header>
        <main className={mainPane}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function initials(user) {
  const name = String(user?.name || "").trim();
  const parts = name.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  const source = name || String(user?.email || "?").trim();
  return source.slice(0, 2).toUpperCase();
}

function AccountCard({ user, onSignOut }) {
  return (
    <div className={accountCard}>
      <span className={avatar} aria-hidden="true">{initials(user)}</span>
      <div className={who}>
        <strong className={whoName}>{user.name || "Signed in"}</strong>
        <small className={whoEmail}>{user.email}</small>
      </div>
      <span className={user.drive_connected ? driveChipOn : driveChip}>
        {user.drive_connected ? <Cloud size={14} aria-hidden="true" /> : <CloudOff size={14} aria-hidden="true" />}
        {user.drive_connected ? "Drive connected" : "Drive off"}
      </span>
      <button className={btnGhostCompact} type="button" onClick={onSignOut}>
        <LogOut size={14} aria-hidden="true" />
        Sign out
      </button>
    </div>
  );
}

export function Page({title, lead, action, children }) {
  return (
    <section>
      <header className={pageHead}>
        <div>
          <h1>{title}</h1>
        </div>
        {action}
      </header>
      {lead && <p className={leadText}>{lead}</p>}
      {children}
    </section>
  );
}

function statusIcon(value) {
  const text = String(value || "").toUpperCase();
  if (/(FAIL|ERROR|HIGH|CHANGED|REVALIDATION)/.test(text)) return X;
  if (/(RUNNING|QUEUED)/.test(text)) return Loader;
  if (/(WARN|PARTIAL|MEDIUM|CANDIDATE)/.test(text)) return AlertTriangle;
  if (/(PASS|READY|COMPLETED|VALIDATED|LOW|OK|SUCCESS|INGESTED)/.test(text)) return Check;
  return null;
}

export function Pill({ value }) {
  const text = value || "UNKNOWN";
  const Icon = statusIcon(text);
  return (
    <span className={pillClass(text)}>
      {Icon && <Icon size={12} aria-hidden="true" />}
      {text}
    </span>
  );
}

export function Empty({ children }) {
  return <div className={empty}>{children}</div>;
}

export function Chart({ data, layout, height = 320, config }) {
  const ref = useRef(null);
  const signature = JSON.stringify({ data, layout, height, config });
  useEffect(() => {
    if (!ref.current) return undefined;
    const parsed = JSON.parse(signature);
    Plotly.newPlot(
      ref.current,
      parsed.data,
      {
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "Outfit, sans-serif", color: "#1a2421", size: 12 },
        margin: { t: 28, r: 16, b: 48, l: 52 },
        height: parsed.height,
        legend: { orientation: "h" },
        ...parsed.layout,
      },
      { responsive: true, displaylogo: false, ...(parsed.config || {}) }
    );
    const node = ref.current;
    return () => {
      try {
        Plotly.purge(node);
      } catch {
        /* Plotly can throw if the node was already detached. */
      }
    };
  }, [signature]);
  return <div ref={ref} className="w-full" />;
}
