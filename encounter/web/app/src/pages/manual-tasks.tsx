// Manual tasks (§14.6 page 6): Nano Banana jobs and other owner-only chores. One card per picture
// (owner rule 2026-12-13): prompt with copy, numbered references with "Download all", a drop zone
// for any number of versions with any names. The system cleans each image (Gemini mark), checks
// Nithya's face and picks one; the owner can switch with "Use this one". Upload resumes the graph.
// Optimistic upload with rollback on error. Works at 390 px.
import { Check, CheckCheck, Download, Hand, Loader2, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router";
import { toast } from "sonner";
import { ApiError, artifactUrl, referencesZipUrl } from "@/api/client";
import { useDoneManual, useEpisodes, useManualTasks, usePickManual, useUploadManual } from "@/api/queries";
import type { ConsentStatus, ImageCheck, ManualTask } from "@/api/types";
import { ArtifactPreview, fileName } from "@/components/app/artifact-preview";
import { CopyButton } from "@/components/app/copy-button";
import { DropZone } from "@/components/app/drop-zone";
import { PageHeader, Section } from "@/components/app/page";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

const STATUS: Record<ManualTask["status"], { label: string; cls: string }> = {
  requested: { label: "Waiting for you", cls: "border-gold/60 bg-gold-soft text-gold-text" },
  uploaded: { label: "Uploaded", cls: "border-teal-text/30 bg-teal-soft text-teal-text" },
  approved: { label: "Approved", cls: "text-muted-foreground" },
  cancelled: { label: "Cancelled", cls: "text-muted-foreground line-through" },
};

function CheckBadges({ check }: { check: ImageCheck | undefined }) {
  if (!check) return null;
  const bad = check.face_ok === false;
  return (
    <ul className="flex flex-wrap gap-1 text-[11px]">
      {check.mark_removed && <li className="rounded border px-1.5 py-0.5 text-muted-foreground">Mark removed</li>}
      {check.face_distance !== null && (
        <li className={cn("rounded border px-1.5 py-0.5", bad ? "border-destructive/40 bg-danger-soft text-destructive" : "border-teal-text/30 bg-teal-soft text-teal-text")}>
          {bad ? `Face doesn't match (${check.face_distance.toFixed(2)})` : `Face match ${check.face_distance.toFixed(2)}`}
        </li>
      )}
      {check.out_width > 0 && <li className="rounded border px-1.5 py-0.5 text-muted-foreground tabular-nums">{check.out_width}×{check.out_height}</li>}
    </ul>
  );
}

function Versions({ task }: { task: ManualTask }) {
  const pick = usePickManual();
  const images = task.uploads.filter((u) => !u.startsWith("pending/") && /\.(png|jpe?g|webp)$/i.test(u));
  if (task.kind !== "nano_banana" || images.length === 0) return null;
  const choose = (path: string) =>
    pick.mutate({ id: task.id, path }, {
      onSuccess: () => toast.success(`Using ${fileName(path)}.`),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : "Couldn't switch. Try again."),
    });
  return (
    <div className="space-y-2">
      <h3 className="text-xs font-medium text-muted-foreground">
        Your versions ({images.length})
        {task.picked && task.pick_reason && <> · {task.picked_by === "owner" ? "your pick" : `system pick: ${task.pick_reason}`}</>}
      </h3>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {images.map((u) => {
          const inUse = u === task.picked;
          const check = task.checks[u];
          return (
            <li key={u} className={cn("space-y-2 rounded-md border p-2", inUse && "ring-2 ring-teal-text/60")}>
              <a href={artifactUrl(u, task.episode_id)} target="_blank" rel="noreferrer">
                <img src={artifactUrl(u, task.episode_id)} alt={`Version ${fileName(u)}`} width={640} height={360} loading="lazy" className="aspect-video w-full rounded border bg-muted object-cover" />
              </a>
              <CheckBadges check={check} />
              {check?.notes.filter((n) => !n.startsWith("Gemini mark removed")).map((n) => (
                <p key={n} className="text-[12px] text-muted-foreground">{n}</p>
              ))}
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[11px] text-muted-foreground" translate="no">{fileName(u)}</span>
                {inUse ? (
                  <Badge variant="outline" className="border-teal-text/30 bg-teal-soft font-normal text-teal-text">In use</Badge>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => choose(u)} disabled={pick.isPending || task.status === "cancelled"}>
                    Use this one
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const CONSENT: Record<ConsentStatus["status"], { label: string; cls: string }> = {
  approved: { label: "Approval verified", cls: "border-teal-text/30 bg-teal-soft text-teal-text" },
  reviewing: { label: "Checks passed · Claude is reading it", cls: "border-gold/60 bg-gold-soft text-gold-text" },
  rejected: { label: "Not accepted", cls: "border-destructive/40 bg-danger-soft text-destructive" },
};

// Living guest (owner rule 2026-12-15): the approval email's checks and verdict. A rejected email
// keeps the episode stopped; the owner uploads a better one.
function ConsentCard({ consent }: { consent: ConsentStatus }) {
  const c = CONSENT[consent.status];
  return (
    <section aria-label="Approval email checks" className="space-y-2 rounded-md border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-muted-foreground">
          Checked <span className="font-mono" translate="no">{consent.file || "(no file)"}</span>
          {consent.sender && <> · from {consent.sender}</>}
        </h3>
        <Badge variant="outline" className={cn("font-normal", c.cls)}>{c.label}</Badge>
      </div>
      {consent.status === "rejected" && consent.reasons.length > 0 && (
        <div role="alert" className="rounded-md border border-destructive/40 bg-danger-soft px-3 py-2 text-[13px] text-destructive">
          <p className="font-medium">Stopped. No voice or likeness is made for a living person without their approval.</p>
          <ul className="mt-1 list-disc pl-5">{consent.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}
      <ul className="space-y-1 text-[13px]">
        {consent.checks.map((k) => (
          <li key={k.name} className={cn("flex items-start gap-2", !k.hard && "text-muted-foreground")}>
            {k.ok ? <Check aria-label="passed" className="mt-0.5 size-3.5 shrink-0 text-teal-text" />
              : <X aria-label={k.hard ? "failed" : "note"} className={cn("mt-0.5 size-3.5 shrink-0", k.hard ? "text-destructive" : "text-gold-text")} />}
            <span>{k.detail}{!k.hard && " (note)"}</span>
          </li>
        ))}
      </ul>
      {consent.review && <p className="text-xs text-muted-foreground">Review: {consent.review}</p>}
      {consent.scope.length > 0 && <p className="text-xs text-muted-foreground">Covers: {consent.scope.join(" and ")}</p>}
    </section>
  );
}

function TaskCard({ task, episodeName, highlighted }: { task: ManualTask; episodeName: string | null; highlighted: boolean }) {
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const upload = useUploadManual();
  const done = useDoneManual();
  const s = STATUS[task.status];
  const doUpload = () => {
    setError(null);
    const sent = files;
    setFiles([]);
    upload.mutate(
      { id: task.id, files: sent },
      {
        onSuccess: () => toast.success(`Uploaded ${sent.length} file${sent.length > 1 ? "s" : ""}.`),
        onError: (e) => {
          setFiles(sent); // rollback: keep the files so retry is one click
          setError(e instanceof ApiError ? `${e.message} ${e.hint ?? ""}` : "Upload failed. Try again.");
        },
      },
    );
  };
  const doDone = () =>
    done.mutate(task.id, {
      onSuccess: () => toast.success("Approved. The graph resumes."),
      onError: (e) => setError(e instanceof ApiError ? e.message : "Couldn't approve. Try again."),
    });
  const uploadsShown = task.uploads.filter((u) => !u.startsWith("pending/"));
  const pendingUploads = task.uploads.filter((u) => u.startsWith("pending/"));
  return (
    <article id={task.id} aria-labelledby={`${task.id}-title`} className={cn("scroll-mt-16 space-y-4 rounded-lg border bg-card p-4", highlighted && "ring-2 ring-ring")}>
      <header className="flex flex-wrap items-start gap-x-3 gap-y-1">
        <div className="min-w-0 flex-1">
          <h2 id={`${task.id}-title`} className="text-sm font-medium">{task.title}</h2>
          <p className="text-xs text-muted-foreground">
            {task.kind === "nano_banana" ? "Nano Banana (Gemini app)" : task.kind === "consent" ? "Living guest approval" : "Owner task"}
            {task.episode_id && <> · <Link to={`/episodes/${task.episode_id}`} className="underline-offset-4 hover:underline">{episodeName ?? task.episode_id}</Link></>}
            {task.stage && <> · {stageLabel(task.stage)}</>} · <Time iso={task.created_at} mode="relative" />
          </p>
        </div>
        <Badge variant="outline" className={cn("font-normal", s.cls)}>{s.label}</Badge>
      </header>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-medium text-muted-foreground">{task.kind === "nano_banana" ? "Prompt" : "What to do"}</h3>
          <CopyButton text={task.prompt} label={task.kind === "nano_banana" ? "Copy prompt" : "Copy"} />
        </div>
        <p className="rounded-md bg-muted p-3 text-[13px] leading-relaxed">{task.prompt}</p>
      </div>

      {task.reference_paths.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-medium text-muted-foreground">Reference images ({task.reference_paths.length}) · attach them in this order</h3>
            <Button asChild size="sm" variant="outline">
              <a href={referencesZipUrl(task.id)} download>
                <Download aria-hidden /> Download all
              </a>
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {task.reference_paths.map((p) => <ArtifactPreview key={p} path={p} episodeId={task.episode_id} />)}
          </div>
        </div>
      )}

      <Versions task={task} />
      {task.consent && <ConsentCard consent={task.consent} />}

      {(task.kind !== "nano_banana" || pendingUploads.length > 0) && (uploadsShown.length > 0 || pendingUploads.length > 0) && (
        <div className="space-y-2">
          <h3 className="text-xs font-medium text-muted-foreground">Your uploads</h3>
          <ul className="flex flex-wrap gap-2 text-xs">
            {uploadsShown.map((u) => <li key={u} className="rounded-md border px-2 py-1 font-mono" translate="no">{fileName(u)}</li>)}
            {pendingUploads.map((u) => (
              <li key={u} className="inline-flex items-center gap-1 rounded-md border border-dashed px-2 py-1 font-mono text-muted-foreground">
                <Loader2 aria-hidden className="size-3 animate-spin" /> {fileName(u)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {task.status !== "approved" && task.status !== "cancelled" && (
        <div className="space-y-3">
          <DropZone files={files} onChange={setFiles} accept={task.kind === "nano_banana" ? "image/*" : task.kind === "consent" ? ".eml,message/rfc822" : undefined} disabled={upload.isPending} label={task.kind === "nano_banana" ? "Drop the generated images here" : task.kind === "consent" ? "Drop the approval email (.eml) here" : "Drop the file here"} hint={task.kind === "nano_banana" ? "Any file names, as many versions as you like. The system picks one; you can switch." : task.kind === "consent" ? "The system checks it on upload; the episode goes on only if it passes." : "Several files at once is fine."} />
          {error && <p role="alert" className="rounded-md border border-destructive/40 bg-danger-soft px-3 py-2 text-[13px] text-destructive">{error}</p>}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={doUpload} disabled={!files.length || upload.isPending} className="max-sm:flex-1">
              {upload.isPending ? <Loader2 aria-hidden className="animate-spin" /> : <Upload aria-hidden />}
              {upload.isPending ? "Uploading…" : files.length ? `Upload ${files.length} file${files.length > 1 ? "s" : ""}` : "Upload"}
            </Button>
            {task.status === "uploaded" && task.kind === "other" && !upload.isPending && pendingUploads.length === 0 && (
              <Button size="sm" variant="outline" onClick={doDone} disabled={done.isPending} className="max-sm:flex-1">
                {done.isPending ? <Loader2 aria-hidden className="animate-spin" /> : <CheckCheck aria-hidden />}
                Approve and resume
              </Button>
            )}
          </div>
        </div>
      )}
    </article>
  );
}

export default function ManualTasksPage() {
  const q = useManualTasks();
  const eps = useEpisodes();
  const { hash } = useLocation();
  const target = hash.slice(1);
  useEffect(() => {
    if (target && q.data) document.getElementById(target)?.scrollIntoView({ block: "start" });
  }, [target, q.data]);
  const name = (id: string | null) => (id ? eps.data?.find((e) => e.id === id)?.guest_name ?? null : null);
  const isClosed = (t: ManualTask) => t.status === "approved" || t.status === "cancelled";
  const open = q.data?.filter((t) => !isClosed(t)) ?? [];
  const closed = q.data?.filter(isClosed) ?? [];
  return (
    <div className="space-y-6">
      <PageHeader title="Manual tasks" description="Jobs only you can do: generate in the Gemini app, upload the results here, and the paused episode continues." className="pb-0" />
      {q.isPending && <RowsSkeleton rows={3} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} title="Couldn't load manual tasks" />}
      {q.data && (
        <Section title={`Open (${open.length})`}>
          {open.length ? (
            <div className="space-y-4">{open.map((t) => <TaskCard key={t.id} task={t} episodeName={name(t.episode_id)} highlighted={t.id === target} />)}</div>
          ) : (
            <EmptyState icon={<Hand className="size-5" />} title="No manual tasks waiting">
              When a stage needs a Nano Banana image or something only you can do, it appears here with the prompt and references ready.
            </EmptyState>
          )}
        </Section>
      )}
      {closed.length > 0 && (
        <Section title={`Approved (${closed.length})`}>
          <div className="space-y-4">{closed.map((t) => <TaskCard key={t.id} task={t} episodeName={name(t.episode_id)} highlighted={t.id === target} />)}</div>
        </Section>
      )}
    </div>
  );
}
