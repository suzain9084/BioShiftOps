const LOWER_IS_BETTER = new Set(["brier", "fit_seconds"]);

const SCORE_TEXT = [
  "text-[hsl(8_58%_28%)]",
  "text-[hsl(27_58%_28%)]",
  "text-[hsl(45_58%_28%)]",
  "text-[hsl(64_58%_28%)]",
  "text-[hsl(83_58%_28%)]",
  "text-[hsl(102_58%_28%)]",
  "text-[hsl(121_58%_28%)]",
  "text-[hsl(139_58%_28%)]",
  "text-[hsl(158_58%_28%)]",
];

const SCORE_BG = [
  "bg-[hsl(8_58%_28%)]",
  "bg-[hsl(27_58%_28%)]",
  "bg-[hsl(45_58%_28%)]",
  "bg-[hsl(64_58%_28%)]",
  "bg-[hsl(83_58%_28%)]",
  "bg-[hsl(102_58%_28%)]",
  "bg-[hsl(121_58%_28%)]",
  "bg-[hsl(139_58%_28%)]",
  "bg-[hsl(158_58%_28%)]",
];

const METER = {
  0: "w-0",
  5: "w-[5%]",
  10: "w-[10%]",
  15: "w-[15%]",
  20: "w-[20%]",
  25: "w-[25%]",
  30: "w-[30%]",
  35: "w-[35%]",
  40: "w-[40%]",
  45: "w-[45%]",
  50: "w-[50%]",
  55: "w-[55%]",
  60: "w-[60%]",
  65: "w-[65%]",
  70: "w-[70%]",
  75: "w-[75%]",
  80: "w-[80%]",
  85: "w-[85%]",
  90: "w-[90%]",
  95: "w-[95%]",
  100: "w-full",
};

const MATRIX_GRID = {
  1: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(1,minmax(72px,1fr))]",
  2: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(2,minmax(72px,1fr))]",
  3: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(3,minmax(72px,1fr))]",
  4: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(4,minmax(72px,1fr))]",
  5: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(5,minmax(72px,1fr))]",
  6: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(6,minmax(72px,1fr))]",
  7: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(7,minmax(72px,1fr))]",
  8: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(8,minmax(72px,1fr))]",
  9: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(9,minmax(72px,1fr))]",
  10: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(10,minmax(72px,1fr))]",
  11: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(11,minmax(72px,1fr))]",
  12: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(12,minmax(72px,1fr))]",
  13: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(13,minmax(72px,1fr))]",
  14: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(14,minmax(72px,1fr))]",
  15: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(15,minmax(72px,1fr))]",
  16: "grid items-stretch gap-1.5 grid-cols-[96px_repeat(16,minmax(72px,1fr))]",
};

const MATRIX_CELL = {
  0: "bg-sand-2 text-sidebar",
  10: "bg-[color-mix(in_srgb,#1d6b64_10%,#f6f1e8)] text-sidebar",
  20: "bg-[color-mix(in_srgb,#1d6b64_20%,#f6f1e8)] text-sidebar",
  30: "bg-[color-mix(in_srgb,#1d6b64_30%,#f6f1e8)] text-sidebar",
  40: "bg-[color-mix(in_srgb,#1d6b64_40%,#f6f1e8)] text-sidebar",
  50: "bg-[color-mix(in_srgb,#1d6b64_50%,#f6f1e8)] text-sidebar",
  60: "bg-[color-mix(in_srgb,#1d6b64_60%,#f6f1e8)] text-sidebar",
  70: "bg-[color-mix(in_srgb,#1d6b64_70%,#f6f1e8)] text-cream",
  80: "bg-[color-mix(in_srgb,#1d6b64_80%,#f6f1e8)] text-cream",
  90: "bg-[color-mix(in_srgb,#1d6b64_90%,#f6f1e8)] text-cream",
  100: "bg-teal text-cream",
};

const PILL_GOOD = new Set(["READY", "PASS", "COMPLETED", "VALIDATED", "LOW", "OK", "INSPECTED", "MANIFEST_ACCEPTED", "AUTO", "CONFIRMED"]);
const PILL_WARN = new Set(["WARNING", "PARTIAL", "MEDIUM", "CANDIDATE", "RUNNING", "QUEUED", "VALIDATED-WITH-WARNING", "MANIFEST_DRAFT", "INGESTING", "AMBIGUOUS"]);
const PILL_BAD = new Set(["FAIL", "FAILED", "HIGH", "REVALIDATION-REQUIRED", "CHANGED", "UNMAPPED", "CONFLICT"]);
const PILL_NEUTRAL = new Set(["INCOMPATIBLE", "ARCHIVED", "UNKNOWN", "REGISTERED", "IGNORE"]);

export function cn(...parts) {
  return parts.filter(Boolean).join(" ");
}

function scoreStep(value, lowerIsBetter) {
  const number = Number(value);
  if (!Number.isFinite(number)) return -1;
  const bounded = Math.min(1, Math.max(0, number));
  const score = lowerIsBetter ? 1 - bounded : bounded;
  return Math.round(score * (SCORE_TEXT.length - 1));
}

export function scoreTextClass(value, lowerIsBetter = false) {
  const step = scoreStep(value, lowerIsBetter);
  return step < 0 ? "text-muted" : SCORE_TEXT[step];
}

export function scoreBarClass(value, lowerIsBetter = false) {
  const step = scoreStep(value, lowerIsBetter);
  return step < 0 ? "bg-muted" : SCORE_BG[step];
}

export function metricTextClass(key, value) {
  return scoreTextClass(value, LOWER_IS_BETTER.has(key));
}

export function meterClass(percent) {
  const value = Number(percent);
  if (!Number.isFinite(value)) return METER[0];
  const step = Math.round(Math.min(100, Math.max(0, value)) / 5) * 5;
  return METER[step];
}

export function matrixGridClass(size) {
  const count = Math.min(16, Math.max(1, Number(size) || 1));
  return MATRIX_GRID[count];
}

export function matrixCellClass(count, max) {
  const ratio = max > 0 ? Number(count) / max : 0;
  const step = Math.round(Math.min(1, Math.max(0, ratio)) * 10) * 10;
  return MATRIX_CELL[step];
}

export function pillClass(value) {
  const token = String(value || "UNKNOWN").replace(/\s+/g, "-").toUpperCase();
  const base = "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs";
  if (PILL_GOOD.has(token)) return `${base} bg-mint text-teal-ink`;
  if (PILL_WARN.has(token)) return `${base} bg-warn-bg text-warn-ink`;
  if (PILL_BAD.has(token)) return `${base} bg-bad-bg text-bad`;
  if (PILL_NEUTRAL.has(token)) return `${base} bg-slate-bg text-slate-ink`;
  return `${base} bg-sand text-ink`;
}

export function timelineDotClass(tone) {
  const color = tone === "bad" ? "bg-bad" : tone === "warn" ? "bg-clay" : "bg-teal";
  return `mt-1.5 size-2.5 shrink-0 rounded-full ${color}`;
}

const surface = "rounded-[18px] border border-line bg-card shadow-card";

export const shell = "grid min-h-screen grid-cols-1 min-[981px]:grid-cols-[232px_1fr]";
export const aside = "relative flex h-auto flex-col overflow-auto bg-sidebar px-4 py-[22px] text-cream min-[981px]:sticky min-[981px]:top-0 min-[981px]:h-screen";
export const brand = "mb-[22px] flex items-center gap-3";
export const brandTitle = "block font-display text-xl font-[650]";
export const brandTag = "text-sidebar-muted";
export const mark = "grid size-[38px] place-items-center rounded-xl bg-clay font-display text-white";
export const nav = "flex flex-1 flex-col gap-1";
export const navLink = "flex items-center gap-2.5 rounded-[10px] px-2.5 py-2 text-sidebar-text no-underline hover:bg-sidebar-hover hover:text-white aria-[current=page]:bg-sidebar-hover aria-[current=page]:text-white";
export const workspace = "flex min-w-0 flex-col";
export const topbar = "sticky top-0 z-[5] flex justify-end bg-paper px-8 pt-4 pb-3 max-[980px]:px-[18px] max-[980px]:py-3";
export const mainPane = "px-8 pt-7 pb-16 max-[980px]:p-[18px]";
export const accountCard = "flex items-center gap-3 rounded-2xl border border-line bg-card py-2 pr-2.5 pl-3 shadow-card max-[980px]:w-full max-[980px]:flex-wrap";
export const avatar = "grid size-[38px] place-items-center rounded-full bg-teal text-[13px] font-[650] text-white";
export const who = "flex min-w-0 flex-col leading-tight";
export const whoName = "text-sm";
export const whoEmail = "truncate text-xs text-muted";
export const driveChip = "inline-flex items-center gap-1.5 rounded-full bg-sand px-2 py-1 text-xs whitespace-nowrap text-muted";
export const driveChipOn = "inline-flex items-center gap-1.5 rounded-full bg-mint px-2 py-1 text-xs whitespace-nowrap text-teal-ink";
export const withIcon = "inline-flex items-center gap-2";
export const btnPrimary = "inline-flex items-center gap-2 rounded-full border border-transparent bg-teal px-3.5 py-[9px] text-white no-underline hover:bg-teal-deep";
export const btnGhost = "inline-flex items-center gap-2 rounded-full border border-ghost-border bg-transparent px-3.5 py-[9px] hover:bg-sand-2";
export const btnGhostCompact = "inline-flex items-center gap-2 rounded-full border border-ghost-border bg-transparent px-3 py-[7px] hover:bg-sand-2";
export const pageHead = "mb-[18px] flex items-end justify-between gap-4";
export const leadText = "-mt-1.5 mb-[18px] max-w-[62ch] text-[17px] text-label";
export const authLead = "mb-[18px] max-w-[62ch] text-base text-label";
export const kicker = "mb-1 text-xs tracking-[0.14em] text-kicker uppercase";
export const sectionGap = "mt-[22px]";
export const card = `${surface} px-[18px] py-4`;
export const tableWrap = `${surface} overflow-auto px-[18px] py-4`;
export const row = "flex flex-wrap items-end gap-2.5";
export const muted = "text-muted";
export const loading = "flex items-center gap-2 py-3 text-muted";
export const loadingBar = "fixed inset-x-0 top-0 z-40 h-1 bg-teal animate-pulse";
export const empty = "p-[18px] text-muted";
export const grid = "grid gap-3.5";
export const stats = "grid-cols-1 min-[981px]:grid-cols-4";
export const cards2 = "grid-cols-1 min-[981px]:grid-cols-[1.2fr_0.8fr]";
export const statValue = "block font-display text-[34px] font-[650]";
export const statLabel = "text-muted";
export const featureStatValue = "block font-display text-[26px] font-[650] [overflow-wrap:anywhere]";
export const homeStats = "grid grid-cols-1 gap-3.5 min-[981px]:grid-cols-4";
export const homeStat = "min-h-[148px] rounded-[18px] border border-line bg-card p-4";
export const homeStatValue = "block font-display text-4xl leading-none";
export const homeIcon = "mb-3 grid size-9 place-items-center rounded-xl bg-teal-soft text-teal";
export const homeSteps = "grid grid-cols-1 gap-3 min-[981px]:grid-cols-4";
export const homeStep = "flex min-h-[180px] flex-col gap-2 rounded-[18px] border border-line bg-card p-4 text-teal no-underline hover:-translate-y-0.5 hover:border-teal";
export const homeStepIndex = "grid size-6 place-items-center rounded-full bg-sidebar text-xs text-cream";
export const homeSplit = "mt-[22px] grid grid-cols-1 gap-3.5 min-[981px]:grid-cols-2";
export const homeCardHead = "flex items-baseline justify-between gap-3 [&_h2]:mb-3 [&_a]:text-sm [&_a]:text-teal";
export const homeRow = "flex items-center justify-between gap-3 border-t border-line-soft py-2.5 no-underline [&_strong]:block [&_small]:block [&_small]:text-xs [&_small]:text-muted";
export const homeScore = "min-w-[52px] text-right font-display text-xl";
export const homeNote = "mt-3.5 border-t border-line-soft pt-3 [&_a]:text-teal";
export const timeline = "m-0 grid list-none gap-3 p-0 [&_li]:flex [&_li]:items-start [&_li]:gap-3 [&_strong]:block [&_small]:text-muted";
export const checks = "mt-2.5 flex flex-wrap gap-3 [&_label]:flex-row [&_label]:items-center";
export const signalBoard = "mt-3.5 grid grid-rows-[repeat(auto-fit,minmax(420px,1fr))] gap-3.5";
export const signalCard = "[&_h3]:mb-1 [&_h3]:text-xl";
export const chartBlock = "mt-3.5";
export const pipelineList = "grid gap-2.5";
export const pipelineCard = `${surface} overflow-hidden p-0`;
export const pipelineToggle = "flex w-full items-center justify-between gap-3 bg-transparent px-4 py-3.5 text-left [&_strong]:block [&_strong]:text-base [&_small]:text-muted [&_span:last-child]:text-muted";
export const pipelineSteps = "m-0 grid list-none gap-2 px-4 pb-4 [&_li]:grid [&_li]:grid-cols-1 [&_li]:gap-3 [&_li]:rounded-xl [&_li]:bg-sand-2 [&_li]:px-3 [&_li]:py-2.5 min-[981px]:[&_li]:grid-cols-[210px_1fr] [&_li_span]:flex [&_li_span]:items-center [&_li_span]:gap-2 [&_li_span]:text-muted";
export const modalBackdrop = "fixed inset-0 z-30 grid place-items-center bg-[rgba(20,33,30,0.46)] p-6";
export const modal = "max-h-[min(720px,calc(100vh-48px))] w-full max-w-[560px] overflow-auto rounded-[18px] border border-line bg-card p-[18px] shadow-modal";
export const modalHead = "flex items-start justify-between gap-3 [&_h2]:mb-1";
export const modalActions = "mt-3.5 flex justify-end gap-2";
export const crumbs = "my-3 flex flex-wrap gap-1.5 [&_button]:rounded-full [&_button]:border [&_button]:border-line [&_button]:bg-sand-2 [&_button]:px-2.5 [&_button]:py-1";
export const folderList = "my-2 flex max-h-[220px] flex-col gap-1 overflow-auto [&_button]:flex [&_button]:items-center [&_button]:gap-2 [&_button]:rounded-[10px] [&_button]:border [&_button]:border-line [&_button]:bg-white [&_button]:px-2.5 [&_button]:py-2 [&_button]:text-left";
export const scoreGrid = "mt-3.5 grid grid-cols-1 gap-3.5 min-[981px]:grid-cols-2";
export const qualityList = "my-3 grid gap-2.5";
export const qualityLabel = "mb-1 flex justify-between gap-3 text-[13px]";
export const groupTrack = "mt-2.5 h-2 overflow-hidden rounded-full bg-line-soft";
export const fieldIcon = "relative block [&_svg]:pointer-events-none [&_svg]:absolute [&_svg]:top-1/2 [&_svg]:left-2.5 [&_svg]:-translate-y-1/2 [&_svg]:text-muted [&_input]:w-full [&_input]:pl-8";
export const featureStats = "grid grid-cols-1 gap-3.5 min-[981px]:grid-cols-3";
export const groupGrid = "grid grid-cols-1 gap-2.5 min-[981px]:grid-cols-4";
export const groupCard = "rounded-[14px] border border-line bg-card p-3 text-left [&_strong]:block [&_strong]:font-display [&_strong]:text-[28px]";
export const groupCardActive = "rounded-[14px] border border-teal bg-card p-3 text-left shadow-[inset_0_0_0_1px_#1d6b64] [&_strong]:block [&_strong]:font-display [&_strong]:text-[28px]";
export const featureLayout = "grid grid-cols-1 gap-4 min-[981px]:grid-cols-[280px_1fr]";
export const featureList = "mt-2 flex max-h-[420px] flex-col gap-1.5 overflow-auto";
export const featureButton = "rounded-[14px] border border-line bg-card p-3 text-left [&_span]:block [&_span]:leading-snug";
export const featureButtonActive = "rounded-[14px] border border-teal bg-card p-3 text-left shadow-[inset_0_0_0_1px_#1d6b64] [&_span]:block [&_span]:leading-snug";
export const metricGrid = "grid grid-cols-1 gap-2.5 min-[981px]:grid-cols-3 [&_div]:rounded-xl [&_div]:bg-sand-2 [&_div]:px-3 [&_div]:py-2.5 [&_span]:block [&_span]:text-xs [&_span]:text-muted [&_strong]:font-display [&_strong]:text-[22px]";
export const jsonEditor = "relative min-h-[320px] overflow-hidden rounded-[10px] border border-input bg-white";
export const jsonLayer = "pointer-events-none absolute inset-0 m-0 overflow-hidden p-2.5 font-mono text-[13px] leading-normal [tab-size:2] wrap-break-word whitespace-pre-wrap text-ink";
export const jsonInput = "relative min-h-[320px] w-full resize-y border-0 bg-transparent p-2.5 font-mono text-[13px] leading-normal [tab-size:2] wrap-break-word whitespace-pre-wrap text-transparent caret-ink";
export const matrixWrap = "w-full max-w-[640px] overflow-x-auto";
export const matrixCaption = "mb-2 text-[13px] text-muted min-[981px]:ml-24";
export const matrixAxis = "grid place-items-center text-center text-xs text-muted";
export const matrixCell = "grid aspect-square min-h-16 place-items-center rounded-xl font-display text-[22px]";
export const lineageBoard = "overflow-x-auto rounded-[18px] border border-line bg-sand-2";
const lineageNodeBase = "absolute z-10 flex flex-col justify-between gap-1 rounded-2xl border bg-card p-3 no-underline shadow-card hover:border-teal [&_small]:flex [&_small]:items-center [&_small]:gap-1.5 [&_small]:text-xs [&_small]:text-muted [&_span]:text-xs [&_span]:text-teal [&_strong]:line-clamp-2 [&_strong]:font-display [&_strong]:text-lg [&_strong]:leading-tight";
export const lineageNode = `${lineageNodeBase} border-line`;
export const lineageNodeActive = `${lineageNodeBase} border-teal ring-2 ring-teal`;
export const impactGrid = "mt-3.5 grid grid-cols-1 gap-3 min-[981px]:grid-cols-3 [&_article]:rounded-[14px] [&_article]:bg-sand-2 [&_article]:p-3 [&_h3]:mb-2 [&_h3]:text-lg [&_ul]:m-0 [&_ul]:grid [&_ul]:list-none [&_ul]:gap-2 [&_ul]:p-0 [&_a]:font-semibold [&_a]:no-underline [&_small]:block [&_small]:text-muted";
export const authScreen = "grid min-h-screen place-items-center p-6";
export const authCard = "w-full max-w-[440px] rounded-[18px] border border-line bg-card p-7";
export const textLink = "text-teal";
export const toaster = "pointer-events-none fixed right-5 bottom-5 z-50 flex w-[min(380px,calc(100vw-32px))] flex-col gap-2.5";
export const toast = "pointer-events-auto flex animate-toast-in items-start gap-2.5 rounded-[14px] border border-line border-l-4 border-l-teal bg-card p-3 shadow-toast [&_p]:m-0 [&_p]:flex-1 [&_button]:border-0 [&_button]:bg-transparent [&_button]:p-0 [&_button]:text-muted";
export const toastError = "pointer-events-auto flex animate-toast-in items-start gap-2.5 rounded-[14px] border border-line border-l-4 border-l-bad bg-card p-3 shadow-toast [&_p]:m-0 [&_p]:flex-1 [&_button]:border-0 [&_button]:bg-transparent [&_button]:p-0 [&_button]:text-muted";
export const toastConfirm = "pointer-events-auto flex animate-toast-in items-start gap-2.5 rounded-[14px] border border-line border-l-4 border-l-warn-ink bg-card p-3 shadow-toast";
export const toastYes = "inline-flex items-center rounded-full border border-transparent bg-teal px-3 py-1.5 text-sm text-white hover:bg-teal-deep";
export const toastNo = "inline-flex items-center rounded-full border border-ghost-border bg-transparent px-3 py-1.5 text-sm hover:bg-sand-2";
