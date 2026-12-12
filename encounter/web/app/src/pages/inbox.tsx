// Gate inbox (§23.3): every open gate and manual task across episodes, sorted by episode priority.
import { ArrowRight, Hand, Inbox, SquareCheckBig } from "lucide-react";
import { Link } from "react-router";
import { useEpisodes, useManualTasks, useOpenGates } from "@/api/queries";
import { PageHeader } from "@/components/app/page";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { stageLabel } from "@/lib/format";

interface Item {
  key: string;
  kind: "gate" | "manual";
  title: string;
  episodeId: string | null;
  priority: number;
  at: string;
  to: string;
  detail: string;
  quick?: boolean;
  status: string;
}

export default function InboxPage() {
  const gates = useOpenGates();
  const manual = useManualTasks();
  const eps = useEpisodes();
  const epById = new Map((eps.data ?? []).map((e) => [e.id, e]));
  const prio = (id: string | null) => (id ? epById.get(id)?.priority ?? 0 : 5); // owner chores without an episode come first

  const items: Item[] = [
    ...(gates.data ?? []).map((g) => ({
      key: `${g.episode_id}/${g.gate_id}`, kind: "gate" as const, title: g.name, episodeId: g.episode_id, priority: prio(g.episode_id),
      at: g.opened_at, to: `/episodes/${g.episode_id}/gates/${g.gate_id}`, quick: g.quick_accept_allowed,
      detail: `${g.options.length} options${g.status !== "open" ? ` · ${g.status}` : ""}`, status: g.status,
    })),
    ...(manual.data ?? []).filter((m) => m.status !== "approved").map((m) => ({
      key: m.id, kind: "manual" as const, title: m.title, episodeId: m.episode_id, priority: prio(m.episode_id), at: m.created_at,
      to: `/manual-tasks#${m.id}`, detail: `${m.kind === "nano_banana" ? "Nano Banana" : "Owner task"}${m.stage ? ` · ${stageLabel(m.stage)}` : ""}`,
      status: m.status,
    })),
  ].sort((a, b) => b.priority - a.priority || (a.at < b.at ? -1 : 1));

  const loading = gates.isPending || manual.isPending;
  const error = gates.error ?? manual.error;
  return (
    <div>
      <PageHeader title="Gate inbox" description="Everything waiting on you, across all episodes. Highest priority first." />
      {loading && <RowsSkeleton rows={4} />}
      {error && <ErrorState error={error} onRetry={() => { gates.refetch(); manual.refetch(); }} title="Couldn't load the inbox" />}
      {!loading && !error && items.length === 0 && (
        <EmptyState icon={<Inbox className="size-5" />} title="Nothing is waiting on you" action={<Button asChild size="sm" variant="outline"><Link to="/timeline">Watch the timeline</Link></Button>}>
          New gates and manual tasks show up here and as a notification the moment they open.
        </EmptyState>
      )}
      {items.length > 0 && (
        <ul className="divide-y rounded-lg border bg-card" data-testid="inbox">
          {items.map((it) => (
            <li key={it.key}>
              <Link to={it.to} className="group flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-accent focus-visible:outline-offset-[-2px]">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-md border bg-gold-soft text-gold-text" aria-hidden>
                  {it.kind === "gate" ? <SquareCheckBig className="size-4" /> : <Hand className="size-4" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{it.title}</span>
                    {it.kind === "gate" && it.quick && <Badge variant="outline" className="font-normal text-muted-foreground">Quick accept allowed</Badge>}
                    {it.status === "uploaded" && <Badge variant="outline" className="font-normal">Uploaded, needs approval</Badge>}
                  </span>
                  <span className="block truncate text-[13px] text-muted-foreground">
                    {it.episodeId ? epById.get(it.episodeId)?.guest_name ?? it.episodeId : "No episode"} · {it.detail}
                  </span>
                </span>
                <Time iso={it.at} mode="relative" className="text-xs text-muted-foreground" />
                <ArrowRight aria-hidden className="size-4 text-muted-foreground group-hover:text-foreground" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
