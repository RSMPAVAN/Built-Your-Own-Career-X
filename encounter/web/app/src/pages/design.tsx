// /design (§20.1 Process): every token, component and state used by the site, on one page.
import { Bell, Inbox, Play, Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import type { Event, StageState, StageStatus } from "@/api/types";
import { PIPELINE } from "@/api/types";
import { ArtifactPreview } from "@/components/app/artifact-preview";
import { CopyButton } from "@/components/app/copy-button";
import { DropZone } from "@/components/app/drop-zone";
import { EventRow } from "@/components/app/event-row";
import { MicButton } from "@/components/app/mic";
import { PageHeader } from "@/components/app/page";
import { StageBar, StageLegend } from "@/components/app/stage-bar";
import { StateBadge } from "@/components/app/state";
import { EmptyState, ErrorState, RowsSkeleton } from "@/components/app/states";
import { Time } from "@/components/app/time";
import { LiveIndicator, SpendMeter } from "@/components/app/top-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const COLORS: [string, string, string][] = [
  ["background", "--background", "Page"], ["card", "--card", "Panels"], ["muted", "--muted", "Wells, code"],
  ["border", "--border", "Lines"], ["foreground", "--foreground", "Text"], ["muted-foreground", "--muted-foreground", "Secondary text"],
  ["primary", "--primary", "Teal for text and buttons"], ["brand", "--brand", "Logo teal: accents, rings only"],
  ["gold", "--gold", "Your turn, your pick"], ["gold-text", "--gold-text", "Gold text on gold-soft"],
  ["destructive", "--destructive", "Errors, running pods"], ["warn", "--warn", "Warnings"],
];
const STATES: StageState[] = ["todo", "running", "waiting_owner", "waiting_claude", "waiting_gpu", "done", "failed"];

const now = Date.now();
const ev = (p: Partial<Event>): Event => ({
  id: Math.random().toString(36).slice(2), ts: new Date(now - 120_000).toISOString(), episode_id: "20261205-amul", run_id: null,
  stage: "shot_gen", type: "gpu.progress", actor: "gpu", status: "ok", summary: "Batch 2: 15 of 27 shots rendered.", payload: {},
  artifacts: [], duration_ms: null, parent_id: null, correlation_id: null, versions: {}, ...p,
});

function Block({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-16 space-y-3 border-t pt-6">
      <h2 id={`${id}-h`} className="text-sm font-medium">{title}</h2>
      {children}
    </section>
  );
}

function Swatch({ name, v, use }: { name: string; v: string; use: string }) {
  return (
    <li className="flex items-center gap-3 text-[13px]">
      <span className="size-9 shrink-0 rounded-md border" style={{ background: `var(${v})` }} aria-hidden />
      <span>
        <span className="block font-mono text-xs" translate="no">{name}</span>
        <span className="text-xs text-muted-foreground">{use}</span>
      </span>
    </li>
  );
}

const SECTIONS = [
  ["tokens", "Tokens"], ["type", "Type"], ["buttons", "Buttons"], ["badges", "Badges and states"], ["stage-bar", "Stage bar"],
  ["status", "Live and spend"], ["forms", "Form controls"], ["voice", "Voice and files"], ["events", "Event rows"],
  ["artifacts", "Artifact previews"], ["feedback", "Feedback"], ["overlays", "Overlays"], ["data", "Tables and progress"],
] as const;

export default function DesignPage() {
  const [files, setFiles] = useState<File[]>([new File(["x".repeat(48_000)], "kurien_a4_take1.png")]);
  const sampleStages: StageStatus[] = PIPELINE.map((s, i) => ({ stage: s, state: i < 8 ? "done" : i === 8 ? "waiting_owner" : i === 9 ? "failed" : "todo" }));
  const gpuStages: StageStatus[] = PIPELINE.map((s, i) => ({ stage: s, state: i < 18 ? "done" : i === 18 ? "waiting_gpu" : "todo" }));
  return (
    <div className="space-y-6">
      <PageHeader title="Design system" description="Every token, component and state on the site. Components are shadcn/ui; tokens live in index.css as CSS variables." className="pb-0" />
      <nav aria-label="Sections" className="flex flex-wrap gap-x-3 gap-y-1 text-[13px]">
        {SECTIONS.map(([id, label]) => <a key={id} href={`#${id}`} className="inline-flex min-h-6 items-center text-teal-text underline-offset-4 hover:underline">{label}</a>)}
      </nav>

      <Block id="tokens" title="Tokens">
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{COLORS.map(([n, v, u]) => <Swatch key={n} name={n} v={v} use={u} />)}</ul>
        <p className="text-xs text-muted-foreground">Spacing on a 4/8 px scale. Radius 6 px for controls, 8 px for panels. Shadows: none on panels; overlays only.</p>
      </Block>

      <Block id="type" title="Type (Inter, weights 400 and 500)">
        <div className="space-y-2">
          <p className="text-xl">Page title · 20 px / 500</p>
          <p className="text-base">Lane title · 16 px</p>
          <p className="text-sm font-medium">Section title · 14 px / 500</p>
          <p className="text-[13px]">Body and table text · 13 px</p>
          <p className="text-xs text-muted-foreground">Meta and hints · 12 px</p>
          <p className="tnum text-[13px]">Tabular numbers: $1.84 / $3.00 · 18:06:12 · 27 of 27</p>
          <p className="font-mono text-xs">Mono only for ids, paths and event types: gpu.progress</p>
        </div>
      </Block>

      <Block id="buttons" title="Buttons">
        <div className="flex flex-wrap items-center gap-2">
          <Button>Create episode</Button>
          <Button variant="outline"><Play aria-hidden /> Run</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="link">Link</Button>
          <Button variant="destructive">Stop all pods</Button>
          <Button className="bg-gold text-gold-foreground hover:bg-gold/90">Open G3 Script</Button>
          <Button disabled>Disabled</Button>
          <Button disabled><span className="size-4 animate-spin rounded-full border-2 border-current border-r-transparent" aria-hidden /> Saving…</Button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm"><Plus aria-hidden /> Small</Button>
          <Button size="xs" variant="outline">Extra small</Button>
          <Button size="icon-sm" variant="ghost" aria-label="Notifications"><Bell aria-hidden /></Button>
          <Button size="lg" variant="outline">Large</Button>
        </div>
      </Block>

      <Block id="badges" title="Badges and states">
        <div className="flex flex-wrap gap-2">{STATES.map((s) => <StateBadge key={s} state={s} />)}</div>
        <div className="flex flex-wrap gap-2">
          <Badge className="bg-gold text-gold-foreground">Your turn</Badge>
          <Badge className="bg-gold text-gold-foreground">Your pick</Badge>
          <Badge variant="outline" className="border-teal-text/40 text-teal-text">Claude's pick</Badge>
          <Badge variant="outline" className="font-normal text-muted-foreground">Auto</Badge>
          <Badge variant="outline" className="border-teal-text/30 font-normal text-teal-text">Yours</Badge>
          <Badge variant="outline" className="border-destructive/40 bg-danger-soft font-normal text-destructive">1 running</Badge>
          <Badge variant="secondary">Secondary</Badge>
        </div>
      </Block>

      <Block id="stage-bar" title="Stage bar">
        <div className="max-w-2xl space-y-3">
          <StageBar stages={sampleStages} />
          <StageBar stages={gpuStages} />
          <StageBar stages={gpuStages} compact />
          <StageLegend />
        </div>
      </Block>

      <Block id="status" title="Live indicator and spend">
        <div className="flex flex-wrap items-center gap-6">
          <LiveIndicator status="live" />
          <LiveIndicator status="connecting" />
          <LiveIndicator status="reconnecting" />
        </div>
        <div className="flex flex-wrap items-center gap-6">
          <SpendMeter today={1.84} cap={3} />
          <SpendMeter today={2.61} cap={3} />
          <SpendMeter today={3} cap={3} />
        </div>
        <p className="text-[13px]"><Time iso={new Date(now - 300_000).toISOString()} /> · <Time iso={new Date(now + 38 * 60_000).toISOString()} mode="relative" /> · <Time iso={new Date(now).toISOString()} mode="clock" /></p>
      </Block>

      <Block id="forms" title="Form controls">
        <div className="grid max-w-3xl gap-4 md:grid-cols-2">
          <div className="space-y-1.5"><Label htmlFor="d-in">Default</Label><Input id="d-in" placeholder="Swami Vivekananda…" /></div>
          <div className="space-y-1.5"><Label htmlFor="d-inv">Invalid</Label><Input id="d-inv" aria-invalid defaultValue="" aria-describedby="d-inv-e" /><p id="d-inv-e" className="text-xs text-destructive">Type or speak the guest's name.</p></div>
          <div className="space-y-1.5"><Label htmlFor="d-dis">Disabled</Label><Input id="d-dis" disabled defaultValue="Locked" /></div>
          <div className="space-y-1.5">
            <Label htmlFor="d-sel">Select</Label>
            <Select defaultValue="human"><SelectTrigger id="d-sel" className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="human">Person</SelectItem><SelectItem value="object_brand">Brand or object</SelectItem><SelectItem value="topic">Topic</SelectItem></SelectContent></Select>
          </div>
          <div className="space-y-1.5 md:col-span-2"><Label htmlFor="d-ta">Textarea</Label><Textarea id="d-ta" placeholder="The hook is stronger because…" /></div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-[13px]"><Checkbox defaultChecked /> YouTube</label>
            <label className="flex items-center gap-2 text-[13px]"><Checkbox /> Instagram</label>
            <label className="flex items-center gap-2 text-[13px]"><Switch defaultChecked /> Live simulation</label>
          </div>
          <RadioGroup defaultValue="B" className="flex gap-4" aria-label="Final choice">
            <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="A" /> Go with A</label>
            <label className="flex items-center gap-2 text-[13px]"><RadioGroupItem value="B" /> Go with B</label>
          </RadioGroup>
          <ToggleGroup type="single" variant="outline" size="sm" defaultValue="10" aria-label="Length">
            {["3", "5", "10", "15"].map((m) => <ToggleGroupItem key={m} value={m} className="px-3">{m} min</ToggleGroupItem>)}
          </ToggleGroup>
          <Tabs defaultValue="open" className="w-full">
            <TabsList><TabsTrigger value="open">Open</TabsTrigger><TabsTrigger value="done">Done</TabsTrigger></TabsList>
            <TabsContent value="open" className="text-[13px] text-muted-foreground">Open tasks.</TabsContent>
            <TabsContent value="done" className="text-[13px] text-muted-foreground">Done tasks.</TabsContent>
          </Tabs>
        </div>
      </Block>

      <Block id="voice" title="Voice and files">
        <div className="flex flex-wrap items-center gap-3 text-[13px]">
          <span className="flex items-center gap-1">Context <MicButton label="context" onText={(t) => toast(`Transcript: ${t}`)} /></span>
          <CopyButton text="Using image 1 (studio angle A4)…" />
          <span>Press <Kbd>g</Kbd> <Kbd>e</Kbd> for episodes, <Kbd>/</Kbd> to search.</span>
        </div>
        <DropZone files={files} onChange={setFiles} label="Drop the generated images here" hint="Several files at once is fine." className="max-w-xl" />
        <DropZone files={[]} onChange={() => {}} disabled label="Disabled while uploading" className="max-w-xl" />
      </Block>

      <Block id="events" title="Event rows">
        <ol className="max-w-2xl divide-y rounded-lg border bg-card p-1">
          <li><EventRow event={ev({ payload: { pct: 56 } })} /></li>
          <li><EventRow event={ev({ type: "gate.opened", actor: "system", stage: "g3_script", summary: "G3 Script is waiting for you: 3 options." })} selected /></li>
          <li><EventRow event={ev({ type: "qa.failed", actor: "system", stage: "qa", status: "warn", summary: "QA: 3 of 24 clips failed lip-sync." })} /></li>
          <li><EventRow event={ev({ type: "gpu.failed", status: "error", summary: "CUDA out of memory on 720p; retrying at 640p." })} showEpisode /></li>
          <li><EventRow event={ev({ type: "claude.task_completed", actor: "claude", stage: "research", summary: "Factsheet written: 42 facts, 19 sources.", duration_ms: 5_880_000 })} fresh /></li>
        </ol>
      </Block>

      <Block id="artifacts" title="Artifact previews">
        <div className="grid max-w-4xl gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <ArtifactPreview path="episodes/20261205-amul/frames/A4-012.png" />
          <ArtifactPreview path="episodes/20261205-amul/clips/A3-007_v1.mp4" />
          <div className="space-y-4">
            <ArtifactPreview path="episodes/20261205-amul/guest/voice/candidate_3.wav" />
            <ArtifactPreview path="episodes/20261205-amul/shots.json" />
          </div>
        </div>
      </Block>

      <Block id="feedback" title="Feedback: toasts, empty, error, loading">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => toast("G8 Shot picks is waiting for you.", { action: { label: "Open gate", onClick: () => {} } })}>Toast with action</Button>
          <Button size="sm" variant="outline" onClick={() => toast.success("G3 Script decided: B.")}>Success toast</Button>
          <Button size="sm" variant="outline" onClick={() => toast.error("Retry of A4-019 hit CUDA out of memory.")}>Error toast</Button>
        </div>
        <div className="grid max-w-4xl gap-4 md:grid-cols-2">
          <EmptyState icon={<Inbox className="size-5" />} title="Nothing is waiting on you" action={<Button size="sm" variant="outline">Watch the timeline</Button>}>New gates and manual tasks show up here the moment they open.</EmptyState>
          <ErrorState error={new ApiError(0, { code: "network", message: "Can't reach the local server.", hint: "Check that `enc web` is running on 127.0.0.1:8787." })} onRetry={() => {}} />
          <RowsSkeleton rows={2} />
          <div className="space-y-2"><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" /><Skeleton className="h-24 w-full" /></div>
        </div>
      </Block>

      <Block id="overlays" title="Overlays">
        <div className="flex flex-wrap gap-2">
          <Tooltip><TooltipTrigger asChild><Button size="sm" variant="outline">Tooltip</Button></TooltipTrigger><TooltipContent>G3 Script: Waiting for you</TooltipContent></Tooltip>
          <Dialog>
            <DialogTrigger asChild><Button size="sm" variant="outline">Dialog</Button></DialogTrigger>
            <DialogContent>
              <DialogHeader><DialogTitle>Stop every RunPod pod?</DialogTitle><DialogDescription>Running jobs are lost and retried tomorrow.</DialogDescription></DialogHeader>
              <DialogFooter><Button variant="outline">Keep running</Button><Button variant="destructive">Stop all pods</Button></DialogFooter>
            </DialogContent>
          </Dialog>
          <Sheet>
            <SheetTrigger asChild><Button size="sm" variant="outline">Sheet (phone event detail)</Button></SheetTrigger>
            <SheetContent side="bottom" className="px-4 pb-6"><SheetHeader className="px-0"><SheetTitle>Event</SheetTitle><SheetDescription>Payload and artifacts.</SheetDescription></SheetHeader></SheetContent>
          </Sheet>
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button size="sm" variant="outline">Menu</Button></DropdownMenuTrigger>
            <DropdownMenuContent><DropdownMenuLabel>Episode</DropdownMenuLabel><DropdownMenuSeparator /><DropdownMenuItem>Open timeline</DropdownMenuItem><DropdownMenuItem>Run</DropdownMenuItem></DropdownMenuContent>
          </DropdownMenu>
        </div>
      </Block>

      <Block id="data" title="Tables and progress">
        <div className="max-w-xl space-y-4">
          <div className="rounded-lg border bg-card">
            <Table className="text-[13px]">
              <TableHeader><TableRow><TableHead className="h-8 text-xs">Episode</TableHead><TableHead className="h-8 text-xs">Stage</TableHead><TableHead className="h-8 text-right text-xs">Cost</TableHead></TableRow></TableHeader>
              <TableBody>
                <TableRow><TableCell className="py-1.5">Amul</TableCell><TableCell className="py-1.5 text-muted-foreground">Shot generation</TableCell><TableCell className="tnum py-1.5 text-right">$4.86</TableCell></TableRow>
                <TableRow><TableCell className="py-1.5">Bhagat Singh</TableCell><TableCell className="py-1.5 text-muted-foreground">Released</TableCell><TableCell className="tnum py-1.5 text-right">$11.42</TableCell></TableRow>
              </TableBody>
            </Table>
          </div>
          <Progress value={56} aria-label="Example progress 56%" className="h-1.5" />
          <Progress value={92} aria-label="Example progress 92%" className="h-2 [&>[data-slot=progress-indicator]]:bg-state-gpu" />
        </div>
      </Block>
    </div>
  );
}
