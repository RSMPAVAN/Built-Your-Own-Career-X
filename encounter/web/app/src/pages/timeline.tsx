// Episode timeline (§14.6 page 3, main screen): live SSE feed, filters by stage/type/actor/episode,
// event detail with JSON payload and inline artifact previews; stage bar on top. Filters live in the URL.
import {
  getCoreRowModel, getFilteredRowModel, useReactTable, type ColumnDef, type ColumnFiltersState, type FilterFn,
} from "@tanstack/react-table";
import { ArrowRight, Activity, Search, X } from "lucide-react";
import { useCallback, useMemo, useRef } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useEpisode, useEpisodes, useEvents } from "@/api/queries";
import type { Actor, Event } from "@/api/types";
import { PIPELINE, isGateId } from "@/api/types";
import { EventDetail } from "@/components/app/event-detail";
import { EventRow, progressOf } from "@/components/app/event-row";
import { PageHeader } from "@/components/app/page";
import { StageBar, StageLegend } from "@/components/app/stage-bar";
import { StateBadge } from "@/components/app/state";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useMediaQuery } from "@/hooks/use-media";
import { formatUsd, istDay, istDayHeading, stageLabel } from "@/lib/format";
import { Fragment } from "react";
import { useLive } from "@/lib/live";
import { useJK } from "@/lib/shortcuts";

const TYPE_GROUPS: [string, string][] = [
  ["stage", "Stage"], ["gate", "Gate"], ["claude", "Claude"], ["gpu", "GPU"], ["cost", "Cost"],
  ["manual", "Manual"], ["review", "Review"], ["qa", "QA"], ["data", "Handoff"], ["graph", "Graph"], ["episode", "Episode"],
];
const ALL = "all";

const textFilter: FilterFn<Event> = (row, _id, value: string) => {
  const e = row.original;
  return `${e.summary} ${e.type} ${e.stage ?? ""} ${e.episode_id ?? ""}`.toLowerCase().includes(value.toLowerCase());
};

const columns: ColumnDef<Event>[] = [
  { id: "stage", accessorFn: (e) => e.stage ?? "", filterFn: "equals" },
  { id: "type", accessorFn: (e) => e.type.split(".")[0], filterFn: "equals" },
  { id: "actor", accessorFn: (e) => e.actor, filterFn: "equals" },
  { id: "text", accessorFn: (e) => e.summary, filterFn: textFilter },
];

export default function TimelinePage() {
  const { id: episodeId = null } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const wide = useMediaQuery("(min-width: 1024px)");
  const events = useEvents(episodeId);
  const episodes = useEpisodes();
  const episode = useEpisode(episodeId ?? "");
  const { fresh } = useLive();
  const mountedAt = useRef(Date.now());

  const stage = params.get("stage") ?? ALL;
  const type = params.get("type") ?? ALL;
  const actor = params.get("actor") ?? ALL;
  const q = params.get("q") ?? "";
  const selectedId = params.get("event");

  const setParam = useCallback(
    (key: string, value: string | null) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p);
          if (!value || value === ALL) n.delete(key);
          else n.set(key, value);
          return n;
        },
        { replace: key !== "event" },
      ),
    [setParams],
  );

  const columnFilters = useMemo<ColumnFiltersState>(() => {
    const f: ColumnFiltersState = [];
    if (stage !== ALL) f.push({ id: "stage", value: stage });
    if (type !== ALL) f.push({ id: "type", value: type });
    if (actor !== ALL) f.push({ id: "actor", value: actor });
    if (q) f.push({ id: "text", value: q });
    return f;
  }, [stage, type, actor, q]);

  const table = useReactTable({
    data: events.data ?? [],
    columns,
    state: { columnFilters },
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getRowId: (e) => e.id,
  });
  const rows = table.getRowModel().rows.map((r) => r.original);
  const loaded = rows.find((e) => e.id === selectedId) ?? (events.data ?? []).find((e) => e.id === selectedId) ?? null;
  // Deep links (e.g. the Sheets "Event ID" column) may point at an event outside the loaded page.
  const single = useQuery({
    queryKey: ["event", selectedId],
    queryFn: ({ signal }) => api.event(selectedId!, signal),
    enabled: !!selectedId && !!events.data && !loaded,
    staleTime: Infinity,
  });
  const selected = loaded ?? single.data ?? null;
  const filtered = columnFilters.length > 0;

  const rowRefs = useRef(new Map<string, HTMLButtonElement>());
  const selRef = useRef(selectedId);
  selRef.current = selectedId;
  const move = useCallback(
    (d: 1 | -1) => {
      if (!rows.length) return;
      const i = rows.findIndex((e) => e.id === selRef.current);
      const next = rows[Math.max(0, Math.min(rows.length - 1, i < 0 ? 0 : i + d))];
      selRef.current = next.id; // keypresses faster than a render still advance
      setParam("event", next.id);
      const el = rowRefs.current.get(next.id);
      el?.focus({ preventScroll: true });
      el?.scrollIntoView({ block: "nearest" });
    },
    [rows, setParam],
  );
  useJK(move);

  const stagesInFeed = useMemo(() => {
    const present = new Set((events.data ?? []).map((e) => e.stage).filter(Boolean) as string[]);
    return PIPELINE.filter((s) => present.has(s));
  }, [events.data]);

  const latestGpu = episodeId ? (events.data ?? []).find((e) => e.type === "gpu.progress") : undefined;
  const ep = episode.data;
  const showProgress = ep?.state === "waiting_gpu" && latestGpu;

  const detail = selected && <EventDetail event={selected} />;

  return (
    <div className="space-y-4">
      <PageHeader
        className="pb-0"
        title={episodeId ? (ep?.guest_name ?? <Skeleton className="h-6 w-48" />) : "Timeline"}
        description={episodeId ? <span className="font-mono text-xs" translate="no">{episodeId}</span> : "Every event from every episode, live."}
        actions={
          <>
            <Select value={episodeId ?? ALL} onValueChange={(v) => navigate(v === ALL ? `/timeline?${params}` : `/episodes/${v}?${params}`)}>
              <SelectTrigger size="sm" className="w-56 text-[13px]" aria-label="Episode">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All episodes</SelectItem>
                {episodes.data?.map((e) => (
                  <SelectItem key={e.id} value={e.id}>{e.guest_name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            {ep && isGateId(ep.stage) && ep.waiting_on === "owner" && (
              <Button asChild size="sm" className="bg-gold text-gold-foreground hover:bg-gold/90">
                <Link to={`/episodes/${ep.id}/gates/${ep.stage}`}>Open {stageLabel(ep.stage)} <ArrowRight aria-hidden /></Link>
              </Button>
            )}
          </>
        }
      />

      {episodeId && episode.isError && <ErrorState error={episode.error} onRetry={() => episode.refetch()} title="Couldn't load this episode" />}
      {ep && (
        <section aria-label="Stage bar" className="space-y-2 rounded-lg border bg-card p-4">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
            <StateBadge state={ep.state} />
            <span><span className="text-muted-foreground">Now </span>{stageLabel(ep.stage)}</span>
            <span><span className="text-muted-foreground">Cost </span><span className="tnum">{formatUsd(ep.cost_usd)}</span></span>
          </div>
          <StageBar stages={ep.stages} episodeId={ep.id} />
          <StageLegend />
          {showProgress && (
            <div className="space-y-1 pt-1">
              <div className="flex justify-between text-xs">
                <span>{latestGpu.summary}</span>
                <span className="tnum text-muted-foreground">{progressOf(latestGpu)}%</span>
              </div>
              <Progress value={progressOf(latestGpu) ?? 0} aria-label="GPU batch progress" className="h-1.5" />
            </div>
          )}
        </section>
      )}

      <div role="search" aria-label="Filter events" className="flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input data-search type="search" name="q" autoComplete="off" aria-label="Search events" placeholder="Search events…" value={q} onChange={(e) => setParam("q", e.target.value)} className="h-8 w-52 pl-8 text-[13px]" />
        </div>
        <Select value={stage} onValueChange={(v) => setParam("stage", v)}>
          <SelectTrigger size="sm" className="w-44 text-[13px]" aria-label="Stage"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All stages</SelectItem>
            {stagesInFeed.map((s) => <SelectItem key={s} value={s}>{stageLabel(s)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={type} onValueChange={(v) => setParam("type", v)}>
          <SelectTrigger size="sm" className="w-36 text-[13px]" aria-label="Event type"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All types</SelectItem>
            <SelectGroup>
              <SelectLabel>Type</SelectLabel>
              {TYPE_GROUPS.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
            </SelectGroup>
          </SelectContent>
        </Select>
        <ToggleGroup type="single" variant="outline" size="sm" value={actor} onValueChange={(v) => setParam("actor", v || ALL)} aria-label="Actor">
          {([[ALL, "All"], ["user", "You"], ["claude", "Claude"], ["system", "System"], ["gpu", "GPU"]] as [Actor | "all", string][]).map(([v, l]) => (
            <ToggleGroupItem key={v} value={v} className="px-2.5 text-[13px]">{l}</ToggleGroupItem>
          ))}
        </ToggleGroup>
        {filtered && (
          <Button size="sm" variant="ghost" onClick={() => setParams(selectedId ? { event: selectedId } : {}, { replace: true })}>
            <X aria-hidden /> Clear
          </Button>
        )}
        <span className="tnum ml-auto text-xs text-muted-foreground" aria-live="polite">
          {events.data ? `${rows.length} of ${events.data.length} events` : ""}
        </span>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <section aria-label="Event feed" className="min-w-0">
          {events.isPending && <RowsSkeleton rows={8} />}
          {events.isError && <ErrorState error={events.error} onRetry={() => events.refetch()} title="Couldn't load events" />}
          {events.data && rows.length === 0 && (
            <EmptyState icon={<Activity className="size-5" />} title={filtered ? "No events match these filters" : "No events yet"} action={filtered ? <Button size="sm" variant="outline" onClick={() => setParams({}, { replace: true })}>Clear filters</Button> : undefined}>
              {filtered ? "Widen the filters or clear them." : "Events appear here the moment the graph starts."}
            </EmptyState>
          )}
          {rows.length > 0 && (
            <ol className="rounded-lg border bg-card p-1 [&>li+li:not(:has(>[data-day]))]:border-t" data-testid="event-feed">
              {rows.map((ev, i) => (
                <Fragment key={ev.id}>
                {(i === 0 || istDay(rows[i - 1].ts) !== istDay(ev.ts)) && (
                  <li className="sticky top-12 z-10 bg-card/95 px-2 pb-1 pt-3 text-xs font-medium text-muted-foreground" aria-hidden={false}>
                    {istDayHeading(ev.ts)}
                  </li>
                )}
                <li>
                  <EventRow
                    ref={(el) => {
                      if (el) rowRefs.current.set(ev.id, el);
                      else rowRefs.current.delete(ev.id);
                    }}
                    event={ev}
                    selected={ev.id === selectedId}
                    fresh={fresh.has(ev.id) && Date.parse(ev.ts) >= mountedAt.current - 2000}
                    showEpisode={!episodeId}
                    onSelect={() => setParam("event", ev.id === selectedId ? null : ev.id)}
                  />
                </li>
                </Fragment>
              ))}
            </ol>
          )}
        </section>
        {wide && (
          <aside aria-label="Event detail">
            <div className="sticky top-16 max-h-[calc(100vh-5rem)] overflow-auto rounded-lg border bg-card p-4">
              {detail ?? (
                <p className="text-[13px] text-muted-foreground">
                  Select an event to see its payload and artifacts. Use <kbd className="rounded border px-1 text-xs">j</kbd> and <kbd className="rounded border px-1 text-xs">k</kbd> to move.
                </p>
              )}
            </div>
          </aside>
        )}
      </div>
      {!wide && (
        <Sheet open={!!selected} onOpenChange={(o) => !o && setParam("event", null)}>
          <SheetContent side="bottom" className="max-h-[85vh] overflow-auto px-4 pb-6 overscroll-contain">
            <SheetHeader className="px-0">
              <SheetTitle>Event</SheetTitle>
              <SheetDescription className="sr-only">Payload and artifacts</SheetDescription>
            </SheetHeader>
            {detail}
          </SheetContent>
        </Sheet>
      )}
    </div>
  );
}
