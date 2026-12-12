// Claude tasks (§14.6 page 5): the queue Claude Code works through (`enc claude next/done`).
import {
  flexRender, getCoreRowModel, getExpandedRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState,
} from "@tanstack/react-table";
import { Bot, ChevronRight } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useClaudeTasks, useEpisodes } from "@/api/queries";
import type { ClaudeTask, TaskState } from "@/api/types";
import { PageHeader } from "@/components/app/page";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

const STATUS: Record<TaskState, { label: string; cls: string }> = {
  pending: { label: "Pending", cls: "text-muted-foreground" },
  claimed: { label: "Working", cls: "border-teal-text/30 bg-teal-soft text-teal-text" },
  done: { label: "Done", cls: "text-muted-foreground" },
  failed: { label: "Failed", cls: "border-destructive/40 bg-danger-soft text-destructive" },
};

function Json({ value }: { value: unknown }) {
  return <pre className="max-h-64 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{JSON.stringify(value, null, 2)}</pre>;
}

export default function ClaudeTasksPage() {
  const q = useClaudeTasks();
  const eps = useEpisodes();
  const [params, setParams] = useSearchParams();
  const filter = (params.get("status") ?? "open") as "open" | "done" | "all";
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const name = (id: string) => eps.data?.find((e) => e.id === id)?.guest_name ?? id;

  const data = useMemo(
    () => (q.data ?? []).filter((t) => filter === "all" || (filter === "open" ? t.status === "pending" || t.status === "claimed" : t.status === "done" || t.status === "failed")),
    [q.data, filter],
  );

  const columns = useMemo<ColumnDef<ClaudeTask>[]>(
    () => [
      {
        id: "expand", header: () => <span className="sr-only">Details</span>,
        cell: ({ row }) => (
          <Button size="icon-xs" variant="ghost" onClick={row.getToggleExpandedHandler()} aria-expanded={row.getIsExpanded()} aria-label={`${row.getIsExpanded() ? "Hide" : "Show"} input and output for ${row.original.id}`}>
            <ChevronRight aria-hidden className={cn("transition-transform", row.getIsExpanded() && "rotate-90")} />
          </Button>
        ),
      },
      { accessorKey: "status", header: "Status", cell: ({ getValue }) => { const s = STATUS[getValue<TaskState>()]; return <Badge variant="outline" className={cn("font-normal", s.cls)}>{s.label}</Badge>; } },
      { accessorKey: "kind", header: "Kind", cell: ({ getValue }) => <span className="font-mono text-xs" translate="no">{getValue<string>()}</span> },
      { accessorKey: "agent", header: "Agent", cell: ({ getValue }) => getValue<string | null>() ? <span className="font-mono text-xs" translate="no">{getValue<string>()}</span> : <span className="text-muted-foreground">Any</span> },
      { accessorKey: "episode_id", header: "Episode", cell: ({ row }) => <Link className="hover:underline underline-offset-4" to={`/episodes/${row.original.episode_id}`}>{name(row.original.episode_id)}</Link> },
      { accessorKey: "stage", header: "Stage", cell: ({ getValue }) => stageLabel(getValue<string>()) },
      { accessorKey: "instructions", header: "Instructions", cell: ({ getValue }) => <span className="line-clamp-2 min-w-[16rem] whitespace-normal">{getValue<string>()}</span> },
      { accessorKey: "created_at", header: "Created", cell: ({ getValue }) => <Time iso={getValue<string>()} mode="relative" className="text-muted-foreground" /> },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [eps.data],
  );

  const table = useReactTable({
    data, columns, state: { sorting }, onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), getExpandedRowModel: getExpandedRowModel(),
    getRowCanExpand: () => true, getRowId: (t) => t.id,
  });

  const working = q.data?.filter((t) => t.status === "claimed").length ?? 0;
  const pending = q.data?.filter((t) => t.status === "pending").length ?? 0;
  return (
    <div>
      <PageHeader
        title="Claude tasks"
        description={q.data ? <>{working} being worked on · {pending} waiting for a worker. Workers run <code className="font-mono text-xs">enc claude next</code> and <code className="font-mono text-xs">enc claude done</code>.</> : "Loading…"}
        actions={
          <ToggleGroup type="single" variant="outline" size="sm" value={filter} onValueChange={(v) => v && setParams(v === "open" ? {} : { status: v }, { replace: true })} aria-label="Show">
            <ToggleGroupItem value="open" className="px-3 text-[13px]">Open</ToggleGroupItem>
            <ToggleGroupItem value="done" className="px-3 text-[13px]">Done</ToggleGroupItem>
            <ToggleGroupItem value="all" className="px-3 text-[13px]">All</ToggleGroupItem>
          </ToggleGroup>
        }
      />
      {q.isPending && <RowsSkeleton rows={5} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} title="Couldn't load Claude tasks" />}
      {q.data && data.length === 0 && (
        <EmptyState icon={<Bot className="size-5" />} title={filter === "open" ? "Claude's queue is empty" : "No tasks here"}>
          {filter === "open" ? "Tasks appear when a stage needs research, writing, a gate pick or a review." : "Switch to All to see every task."}
        </EmptyState>
      )}
      {data.length > 0 && (
        <div className="rounded-lg border bg-card">
          <Table className="text-[13px]">
            <TableHeader>
              {table.getHeaderGroups().map((hg) => (
                <TableRow key={hg.id}>
                  {hg.headers.map((h) => (
                    <TableHead key={h.id} className="h-9 text-xs font-medium text-muted-foreground">
                      {h.column.getCanSort() && h.column.id !== "expand" ? (
                        <button type="button" onClick={h.column.getToggleSortingHandler()} className="inline-flex items-center gap-1 hover:text-foreground" aria-label={`Sort by ${String(h.column.columnDef.header)}`}>
                          {flexRender(h.column.columnDef.header, h.getContext())}
                          {{ asc: "↑", desc: "↓" }[h.column.getIsSorted() as string] ?? null}
                        </button>
                      ) : flexRender(h.column.columnDef.header, h.getContext())}
                    </TableHead>
                  ))}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {table.getRowModel().rows.map((row) => (
                <Fragment key={row.id}>
                  <TableRow data-state={row.getIsExpanded() ? "selected" : undefined}>
                    {row.getVisibleCells().map((c) => <TableCell key={c.id} className="py-2 align-top">{flexRender(c.column.columnDef.cell, c.getContext())}</TableCell>)}
                  </TableRow>
                  {row.getIsExpanded() && (
                    <TableRow className="hover:bg-transparent">
                      <TableCell colSpan={columns.length} className="bg-muted/30 p-4 whitespace-normal">
                        <div className="grid gap-4 md:grid-cols-2">
                          <div className="space-y-2"><h3 className="text-xs font-medium text-muted-foreground">Input</h3><Json value={row.original.input} /></div>
                          <div className="space-y-2">
                            <h3 className="text-xs font-medium text-muted-foreground">Output</h3>
                            {row.original.output ? <Json value={row.original.output} /> : <p className="text-muted-foreground">No output yet.</p>}
                          </div>
                        </div>
                        <p className="mt-3 text-xs text-muted-foreground">
                          <span className="font-mono" translate="no">{row.original.id}</span>
                          {row.original.claimed_at && <> · claimed <Time iso={row.original.claimed_at} mode="relative" /></>}
                          {row.original.completed_at && <> · done <Time iso={row.original.completed_at} mode="relative" /></>}
                        </p>
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
