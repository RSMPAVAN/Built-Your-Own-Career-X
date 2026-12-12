// Top bar (§20.1): live/reconnecting indicator, running RunPod pods (red when running) and today's spend vs cap.
import { Cpu, Keyboard, Moon, Sun } from "lucide-react";
import { Link } from "react-router";
import { useHealth } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatUsd } from "@/lib/format";
import { useLive } from "@/lib/live";
import type { StreamStatus } from "@/api/sse";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

export function LiveIndicator({ status: forced }: { status?: StreamStatus } = {}) {
  const live = useLive();
  const status = forced ?? live.status;
  const label = status === "live" ? "Live" : status === "connecting" ? "Connecting…" : "Reconnecting…";
  return (
    <span role={forced ? undefined : "status"} aria-live={forced ? undefined : "polite"} className="inline-flex items-center gap-1.5 text-xs" data-testid="live-indicator" data-status={status}>
      <span aria-hidden className={cn("size-2 rounded-full", status === "live" ? "bg-state-running" : "bg-state-gpu motion-safe:animate-pulse")} />
      <span className={status === "live" ? "text-muted-foreground" : "text-warn"}>{label}</span>
    </span>
  );
}

export function SpendMeter({ today, cap }: { today: number; cap: number }) {
  const pct = Math.min(100, (today / cap) * 100);
  const tone = pct >= 100 ? "bg-destructive" : pct >= 80 ? "bg-state-gpu" : "bg-state-done";
  return (
    <span className="inline-flex items-center gap-2 text-xs">
      <span className="text-muted-foreground max-sm:sr-only">Today</span>
      <span className="tnum">
        {formatUsd(today)} <span className="text-muted-foreground">/ {formatUsd(cap)}</span>
      </span>
      <span className="h-1.5 w-14 overflow-hidden rounded-full bg-muted max-sm:hidden" role="meter" aria-valuemin={0} aria-valuemax={cap} aria-valuenow={today} aria-label="Spend today vs daily cap">
        <span className={cn("block h-full rounded-full", tone)} style={{ width: `${pct}%` }} />
      </span>
    </span>
  );
}

export function TopBar({ onShortcuts }: { onShortcuts: () => void }) {
  const health = useHealth();
  const { theme, toggle } = useTheme();
  const pods = health.data?.running_pods ?? [];
  return (
    <header className="sticky top-0 z-20 flex h-12 shrink-0 items-center gap-2 border-b bg-background/95 px-3 supports-[backdrop-filter]:bg-background/90">
      <SidebarTrigger className="-ml-1" aria-label="Toggle sidebar" />
      <Separator orientation="vertical" className="mr-1 data-[orientation=vertical]:h-4" />
      <LiveIndicator />
      <div className="ml-auto flex items-center gap-3">
        {health.isPending ? (
          <Skeleton className="h-4 w-40" />
        ) : health.data ? (
          <>
            <Tooltip>
              <TooltipTrigger asChild>
                <Link
                  to="/system"
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-xs hover:bg-accent",
                    pods.length ? "text-destructive" : "text-muted-foreground",
                  )}
                  aria-label={`${pods.length} RunPod pod${pods.length === 1 ? "" : "s"} running`}
                >
                  <Cpu aria-hidden className="size-3.5" />
                  <span className="tnum">{pods.length}</span>
                  <span className="max-sm:sr-only">{pods.length === 1 ? "pod running" : "pods running"}</span>
                </Link>
              </TooltipTrigger>
              <TooltipContent>
                {pods.length ? pods.map((p) => `${p.gpu} · ${formatUsd(p.cost_so_far_usd)} so far`).join("\n") : "No pods running"}
              </TooltipContent>
            </Tooltip>
            <SpendMeter today={health.data.spend_today_usd} cap={health.data.spend_cap_usd} />
          </>
        ) : (
          <span className="text-xs text-destructive">Health unavailable</span>
        )}
        <Button variant="ghost" size="icon-sm" onClick={onShortcuts} aria-label="Keyboard shortcuts" className="max-sm:hidden">
          <Keyboard aria-hidden />
        </Button>
        <Button variant="ghost" size="icon-sm" onClick={toggle} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}>
          {theme === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />}
        </Button>
      </div>
    </header>
  );
}
