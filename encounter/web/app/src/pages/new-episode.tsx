// New episode (§14.6 page 2, §7.2): every brief field, grouped; mic per field; "Speak the full brief";
// uploads. Only the guest's name is required; empty fields are shown as auto (C8 context fence).
import { Loader2, Mic, Square } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { ApiError, api } from "@/api/client";
import type { BriefField, BriefKey, EpisodeCreate } from "@/api/types";
import { DropZone } from "@/components/app/drop-zone";
import { MicButton, useRecorder } from "@/components/app/mic";
import { PageHeader } from "@/components/app/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useQueryClient } from "@tanstack/react-query";
import { qk } from "@/api/queries";
import { cn } from "@/lib/utils";

type Kind = "text" | "textarea" | "list" | "date" | "select" | "duration" | "number" | "checks" | "url";

interface FieldDef {
  key: BriefKey;
  label: string;
  kind: Kind;
  placeholder?: string;
  auto?: string; // what happens when left empty
  options?: [string, string][];
  wide?: boolean;
  min?: number;
  max?: number;
}

const LANGS: [string, string][] = [["en", "English"], ["hi", "Hindi"], ["te", "Telugu"], ["guest", "Guest's language"]];

const GROUPS: { title: string; description: string; fields: FieldDef[] }[] = [
  {
    title: "Basics",
    description: "Who, when and how long.",
    fields: [
      { key: "guest_name", label: "Guest name", kind: "text", placeholder: "Swami Vivekananda…" },
      { key: "guest_type", label: "Guest type", kind: "select", options: [["human", "Person"], ["object_brand", "Brand or object"], ["topic", "Topic"]], auto: "Guessed from the name" },
      { key: "occasion", label: "Occasion", kind: "text", placeholder: "National Youth Day…", auto: "Nearest anniversary or none" },
      { key: "air_date", label: "Air date", kind: "date", auto: "Next free slot in the release tracker" },
      { key: "duration_min", label: "Length", kind: "duration", auto: "10 min" },
      { key: "audio_language", label: "Audio language", kind: "select", options: LANGS, auto: "English" },
      { key: "extra_audio_tracks", label: "Extra audio tracks", kind: "checks", options: LANGS.slice(0, 3), auto: "None" },
      { key: "deadline", label: "Deadline", kind: "date", auto: "None" },
    ],
  },
  {
    title: "Story",
    description: "What the episode says. Lists take one item per line.",
    fields: [
      { key: "target_audience", label: "Target audience", kind: "text", placeholder: "College students…", auto: "Guessed from the occasion" },
      { key: "context", label: "Context", kind: "textarea", wide: true, placeholder: "What to focus on, what you know already…", auto: "From research only" },
      { key: "key_message", label: "Key message", kind: "text", wide: true, placeholder: "One sentence the viewer keeps…", auto: "Chosen with the slices" },
      { key: "must_include", label: "Must include", kind: "list", placeholder: "Chicago, 11 September 1893…", auto: "Nothing forced" },
      { key: "must_avoid", label: "Must avoid", kind: "list", placeholder: "Miracle claims…", auto: "House rules only" },
      { key: "facts_to_use", label: "Facts to use", kind: "list", wide: true, placeholder: "A fact with its source URL…", auto: "From research, every fact with a URL" },
      { key: "tone", label: "Tone", kind: "text", placeholder: "Warm, one hard question…", auto: "Matched to the guest" },
      { key: "cold_open_line", label: "Cold open line", kind: "text", placeholder: "You were given three minutes…", auto: "Written with the script" },
    ],
  },
  {
    title: "Brand",
    description: "Only for brand or client episodes.",
    fields: [
      { key: "client_name", label: "Client", kind: "text", placeholder: "Spec episode…", auto: "None" },
      { key: "business_goal", label: "Business goal", kind: "text", placeholder: "Portfolio piece…", auto: "None" },
      { key: "cta_line", label: "Call to action", kind: "text", placeholder: "Which story next?…", auto: "Channel default" },
      { key: "cta_link", label: "CTA link", kind: "url", placeholder: "https://…", auto: "None" },
      { key: "product_mentions_max", label: "Product mentions (max)", kind: "number", min: 0, max: 10, auto: "3" },
    ],
  },
  {
    title: "Look & sound",
    description: "Guest appearance, voice and the room's mood. The studio itself never changes.",
    fields: [
      { key: "guest_appearance_notes", label: "Guest appearance", kind: "textarea", placeholder: "Ochre robe and turban…", auto: "From archive photos" },
      { key: "guest_voice_notes", label: "Guest voice", kind: "textarea", placeholder: "Calm, measured…", auto: "Voice Director's description" },
      { key: "lighting_mood", label: "Lighting mood", kind: "text", placeholder: "Warm evening…", auto: "Matched to the story" },
      { key: "props", label: "Table props", kind: "text", placeholder: "Brass lamp…", auto: "Art Director's pick" },
      { key: "music_mood", label: "Music mood", kind: "text", placeholder: "Sparse tanpura…", auto: "Channel default" },
      { key: "thumbnail_text", label: "Thumbnail text", kind: "text", placeholder: "Owned by farmers?…", auto: "Three options at G10" },
    ],
  },
  {
    title: "Delivery",
    description: "Where it goes and what you are uploading.",
    fields: [
      { key: "platforms", label: "Platforms", kind: "checks", options: [["youtube", "YouTube"], ["youtube_shorts", "Shorts"], ["instagram", "Instagram"]], auto: "YouTube + Instagram" },
      { key: "num_shorts", label: "Number of Shorts", kind: "number", min: 0, max: 12, auto: "8" },
    ],
  },
];

type Values = Partial<Record<BriefKey, unknown>>;

const isEmpty = (v: unknown) => v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0);

function toBrief(values: Values, uploads: File[]): EpisodeCreate["brief"] {
  const out: Partial<Record<BriefKey, BriefField>> = {};
  for (const [k, raw] of Object.entries(values) as [BriefKey, unknown][]) {
    let v = raw;
    if (typeof v === "string") v = v.trim();
    if (["must_include", "must_avoid", "facts_to_use"].includes(k) && typeof v === "string") {
      v = v.split("\n").map((s) => s.trim()).filter(Boolean);
    }
    if (!isEmpty(v)) out[k] = { value: v, source: "user", note: "" };
  }
  // No upload endpoint for briefs in the contract yet: send file names (see handoff, contract requests).
  if (uploads.length) out.uploads = { value: uploads.map((f) => f.name), source: "user", note: "" };
  return out as EpisodeCreate["brief"];
}

function FieldControl({ def, value, onChange, invalid }: { def: FieldDef; value: unknown; onChange: (v: unknown) => void; invalid?: boolean }) {
  const id = `f-${def.key}`;
  const common = { id, name: def.key, "aria-invalid": invalid || undefined, autoComplete: "off" } as const;
  switch (def.kind) {
    case "textarea":
    case "list":
      return <Textarea {...common} rows={def.kind === "list" ? 3 : 3} value={(value as string) ?? ""} placeholder={def.placeholder} onChange={(e) => onChange(e.target.value)} className="text-[13px]" />;
    case "date":
      return <Input {...common} type="date" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} className="text-[13px]" />;
    case "url":
      return <Input {...common} type="url" inputMode="url" spellCheck={false} value={(value as string) ?? ""} placeholder={def.placeholder} onChange={(e) => onChange(e.target.value)} className="text-[13px]" />;
    case "number":
      return (
        <Input {...common} type="number" inputMode="numeric" min={def.min} max={def.max} value={(value as string) ?? ""} placeholder={def.auto} onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))} className="tnum w-28 text-[13px]" />
      );
    case "select":
      return (
        <Select value={(value as string) ?? ""} onValueChange={onChange}>
          <SelectTrigger id={id} className="w-full text-[13px]" aria-label={def.label}>
            <SelectValue placeholder={`Auto: ${def.auto}`} />
          </SelectTrigger>
          <SelectContent>
            {def.options!.map(([v, l]) => (
              <SelectItem key={v} value={v}>{l}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      );
    case "duration":
      return (
        <ToggleGroup id={id} type="single" variant="outline" size="sm" value={value ? String(value) : ""} onValueChange={(v) => onChange(v ? Number(v) : "")} aria-label="Length in minutes">
          {[3, 5, 10, 15].map((m) => (
            <ToggleGroupItem key={m} value={String(m)} className="tnum px-3 text-[13px]" aria-label={`${m} minutes`}>
              {m} min
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      );
    case "checks": {
      const list = (value as string[]) ?? [];
      return (
        <div id={id} role="group" aria-label={def.label} className="flex flex-wrap gap-x-4 gap-y-2 pt-1">
          {def.options!.map(([v, l]) => (
            <label key={v} className="flex cursor-pointer items-center gap-2 text-[13px]">
              <Checkbox checked={list.includes(v)} onCheckedChange={(c) => onChange(c ? [...list, v] : list.filter((x) => x !== v))} />
              {l}
            </label>
          ))}
        </div>
      );
    }
    default:
      return <Input {...common} value={(value as string) ?? ""} placeholder={def.placeholder} onChange={(e) => onChange(e.target.value)} className="text-[13px]" required={def.key === "guest_name"} />;
  }
}

function Field({ def, value, onChange, error }: { def: FieldDef; value: unknown; onChange: (v: unknown) => void; error?: string }) {
  const filled = !isEmpty(value);
  const speakable = ["text", "textarea", "list"].includes(def.kind);
  return (
    <div className={cn("space-y-1.5", def.wide && "md:col-span-2")}>
      <div className="flex min-h-6 items-center gap-2">
        <Label htmlFor={`f-${def.key}`} className="text-[13px]">
          {def.label}
          {def.key === "guest_name" && <span className="text-destructive" aria-hidden> *</span>}
        </Label>
        {def.key !== "guest_name" &&
          (filled ? (
            <Badge variant="outline" className="h-5 border-teal-text/30 px-1.5 text-[11px] font-normal text-teal-text">Yours</Badge>
          ) : (
            <Badge variant="outline" className="h-5 px-1.5 text-[11px] font-normal text-muted-foreground" title="Left empty: Claude fills it and tags it auto">Auto</Badge>
          ))}
        {speakable && (
          <span className="ml-auto">
            <MicButton label={def.label} onText={(t) => onChange(isEmpty(value) ? t : `${value}${def.kind === "list" ? "\n" : " "}${t}`)} />
          </span>
        )}
      </div>
      <FieldControl def={def} value={value} onChange={onChange} invalid={!!error} />
      {error ? (
        <p id={`f-${def.key}-error`} role="alert" className="text-xs text-destructive">{error}</p>
      ) : (
        def.auto && !filled && <p className="text-xs text-muted-foreground">If empty: {def.auto}</p>
      )}
    </div>
  );
}

function FullBriefRecorder({ transcript, setTranscript }: { transcript: string; setTranscript: (t: string) => void }) {
  const r = useRecorder((t) => setTranscript(transcript ? `${transcript} ${t}` : t));
  return (
    <section aria-label="Speak the full brief" className="space-y-3 rounded-lg border bg-card p-4">
      <div className="space-y-1">
        <h2 className="text-sm font-medium">Speak the full brief</h2>
        <p className="text-xs text-muted-foreground">Talk for as long as you like. Claude maps what you say to the fields at intake; anything you type below wins.</p>
      </div>
      <div className="flex items-center gap-3">
        <Button type="button" variant={r.state === "recording" ? "destructive" : "outline"} size="sm" onClick={r.toggle} disabled={r.state === "transcribing"} aria-pressed={r.state === "recording"}>
          {r.state === "recording" ? <Square aria-hidden /> : r.state === "transcribing" ? <Loader2 aria-hidden className="animate-spin" /> : <Mic aria-hidden />}
          {r.state === "recording" ? "Stop" : r.state === "transcribing" ? "Transcribing…" : transcript ? "Record more" : "Record"}
        </Button>
        {r.state === "recording" && <span className="tnum text-xs text-destructive" aria-live="polite">Recording {Math.floor(r.seconds / 60)}:{String(r.seconds % 60).padStart(2, "0")}</span>}
      </div>
      {r.error && <p role="alert" className="text-xs text-destructive">{r.error}</p>}
      <div className="space-y-1.5">
        <Label htmlFor="transcript" className="text-[13px]">Transcript</Label>
        <Textarea id="transcript" name="transcript" rows={4} value={transcript} onChange={(e) => setTranscript(e.target.value)} placeholder="Your spoken brief appears here; you can edit it…" className="text-[13px]" />
      </div>
    </section>
  );
}

export default function NewEpisodePage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [values, setValues] = useState<Values>({});
  const [uploads, setUploads] = useState<File[]>([]);
  const [transcript, setTranscript] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [pending, setPending] = useState(false);
  const done = useRef(false);

  const dirty = Object.values(values).some((v) => !isEmpty(v)) || uploads.length > 0 || !!transcript;
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty && !done.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const counts = useMemo(() => {
    const all = GROUPS.flatMap((g) => g.fields).length + 1; // + uploads
    const yours = Object.values(values).filter((v) => !isEmpty(v)).length + (uploads.length ? 1 : 0);
    return { yours, auto: all - yours };
  }, [values, uploads]);

  const set = (k: BriefKey) => (v: unknown) => {
    setValues((s) => ({ ...s, [k]: v }));
    if (k === "guest_name") setNameError(null);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    if (isEmpty(String(values.guest_name ?? "").trim())) {
      setNameError("Type or speak the guest's name. Everything else is optional.");
      document.getElementById("f-guest_name")?.focus();
      return;
    }
    setPending(true);
    try {
      const ep = await api.createEpisode({ brief: toBrief(values, uploads), transcript: transcript || null });
      done.current = true;
      qc.invalidateQueries({ queryKey: qk.episodes });
      toast.success(`Episode created for ${ep.guest_name}.`);
      navigate(`/episodes/${ep.id}`);
    } catch (err) {
      setSubmitError(err instanceof ApiError ? err : new ApiError(0, { code: "unknown", message: "Couldn't create the episode.", hint: null }));
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate>
      <PageHeader title="New episode" description="Only the guest's name is required. Empty fields are filled by Claude and marked auto for review at G1." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-8">
          {GROUPS.map((g, gi) => (
            <section key={g.title} aria-labelledby={`g-${gi}`} className="space-y-4">
              <div>
                <h2 id={`g-${gi}`} className="text-sm font-medium">{g.title}</h2>
                <p className="text-xs text-muted-foreground">{g.description}</p>
              </div>
              <div className="grid gap-x-6 gap-y-4 md:grid-cols-2">
                {g.fields.map((f) => (
                  <Field key={f.key} def={f} value={values[f.key]} onChange={set(f.key)} error={f.key === "guest_name" ? nameError ?? undefined : undefined} />
                ))}
                {g.title === "Delivery" && (
                  <div className="space-y-1.5 md:col-span-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[13px] font-medium" id="uploads-label">Uploads</span>
                      <Badge variant="outline" className={cn("h-5 px-1.5 text-[11px] font-normal", uploads.length ? "border-teal-text/30 text-teal-text" : "text-muted-foreground")}>
                        {uploads.length ? "Yours" : "Auto"}
                      </Badge>
                    </div>
                    <DropZone files={uploads} onChange={setUploads} label="Drop photos, audio or documents" hint="Guest photos, archive audio, a client's brand kit. Several at once is fine." />
                  </div>
                )}
              </div>
              {gi < GROUPS.length - 1 && <Separator />}
            </section>
          ))}
        </div>
        <aside className="space-y-4 lg:sticky lg:top-16 lg:self-start">
          <FullBriefRecorder transcript={transcript} setTranscript={setTranscript} />
          <div className="space-y-3 rounded-lg border bg-card p-4">
            <p className="text-[13px]">
              <span className="tnum font-medium">{counts.yours}</span> fields from you ·{" "}
              <span className="tnum font-medium">{counts.auto}</span> auto
            </p>
            <p className="text-xs text-muted-foreground">After you create it: intake runs, Claude resolves the guest, and G1 Brief opens in your inbox.</p>
            {submitError && (
              <p role="alert" className="text-xs text-destructive">
                {submitError.message} {submitError.hint}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={pending}>
              {pending && <Loader2 aria-hidden className="animate-spin" />}
              {pending ? "Creating…" : "Create episode"}
            </Button>
          </div>
        </aside>
      </div>
    </form>
  );
}
