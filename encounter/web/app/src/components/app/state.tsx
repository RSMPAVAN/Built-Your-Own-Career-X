// Stage state vocabulary: one colour + one shape per state, always with a text label (never colour alone).
import { Check, CircleDashed, Clock, Cpu, Loader, TriangleAlert, User } from "lucide-react";
import type { Episode, StageState } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { STATE_LABELS } from "@/lib/format";
import { cn } from "@/lib/utils";

export const STATE_STYLE: Record<StageState, { dot: string; badge: string; Icon: typeof Check }> = {
  todo: { dot: "bg-state-todo", badge: "border-border text-muted-foreground", Icon: CircleDashed },
  running: { dot: "bg-state-running", badge: "border-teal-text/30 bg-teal-soft text-teal-text", Icon: Loader },
  waiting_owner: { dot: "bg-state-owner", badge: "border-gold/60 bg-gold-soft text-gold-text", Icon: User },
  waiting_claude: { dot: "bg-state-claude", badge: "border-border bg-muted text-foreground", Icon: Clock },
  waiting_gpu: { dot: "bg-state-gpu", badge: "border-state-gpu/40 bg-warn-soft text-warn", Icon: Cpu },
  done: { dot: "bg-state-done", badge: "border-border text-muted-foreground", Icon: Check },
  failed: { dot: "bg-state-failed", badge: "border-destructive/40 bg-danger-soft text-destructive", Icon: TriangleAlert },
};

export function StateBadge({ state, className }: { state: StageState; className?: string }) {
  const s = STATE_STYLE[state];
  return (
    <Badge variant="outline" className={cn("gap-1 font-normal", s.badge, className)}>
      <s.Icon aria-hidden className={cn("size-3", state === "running" && "motion-safe:animate-spin [animation-duration:2.4s]")} />
      {STATE_LABELS[state]}
    </Badge>
  );
}

export function waitingLabel(ep: Pick<Episode, "waiting_on" | "state">): string {
  if (ep.waiting_on === "owner") return "You";
  if (ep.waiting_on === "claude") return "Claude";
  if (ep.waiting_on === "gpu") return "GPU";
  return ep.state === "done" ? "Nobody" : "Running";
}
