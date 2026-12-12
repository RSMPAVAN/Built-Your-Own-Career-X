// One event in the live feed: time, actor, type, summary; status by icon + text, not colour alone.
import { Bot, Cpu, Server, User } from "lucide-react";
import { forwardRef } from "react";
import type { Actor, Event } from "@/api/types";
import { formatDuration, formatIstTime, formatRelative, stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

export const ACTOR_ICON: Record<Actor, typeof User> = { user: User, claude: Bot, system: Server, gpu: Cpu };
export const ACTOR_LABEL: Record<Actor, string> = { user: "You", claude: "Claude", system: "System", gpu: "GPU" };

export function progressOf(ev: Event): number | null {
  const pct = ev.payload?.pct;
  return typeof pct === "number" ? pct : null;
}

interface Props {
  event: Event;
  selected?: boolean;
  fresh?: boolean;
  showEpisode?: boolean;
  onSelect?: () => void;
}

export const EventRow = forwardRef<HTMLButtonElement, Props>(function EventRow({ event: ev, selected, fresh, showEpisode, onSelect }, ref) {
  const Icon = ACTOR_ICON[ev.actor];
  const pct = progressOf(ev);
  return (
    <button
      ref={ref}
      type="button"
      onClick={onSelect}
      aria-current={selected ? "true" : undefined}
      data-event-id={ev.id}
      className={cn(
        "group grid w-full grid-cols-[3.75rem_1fr] gap-x-3 rounded-md px-2 py-2 text-left text-[13px] transition-colors hover:bg-accent focus-visible:outline-offset-0 sm:grid-cols-[4.5rem_1fr]",
        selected && "bg-accent",
        fresh && "motion-safe:animate-slide-in [&>*]:motion-safe:animate-highlight",
      )}
    >
      <span className="tnum pt-px text-xs text-muted-foreground" title={formatRelative(ev.ts)}>
        {formatIstTime(ev.ts)}
      </span>
      <span className="min-w-0 space-y-1">
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <Icon aria-hidden className="size-3.5" />
            {ACTOR_LABEL[ev.actor]}
          </span>
          <span className="font-mono" translate="no">{ev.type}</span>
          {ev.stage && <span>{stageLabel(ev.stage)}</span>}
          {showEpisode && ev.episode_id && <span className="truncate" translate="no">{ev.episode_id}</span>}
          {ev.status !== "ok" && (
            <span className={cn("font-medium", ev.status === "error" ? "text-destructive" : "text-warn")}>{ev.status === "error" ? "Error" : "Warning"}</span>
          )}
          {ev.duration_ms != null && <span className="tnum">{formatDuration(ev.duration_ms)}</span>}
        </span>
        <span className="block text-foreground">{ev.summary}</span>
        {pct != null && (
          <span className="flex items-center gap-2" aria-label={`${pct}% done`}>
            <span className="h-1 w-40 max-w-full overflow-hidden rounded-full bg-muted">
              <span className="block h-full rounded-full bg-state-running" style={{ width: `${pct}%` }} />
            </span>
            <span className="tnum text-xs text-muted-foreground">{pct}%</span>
          </span>
        )}
      </span>
    </button>
  );
});
