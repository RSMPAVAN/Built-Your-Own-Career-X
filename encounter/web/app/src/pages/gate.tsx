// Gate (§14.6 page 4, §9): options side by side -> blind pick -> reveal Claude's pick and reason ->
// "why" box -> Claude's reply (≤ 2 rounds) -> Decide. Quick accept only where the gate allows it.
// Works at 390 px: options stack, the action bar sticks to the bottom.
import { Check, CheckCheck, Loader2, MessageSquare, RotateCcw } from "lucide-react";
import { useEffect, useReducer } from "react";
import { Link, useParams } from "react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { useDecideGate, useEpisode, useGate, usePickGate, useWhyGate } from "@/api/queries";
import type { Gate, GateId, GateOption } from "@/api/types";
import { GATES, REDO, isGateId } from "@/api/types";
import { ArtifactPreview, artifactKind, fileName } from "@/components/app/artifact-preview";
import { MicButton } from "@/components/app/mic";
import { PageHeader } from "@/components/app/page";
import { EmptyState, ErrorState } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  MAX_ROUNDS, canArgueAgain, defaultFinal, deriveStep, gateUiReducer, initialGateUi, optimisticPick, userRounds, type GateStep,
} from "@/features/gate/flow";
import { artifactUrl } from "@/api/client";
import { cn } from "@/lib/utils";

const STEPS: [GateStep[], string][] = [
  [["pick"], "Pick blind"],
  [["agreed", "why"], "Reveal"],
  [["awaiting_reply", "reply"], "Discuss"],
  [["decided"], "Decide"],
];

function StepList({ step, agreed }: { step: GateStep; agreed: boolean | null }) {
  const current = STEPS.findIndex(([s]) => s.includes(step));
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs" aria-label="Gate steps">
      {STEPS.map(([, label], i) => {
        const skipped = agreed && i === 2 && current > 2;
        const state = i < current || step === "decided" ? "done" : i === current ? "current" : "todo";
        return (
          <li key={label} className="flex items-center gap-1" aria-current={state === "current" ? "step" : undefined}>
            <span
              className={cn(
                "inline-flex h-6 items-center gap-1 rounded-full border px-2",
                state === "current" && "border-foreground/30 bg-accent text-foreground",
                state === "done" && "text-muted-foreground",
                state === "todo" && "border-dashed text-muted-foreground",
              )}
            >
              {state === "done" && <Check aria-hidden className="size-3" />}
              <span className="tnum">{i + 1}</span> {label}
              {skipped && <span className="sr-only"> (skipped, you agreed)</span>}
            </span>
            {i < STEPS.length - 1 && <span aria-hidden className="h-px w-3 bg-border max-sm:hidden" />}
          </li>
        );
      })}
    </ol>
  );
}

function OptionArtifacts({ option, episodeId }: { option: GateOption; episodeId: string }) {
  const media = option.artifact_paths.filter((p) => artifactKind(p) !== "json" && artifactKind(p) !== "other");
  const docs = option.artifact_paths.filter((p) => !media.includes(p));
  return (
    <div className="space-y-2">
      {media.map((p) => <ArtifactPreview key={p} path={p} episodeId={episodeId} />)}
      {docs.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {docs.map((p) => (
            <li key={p}>
              <a href={artifactUrl(p, episodeId)} target="_blank" rel="noreferrer" className="font-mono text-teal-text underline-offset-4 hover:underline" translate="no">
                {fileName(p)}
              </a>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OptionCard({ gate, option, selected, pickable }: { gate: Gate; option: GateOption; selected: boolean; pickable: boolean }) {
  const yours = gate.user_pick === option.option_id;
  const claudes = gate.claude_pick === option.option_id;
  const final = gate.final === option.option_id;
  const id = `opt-${option.option_id}`;
  return (
    <div
      data-testid={`option-${option.option_id}`}
      className={cn(
        "flex flex-col gap-3 rounded-lg border bg-card p-4 transition-colors",
        pickable && "has-[button:focus-visible]:ring-2 has-[button:focus-visible]:ring-ring hover:border-foreground/25",
        (selected || yours) && "border-gold ring-1 ring-gold",
        final && "border-teal-text ring-1 ring-teal-text",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        {pickable && <RadioGroupItem value={option.option_id} id={id} aria-label={`Option ${option.option_id}`} />}
        <Label htmlFor={pickable ? id : undefined} className={cn("text-sm font-medium", pickable && "cursor-pointer")}>
          Option {option.option_id}
        </Label>
        <span className="ml-auto flex flex-wrap gap-1">
          {yours && <Badge className="bg-gold text-gold-foreground">Your pick</Badge>}
          {claudes && <Badge variant="outline" className="border-teal-text/40 text-teal-text">Claude's pick</Badge>}
          {final && <Badge variant="outline" className="border-teal-text bg-teal-soft text-teal-text"><CheckCheck aria-hidden /> Final</Badge>}
        </span>
      </div>
      <label htmlFor={pickable ? id : undefined} className={cn("text-[13px] leading-relaxed", pickable && "cursor-pointer")}>
        {option.summary}
      </label>
      <OptionArtifacts option={option} episodeId={gate.episode_id} />
    </div>
  );
}

function Rounds({ gate }: { gate: Gate }) {
  if (!gate.rounds.length) return null;
  return (
    <ol className="space-y-3" aria-label="Discussion">
      {gate.rounds.map((r, i) => (
        <li key={i} className={cn("rounded-md border p-3 text-[13px]", r.who === "claude" ? "bg-muted/60" : "bg-card")}>
          <p className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">{r.who === "user" ? "You" : "Claude"}</span>
            <Time iso={r.at} mode="relative" />
          </p>
          <p className="leading-relaxed">{r.text}</p>
        </li>
      ))}
    </ol>
  );
}

export default function GatePage() {
  const { id = "", gateId = "" } = useParams();
  const valid = isGateId(gateId);
  const gid = (valid ? gateId : "g1_brief") as GateId;
  const gateQ = useGate(id, gid);
  const ep = useEpisode(id);
  const [ui, dispatch] = useReducer(gateUiReducer, initialGateUi);
  const pick = usePickGate(id, gid, (g, v) => (v.option_id ? optimisticPick(g, v.option_id) : g));
  const why = useWhyGate(id, gid);
  const decide = useDecideGate(id, gid);

  const attempt = gateQ.data?.attempt;
  useEffect(() => {
    if (attempt) dispatch({ type: "reset" }); // a redo reopened the gate: start the pick fresh
  }, [attempt]);

  if (!valid) return <EmptyState title="Unknown gate" action={<Button asChild size="sm"><Link to="/inbox">Go to the gate inbox</Link></Button>}>{gateId} is not a gate.</EmptyState>;

  const gate = gateQ.data;
  const name = GATES[gid][0];
  const fail = (e: unknown) => {
    const msg = e instanceof ApiError ? `${e.message}${e.hint ? ` ${e.hint}` : ""}` : "Something went wrong. Try again.";
    dispatch({ type: "failure", message: msg });
  };

  const doPick = () => {
    if (!ui.selected) return;
    dispatch({ type: "submit", what: "pick" });
    pick.mutate({ option_id: ui.selected, quick_accept: false }, { onSuccess: () => dispatch({ type: "success" }), onError: fail });
  };
  const doQuick = () => {
    dispatch({ type: "submit", what: "quick" });
    pick.mutate(
      { option_id: null, quick_accept: true },
      {
        onSuccess: (g) =>
          decide.mutate({ final: g.claude_pick! }, {
            onSuccess: () => {
              dispatch({ type: "success" });
              toast.success(`${name} accepted with Claude's pick.`);
            },
            onError: fail,
          }),
        onError: fail,
      },
    );
  };
  const doWhy = () => {
    if (!ui.why.trim()) return dispatch({ type: "failure", message: "Write why first, in a sentence or two." });
    dispatch({ type: "submit", what: "why" });
    why.mutate(ui.why.trim(), { onSuccess: () => dispatch({ type: "success" }), onError: fail });
  };
  const doDecide = (final: string) => {
    if (final === REDO && !ui.note.trim()) {
      dispatch({ type: "failure", message: "Write what to change in the note; it goes back to the stage that made these options." });
      document.getElementById("note")?.focus();
      return;
    }
    dispatch({ type: "submit", what: "decide" });
    decide.mutate({ final, note: ui.note.trim() || null }, {
      onSuccess: () => {
        dispatch({ type: "success" });
        toast.success(final === REDO ? `${name} sent back with your note.` : `${name} decided: ${final}.`);
      },
      onError: fail,
    });
  };

  const step = gate ? deriveStep(gate) : "pick";
  const revealing = ui.pending === "pick";
  const final = ui.final ?? (gate ? defaultFinal(gate) : null);
  const n = gate?.options.length ?? 2;

  return (
    <div className="space-y-5 pb-24 sm:pb-0">
      <PageHeader
        className="pb-0"
        title={
          <span className="flex flex-wrap items-center gap-2">
            {name}
            {gate && step !== "decided" && <Badge className="bg-gold text-gold-foreground">Your turn</Badge>}
            {gate && gate.attempt > 1 && <Badge variant="outline" className="tnum font-normal">Attempt {gate.attempt}</Badge>}
          </span>
        }
        description={
          <span>
            {ep.data ? <Link to={`/episodes/${id}`} className="underline-offset-4 hover:underline">{ep.data.guest_name}</Link> : <span translate="no">{id}</span>}
            {gate && <> · opened <Time iso={gate.opened_at} mode="relative" /></>}
          </span>
        }
      />
      {gateQ.isPending && (
        <div className="grid gap-3 md:grid-cols-3">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-56" />)}
        </div>
      )}
      {gateQ.isError && <ErrorState error={gateQ.error} onRetry={() => gateQ.refetch()} title={`Couldn't load ${name}`} />}

      {gate && (
        <>
          <StepList step={step} agreed={gate.agreed} />
          {step === "pick" && (
            <p className="max-w-prose text-[13px] text-muted-foreground">
              Claude has already written its pick and reason; they stay hidden until you choose.
              {gate.quick_accept_allowed ? " This is a low-risk gate, so you can also accept Claude's pick without looking." : " This gate always needs your own blind pick."}
            </p>
          )}

          <RadioGroup
            value={ui.selected ?? ""}
            onValueChange={(v) => dispatch({ type: "select", optionId: v })}
            disabled={step !== "pick" || !!ui.pending}
            aria-label="Options"
            className={cn("grid gap-3", n >= 3 ? "md:grid-cols-2 xl:grid-cols-3" : "md:grid-cols-2")}
          >
            {gate.options.map((o) => (
              <OptionCard key={o.option_id} gate={gate} option={o} selected={ui.selected === o.option_id && step === "pick"} pickable={step === "pick"} />
            ))}
          </RadioGroup>

          {ui.error && (
            <p role="alert" className="rounded-md border border-destructive/40 bg-danger-soft px-3 py-2 text-[13px] text-destructive">
              {ui.error}
            </p>
          )}

          {step === "pick" && (
            <div className="fixed inset-x-0 bottom-0 z-20 flex flex-wrap items-center gap-2 border-t bg-background p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:static sm:border-0 sm:bg-transparent sm:p-0">
              <Button onClick={doPick} disabled={!ui.selected || !!ui.pending} className="max-sm:flex-1">
                {revealing && <Loader2 aria-hidden className="animate-spin" />}
                {revealing ? "Revealing…" : ui.selected ? `Pick ${ui.selected}` : "Choose an option"}
              </Button>
              {gate.quick_accept_allowed && (
                <Button variant="outline" onClick={doQuick} disabled={!!ui.pending} className="max-sm:flex-1">
                  {ui.pending === "quick" && <Loader2 aria-hidden className="animate-spin" />}
                  Accept Claude's pick
                </Button>
              )}
            </div>
          )}

          {(step !== "pick" || revealing) && (
            <section aria-label="Claude's pick" aria-live="polite" className="max-w-3xl space-y-4 rounded-lg border bg-card p-4">
              {revealing || !gate.claude_pick ? (
                <div className="space-y-2" aria-busy="true">
                  <p className="text-[13px] text-muted-foreground">You picked {gate.user_pick}. Revealing Claude's pick…</p>
                  <Skeleton className="h-4 w-2/3" />
                  <Skeleton className="h-4 w-1/2" />
                </div>
              ) : (
                <>
                  <div className="space-y-1">
                    <h2 className="text-sm font-medium">
                      {gate.quick_accept
                        ? `You accepted Claude's pick: ${gate.claude_pick}`
                        : gate.agreed
                          ? `Claude also picked ${gate.claude_pick}. You agree.`
                          : `You picked ${gate.user_pick}. Claude picked ${gate.claude_pick}.`}
                    </h2>
                    <p className="text-[13px] leading-relaxed"><span className="text-muted-foreground">Claude's reason: </span>{gate.claude_reason}</p>
                  </div>
                  <Rounds gate={gate} />
                  {step === "awaiting_reply" && (
                    <div className="space-y-2" aria-busy="true">
                      <p className="flex items-center gap-2 text-[13px] text-muted-foreground"><MessageSquare aria-hidden className="size-4" /> Claude is writing a reply with evidence…</p>
                      <Skeleton className="h-4 w-3/4" />
                    </div>
                  )}
                  {(step === "why" || canArgueAgain(gate)) && (
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label htmlFor="why" className="text-[13px]">
                          {step === "why" ? `Why ${gate.user_pick}?` : "Reply to Claude"}
                        </Label>
                        <span className="tnum text-xs text-muted-foreground">Round {userRounds(gate.rounds) + 1} of {MAX_ROUNDS}</span>
                        <span className="ml-auto"><MicButton label="your reason" onText={(t) => dispatch({ type: "why", text: ui.why ? `${ui.why} ${t}` : t })} /></span>
                      </div>
                      <Textarea id="why" name="why" rows={3} value={ui.why} onChange={(e) => dispatch({ type: "why", text: e.target.value })} placeholder="The hook is stronger because…" className="text-[13px]" />
                      <Button variant="outline" size="sm" onClick={doWhy} disabled={!!ui.pending}>
                        {ui.pending === "why" && <Loader2 aria-hidden className="animate-spin" />}
                        Send to Claude
                      </Button>
                    </div>
                  )}
                  {step !== "decided" && step !== "awaiting_reply" && (
                    <div className="space-y-3 border-t pt-4">
                      {!gate.agreed && (
                        <RadioGroup value={final ?? ""} onValueChange={(v) => dispatch({ type: "final", optionId: v })} aria-label="Final choice" className="flex flex-wrap gap-4">
                          {[gate.user_pick, gate.claude_pick].filter((v, i, a) => v && a.indexOf(v) === i).map((v) => (
                            <label key={v} className="flex cursor-pointer items-center gap-2 text-[13px]">
                              <RadioGroupItem value={v!} /> Go with {v} {v === gate.user_pick ? "(yours)" : "(Claude's)"}
                            </label>
                          ))}
                        </RadioGroup>
                      )}
                      <div className="space-y-1.5">
                        <Label htmlFor="note" className="text-[13px]">Note <span className="font-normal text-muted-foreground">(optional to decide; required to send back)</span></Label>
                        <Textarea id="note" name="note" rows={2} value={ui.note} onChange={(e) => dispatch({ type: "note", text: e.target.value })} placeholder="Keep the Kanyakumari image for slice 2…" className="text-[13px]" />
                      </div>
                      <div className="flex flex-wrap items-center gap-3">
                        <Button onClick={() => final && doDecide(final)} disabled={!final || !!ui.pending}>
                          {ui.pending === "decide" && <Loader2 aria-hidden className="animate-spin" />}
                          Decide {final}
                        </Button>
                        <Button variant="ghost" onClick={() => doDecide(REDO)} disabled={!!ui.pending}>
                          <RotateCcw aria-hidden /> Send back for a redo
                        </Button>
                        {!gate.agreed && <p className="text-xs text-muted-foreground">If you're still split, your pick wins.</p>}
                      </div>
                    </div>
                  )}
                  {step === "decided" && (
                    <div className="space-y-2 border-t pt-4 text-[13px]">
                      <p className="font-medium">{gate.final === REDO ? "Sent back for a redo" : `Decided: ${gate.final}${gate.quick_accept ? " (quick accept)" : ""}`}</p>
                      {gate.decided_at && <p className="text-muted-foreground"><Time iso={gate.decided_at} /></p>}
                      <p className="text-muted-foreground">
                        {gate.final === REDO
                          ? `The stage reruns with your note; ${name} reopens here as attempt ${gate.attempt + 1}.`
                          : "Logged to DECISIONS.md and the graph resumed."}
                      </p>
                      <div className="flex gap-2 pt-1">
                        <Button asChild size="sm" variant="outline"><Link to={`/episodes/${id}`}>Open timeline</Link></Button>
                        <Button asChild size="sm" variant="ghost"><Link to="/inbox">Back to inbox</Link></Button>
                      </div>
                    </div>
                  )}
                </>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
