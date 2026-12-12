// Formatting: IST timestamps, relative time, USD, durations (spec §20.1: relative + absolute IST,
// tabular numbers). All formatting goes through Intl.
import { GATES, isGateId } from "@/api/types";

const TZ = "Asia/Kolkata";

const istDateTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});
const istTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});
const istDate = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, day: "numeric", month: "short", year: "numeric" });
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const int = new Intl.NumberFormat("en-IN");
const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto", style: "narrow" });

export function formatIst(iso: string): string {
  return `${istDateTime.format(new Date(iso))} IST`;
}
export function formatIstTime(iso: string): string {
  return istTime.format(new Date(iso));
}
export function formatIstDate(iso: string): string {
  return istDate.format(new Date(iso));
}

export function formatRelative(iso: string, now: number = Date.now()): string {
  const diff = (new Date(iso).getTime() - now) / 1000;
  const abs = Math.abs(diff);
  if (abs < 45) return diff <= 0 ? "just now" : "in a few sec";
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  return rtf.format(Math.round(diff / 86400), "day");
}

export function formatUsd(n: number): string {
  return usd.format(n);
}
export function formatInt(n: number): string {
  return int.format(n);
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "";
  if (ms < 1000) return `${ms} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} s`;
  const m = Math.floor(s / 60);
  const rest = Math.round(s % 60);
  if (m < 60) return `${m} min ${rest} s`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

export function formatSeconds(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min ${sec % 60} s`;
}

const STAGE_LABELS: Record<string, string> = {
  intake: "Intake",
  resolve_guest: "Guest resolver",
  research: "Research",
  slices: "Slices",
  script: "Script",
  script_qa: "Script QA",
  guest_look: "Guest look",
  voices: "Voices",
  studio_adapter: "Studio & wardrobe",
  shot_plan: "Shot plan",
  frames: "Frames",
  shot_gen: "Shot generation",
  qa: "QA",
  assemble: "Assembly",
  package: "Packaging",
  release: "Release",
};

export function stageLabel(id: string | null | undefined): string {
  if (!id) return "No stage";
  if (isGateId(id)) return GATES[id][0];
  return STAGE_LABELS[id] ?? id;
}

export const STATE_LABELS = {
  todo: "To do",
  running: "Running",
  waiting_owner: "Waiting for you",
  waiting_claude: "Waiting for Claude",
  waiting_gpu: "Rendering on GPU",
  done: "Done",
  failed: "Failed",
} as const;

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

const istDayKey = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });
const istDayLabel = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });

/** IST calendar day key (YYYY-MM-DD) for grouping. */
export function istDay(iso: string): string {
  return istDayKey.format(new Date(iso));
}

export function istDayHeading(iso: string, now: number = Date.now()): string {
  const d = istDay(iso);
  if (d === istDay(new Date(now).toISOString())) return "Today";
  if (d === istDay(new Date(now - 86_400_000).toISOString())) return "Yesterday";
  return istDayLabel.format(new Date(iso));
}
