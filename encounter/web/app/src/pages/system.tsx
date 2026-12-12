// System (§14.6 page 7, §23.3, §18.3): health, spend vs cap, running pods, GPU seconds, ElevenLabs
// credits, disk, slots per pool, Sheets backlog, spend per episode, last errors, channel metrics.
import { CircleAlert, CircleCheck, CircleX, Cpu } from "lucide-react";
import { Link } from "react-router";
import { useEpisodes, useHealth } from "@/api/queries";
import type { HealthCheck, Slot } from "@/api/types";
import { PageHeader } from "@/components/app/page";
import { EmptyState, ErrorState } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatInt, formatSeconds, formatUsd, stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

const CHECK: Record<HealthCheck["status"], { Icon: typeof CircleCheck; cls: string; label: string }> = {
  green: { Icon: CircleCheck, cls: "text-ok", label: "OK" },
  amber: { Icon: CircleAlert, cls: "text-warn", label: "Attention" },
  red: { Icon: CircleX, cls: "text-destructive", label: "Down" },
};

const POOL_LABEL: Record<string, string> = { claude: "Claude workers", mac_heavy: "Mac heavy jobs", mac_light: "Mac light jobs", gpu: "RunPod pods" };
const ELEVENLABS_STARTER = 30_000;

function Panel({ title, children, className, action }: { title: string; children: React.ReactNode; className?: string; action?: React.ReactNode }) {
  return (
    <section aria-label={title} className={cn("space-y-3 rounded-lg border bg-card p-4", className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-medium">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1 text-[13px]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="tnum text-right">{children}</dd>
    </div>
  );
}

function SlotRow({ name, slot }: { name: string; slot: Slot }) {
  const full = slot.used >= slot.total;
  return (
    <div className="flex items-center gap-3 py-1 text-[13px]">
      <span className="w-32 shrink-0 text-muted-foreground">{POOL_LABEL[name] ?? name}</span>
      <span className="flex gap-1" aria-hidden>
        {Array.from({ length: slot.total }, (_, i) => (
          <span key={i} className={cn("h-3 w-5 rounded-[3px] border", i < slot.used ? "border-transparent bg-state-running" : "bg-muted")} />
        ))}
      </span>
      <span className="tnum">{slot.used}/{slot.total} busy</span>
      <span className={cn("tnum ml-auto text-xs", slot.queue ? "text-foreground" : "text-muted-foreground")}>
        {slot.queue ? `${slot.queue} queued` : full ? "full" : "no queue"}
      </span>
    </div>
  );
}

export default function SystemPage() {
  const h = useHealth();
  const eps = useEpisodes();
  const d = h.data;
  if (h.isError) return <><PageHeader title="System" /><ErrorState error={h.error} onRetry={() => h.refetch()} title="Couldn't load health" /></>;
  if (!d) {
    return (
      <div>
        <PageHeader title="System" description="Loading…" />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-busy="true">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-44" />)}</div>
      </div>
    );
  }
  const spendPct = Math.min(100, (d.spend_today_usd / d.spend_cap_usd) * 100);
  const problems = d.checks.filter((c) => c.status !== "green").length;
  const m = d.metrics;
  const perEpisode = [...(eps.data ?? [])].sort((a, b) => b.cost_usd - a.cost_usd);
  return (
    <div>
      <PageHeader
        title="System"
        description={problems ? `${problems} check${problems > 1 ? "s" : ""} need attention.` : "All checks are green."}
        actions={<Badge variant="outline" className={cn("font-normal", d.sheets_behind ? "border-gold/60 bg-gold-soft text-gold-text" : "text-muted-foreground")}>Sheets mirror: {d.sheets_behind ? `${d.sheets_behind} behind` : "up to date"}</Badge>}
      />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Panel title="Health">
          <ul className="space-y-1.5">
            {d.checks.map((c) => {
              const s = CHECK[c.status];
              return (
                <li key={c.name} className="flex items-start gap-2 text-[13px]">
                  <s.Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", s.cls)} />
                  <span className="min-w-0 flex-1">
                    <span className="font-medium">{c.name}</span> <span className="sr-only">{s.label}</span>
                    <span className="block text-xs text-muted-foreground">{c.detail}</span>
                  </span>
                </li>
              );
            })}
          </ul>
        </Panel>

        <Panel title="Spend">
          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between text-[13px]">
              <span className="text-muted-foreground">Today vs daily cap</span>
              <span className="tnum">{formatUsd(d.spend_today_usd)} <span className="text-muted-foreground">/ {formatUsd(d.spend_cap_usd)}</span></span>
            </div>
            <Progress value={spendPct} aria-label="Spend today vs cap" className={cn("h-2", spendPct >= 80 && "[&>[data-slot=progress-indicator]]:bg-state-gpu")} />
            <p className="text-xs text-muted-foreground">GPU work stops at the cap; new batches wait for tomorrow.</p>
          </div>
          <dl className="divide-y">
            <Row label="This week">{formatUsd(d.spend_week_usd)}</Row>
            <Row label="GPU time today">{formatSeconds(d.gpu_seconds_today)}</Row>
            <Row label="ElevenLabs credits left">{d.elevenlabs_credits_left == null ? "Unknown" : `${formatInt(d.elevenlabs_credits_left)} of ${formatInt(ELEVENLABS_STARTER)}`}</Row>
            <Row label="Disk free">{d.disk_free_gb.toFixed(1)} GB</Row>
          </dl>
        </Panel>

        <Panel title="Running pods" action={d.running_pods.length > 0 && <Badge variant="outline" className="border-destructive/40 bg-danger-soft font-normal text-destructive">{d.running_pods.length} running</Badge>}>
          {d.running_pods.length ? (
            <ul className="space-y-2">
              {d.running_pods.map((p) => (
                <li key={p.id} className="rounded-md border border-destructive/40 bg-danger-soft p-3 text-[13px]">
                  <p className="flex items-center gap-2 font-medium text-destructive"><Cpu aria-hidden className="size-4" /> {p.gpu}</p>
                  <dl className="mt-1">
                    <Row label="Pod"><span className="font-mono" translate="no">{p.id}</span> · {p.provider === "runpod" ? "RunPod" : "Kaggle"}</Row>
                    <Row label="Episode">{p.episode_id ? <Link className="underline-offset-4 hover:underline" to={`/episodes/${p.episode_id}`}>{eps.data?.find((e) => e.id === p.episode_id)?.guest_name ?? p.episode_id}</Link> : "None"}</Row>
                    <Row label="Started"><Time iso={p.started_at} mode="relative" /></Row>
                    <Row label="Cost so far">{formatUsd(p.cost_so_far_usd)}</Row>
                  </dl>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[13px] text-muted-foreground">No pods running. Pods stop automatically when a job ends.</p>
          )}
          <p className="text-xs text-muted-foreground">Kill switch: <code className="font-mono">enc gpu stop-all</code></p>
        </Panel>

        <Panel title="Slots per pool">
          <div className="divide-y">{Object.entries(d.slots).map(([k, s]) => <SlotRow key={k} name={k} slot={s} />)}</div>
          <p className="text-xs text-muted-foreground">Set in <code className="font-mono">.env</code> as SLOTS_CLAUDE, SLOTS_MAC_HEAVY, SLOTS_MAC_LIGHT, SLOTS_GPU.</p>
        </Panel>

        <Panel title="Spend per episode">
          {perEpisode.length ? (
            <Table className="text-[13px]">
              <TableHeader><TableRow><TableHead className="h-8 text-xs">Episode</TableHead><TableHead className="h-8 text-xs">Stage</TableHead><TableHead className="h-8 text-right text-xs">Cost</TableHead></TableRow></TableHeader>
              <TableBody>
                {perEpisode.map((e) => (
                  <TableRow key={e.id}>
                    <TableCell className="py-1.5"><Link to={`/episodes/${e.id}`} className="underline-offset-4 hover:underline">{e.guest_name}</Link></TableCell>
                    <TableCell className="py-1.5 text-muted-foreground">{e.state === "done" ? "Released" : stageLabel(e.stage)}</TableCell>
                    <TableCell className="tnum py-1.5 text-right">{formatUsd(e.cost_usd)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : <Skeleton className="h-24" />}
        </Panel>

        <Panel title="Channel metrics (weekly, §18.3)">
          <dl className="divide-y">
            <Row label="Subscribers">{formatInt(m.subscribers ?? 0)}</Row>
            <Row label="Long-form watch hours">
              {formatInt(m.watch_hours ?? 0)} <span className="text-muted-foreground">/ 8,000</span>
              <Progress value={((m.watch_hours ?? 0) / 8000) * 100} aria-label="Watch hours toward 8,000" className="ml-auto mt-1.5 h-1.5 w-32" />
            </Row>
            <Row label="Shorts views">{formatInt(m.shorts_views ?? 0)}</Row>
            <Row label="Average view duration">{Math.floor((m.avg_view_duration_s ?? 0) / 60)}:{String(Math.round((m.avg_view_duration_s ?? 0) % 60)).padStart(2, "0")}</Row>
            <Row label="Shorts swipe-away rate">{(m.shorts_swipe_away_pct ?? 0).toFixed(1)}%</Row>
            <Row label="Instagram non-follower reach">{(m.ig_nonfollower_reach_pct ?? 0).toFixed(0)}%</Row>
          </dl>
        </Panel>

        <Panel title="Last errors" className="md:col-span-2 xl:col-span-3">
          {d.last_errors.length ? (
            <ul className="divide-y">
              {d.last_errors.map((e) => (
                <li key={e.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-[13px]">
                  <Time iso={e.ts} mode="relative" className="w-20 shrink-0 text-xs text-muted-foreground" />
                  <span className="font-mono text-xs text-destructive" translate="no">{e.type}</span>
                  <span className="min-w-0 basis-full sm:basis-0 sm:flex-1">{e.summary}</span>
                  {e.episode_id && <Link className="text-xs underline-offset-4 hover:underline" to={`/episodes/${e.episode_id}?event=${e.id}`}>Open in timeline</Link>}
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No errors in the last 24 hours" className="border-0 p-0" />
          )}
        </Panel>
      </div>
    </div>
  );
}
