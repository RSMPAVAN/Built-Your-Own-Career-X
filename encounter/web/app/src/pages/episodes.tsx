// Episodes (§14.6 page 1, §23.3): one lane per episode with stage, waiting-on, ETA, last event and Run.
import { ArrowRight, Clapperboard, Play, Plus, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { useEpisodes, useRunEpisode } from "@/api/queries";
import type { Episode } from "@/api/types";
import { isGateId } from "@/api/types";
import { PageHeader } from "@/components/app/page";
import { StageBar } from "@/components/app/stage-bar";
import { StateBadge, waitingLabel } from "@/components/app/state";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatUsd, stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

const FORMAT_LABEL: Record<Episode["format"], string> = {
  classic_interview: "Classic interview",
  hot_seat: "Hot seat",
  myth_vs_fact: "Myth vs fact",
  viewer_questions: "Viewer questions",
  one_day: "One day",
};

function EpisodeLane({ ep }: { ep: Episode }) {
  const run = useRunEpisode();
  const atGate = ep.waiting_on === "owner" && isGateId(ep.stage);
  const onRun = () =>
    run.mutate(ep.id, {
      onSuccess: () => toast.success(`Run started for ${ep.guest_name}.`),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : "Run failed.", { description: e instanceof ApiError ? e.hint ?? undefined : undefined }),
    });
  return (
    <li className={cn("rounded-lg border bg-card p-4", atGate && "border-gold/70")}>
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <h2 className="text-base">
              <Link to={`/episodes/${ep.id}`} className="hover:underline underline-offset-4">{ep.guest_name}</Link>
            </h2>
            <span className="text-xs text-muted-foreground">{FORMAT_LABEL[ep.format]}</span>
          </div>
          <p className="font-mono text-xs text-muted-foreground" translate="no">{ep.id}</p>
        </div>
        <dl className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px]">
          <div>
            <dt className="sr-only">State</dt>
            <dd><StateBadge state={ep.state} /></dd>
          </div>
          <div className="flex gap-1.5">
            <dt className="text-muted-foreground">Waiting on</dt>
            <dd className={cn(ep.waiting_on === "owner" && "font-medium text-gold-text")}>{waitingLabel(ep)}</dd>
          </div>
          <div className="flex gap-1.5">
            <dt className="text-muted-foreground">ETA</dt>
            <dd>{ep.eta ? <Time iso={ep.eta} mode="relative" /> : <span className="text-muted-foreground">{ep.state === "done" ? "Released" : "—"}</span>}</dd>
          </div>
          <div className="flex gap-1.5">
            <dt className="text-muted-foreground">Cost</dt>
            <dd className="tnum">{formatUsd(ep.cost_usd)}</dd>
          </div>
        </dl>
        <div className="flex items-center gap-2">
          {atGate ? (
            <Button asChild size="sm" className="bg-gold text-gold-foreground hover:bg-gold/90">
              <Link to={`/episodes/${ep.id}/gates/${ep.stage}`}>
                Open {stageLabel(ep.stage)} <ArrowRight aria-hidden />
              </Link>
            </Button>
          ) : ep.state === "done" ? null : (
            <Button size="sm" variant="outline" onClick={onRun} disabled={run.isPending} aria-label={`Run ${ep.guest_name}`}>
              <Play aria-hidden /> {run.isPending ? "Starting…" : "Run"}
            </Button>
          )}
        </div>
      </div>
      <div className="mt-3 space-y-1.5">
        <div className="flex items-center justify-between text-xs">
          <span>
            {ep.state === "done" ? "Released" : <><span className="text-muted-foreground">Now: </span>{stageLabel(ep.stage)}</>}
          </span>
          <span className="tnum text-muted-foreground">
            {ep.stages.filter((s) => s.state === "done").length}/{ep.stages.length}
          </span>
        </div>
        <StageBar stages={ep.stages} episodeId={ep.id} />
      </div>
      {ep.last_event && (
        <p className="mt-3 flex min-w-0 gap-2 text-[13px]">
          <Time iso={ep.last_event.ts} mode="relative" className="shrink-0 text-muted-foreground" />
          <span className="truncate">{ep.last_event.summary}</span>
        </p>
      )}
    </li>
  );
}

export function EpisodesPage() {
  const q = useEpisodes();
  const [filter, setFilter] = useState("");
  const list = useMemo(
    () => (q.data ?? []).filter((e) => !filter || `${e.guest_name} ${e.id}`.toLowerCase().includes(filter.toLowerCase())),
    [q.data, filter],
  );
  const waiting = q.data?.filter((e) => e.waiting_on === "owner").length ?? 0;
  const active = q.data?.filter((e) => e.state !== "done").length ?? 0;
  return (
    <div>
      <PageHeader
        title="Episodes"
        description={q.data ? `${active} in production · ${waiting} waiting for you` : "Loading…"}
        actions={
          <>
            <div className="relative">
              <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                data-search
                type="search"
                name="episode-filter"
                autoComplete="off"
                aria-label="Filter episodes"
                placeholder="Filter episodes…"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                className="h-8 w-48 pl-8 text-[13px]"
              />
            </div>
            <Button asChild size="sm">
              <Link to="/new"><Plus aria-hidden /> New episode</Link>
            </Button>
          </>
        }
      />
      {q.isPending && <RowsSkeleton rows={4} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} title="Couldn't load episodes" />}
      {q.data && list.length === 0 && (
        <EmptyState
          icon={<Clapperboard className="size-5" />}
          title={filter ? `No episode matches “${filter}”` : "No episodes yet"}
          action={filter ? <Button size="sm" variant="outline" onClick={() => setFilter("")}>Clear filter</Button> : <Button asChild size="sm"><Link to="/new">Start the first episode</Link></Button>}
        >
          {filter ? "Try a guest name or an episode id." : "Fill in a brief or speak it; only the guest's name is required."}
        </EmptyState>
      )}
      {list.length > 0 && <ul className="space-y-3">{list.map((ep) => <EpisodeLane key={ep.id} ep={ep} />)}</ul>}
    </div>
  );
}
