// Stage bar (§14.6): every node and gate in graph order, coloured by state, labelled for screen readers.
import { Link } from "react-router";
import type { StageStatus } from "@/api/types";
import { isGateId } from "@/api/types";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { STATE_LABELS, stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";
import { STATE_STYLE } from "./state";

export function StageBar({ stages, episodeId, compact = false, className }: { stages: StageStatus[]; episodeId?: string; compact?: boolean; className?: string }) {
  const doneCount = stages.filter((s) => s.state === "done").length;
  return (
    <div className={cn("w-full", className)}>
      <ol className={cn("flex w-full items-center gap-0.5", compact ? "h-1.5" : "h-2.5")} aria-label={`Pipeline: ${doneCount} of ${stages.length} steps done`}>
        {stages.map((s) => {
          const gate = isGateId(s.stage);
          const label = `${stageLabel(s.stage)}: ${STATE_LABELS[s.state]}`;
          const seg = (
            <span
              className={cn(
                "block h-full w-full",
                gate ? "rounded-[2px]" : "rounded-[1px]",
                STATE_STYLE[s.state].dot,
                s.state === "running" && "motion-safe:animate-pulse",
              )}
            />
          );
          const linkable = gate && episodeId && s.state !== "todo" && !compact;
          return (
            <li key={s.stage} className={cn("h-full", gate ? "flex-[0.6]" : "flex-1")}>
              <Tooltip>
                <TooltipTrigger asChild>
                  {linkable ? (
                    <Link to={`/episodes/${episodeId}/gates/${s.stage}`} aria-label={label} className="block h-full focus-visible:outline-offset-1">
                      {seg}
                    </Link>
                  ) : (
                    <span className="block h-full" aria-label={label} role="img" tabIndex={compact ? -1 : 0}>
                      {seg}
                    </span>
                  )}
                </TooltipTrigger>
                <TooltipContent>{label}</TooltipContent>
              </Tooltip>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function StageLegend() {
  const order = ["done", "running", "waiting_owner", "waiting_claude", "waiting_gpu", "failed", "todo"] as const;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {order.map((s) => (
        <li key={s} className="flex items-center gap-1.5">
          <span aria-hidden className={cn("size-2 rounded-[2px]", STATE_STYLE[s].dot)} />
          {STATE_LABELS[s]}
        </li>
      ))}
    </ul>
  );
}
