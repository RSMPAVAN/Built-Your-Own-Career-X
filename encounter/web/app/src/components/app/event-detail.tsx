// Event detail: metadata, JSON payload, and inline previews of its artifacts (§14.6 Timeline).
import type { Event } from "@/api/types";
import { Separator } from "@/components/ui/separator";
import { formatDuration, stageLabel } from "@/lib/format";
import { ArtifactPreview } from "./artifact-preview";
import { ACTOR_LABEL } from "./event-row";
import { Time } from "./time";

export function EventDetail({ event: ev }: { event: Event }) {
  const meta: [string, React.ReactNode][] = [
    ["Time", <Time iso={ev.ts} />],
    ["Type", <span className="font-mono" translate="no">{ev.type}</span>],
    ["Actor", ACTOR_LABEL[ev.actor]],
    ["Stage", stageLabel(ev.stage)],
    ["Status", ev.status],
    ["Episode", ev.episode_id ? <span translate="no">{ev.episode_id}</span> : "System"],
  ];
  if (ev.duration_ms != null) meta.push(["Duration", formatDuration(ev.duration_ms)]);
  if (ev.run_id) meta.push(["Run", <span className="font-mono">{ev.run_id}</span>]);
  return (
    <div className="space-y-4 text-[13px]">
      <p className="text-sm">{ev.summary}</p>
      <dl className="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1.5">
        {meta.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="min-w-0 break-words">{v}</dd>
          </div>
        ))}
      </dl>
      {ev.artifacts.length > 0 && (
        <>
          <Separator />
          <div className="space-y-3">
            <h3 className="text-xs font-medium text-muted-foreground">Artifacts</h3>
            {ev.artifacts.map((p) => (
              <ArtifactPreview key={p} path={p} episodeId={ev.episode_id} />
            ))}
          </div>
        </>
      )}
      <Separator />
      <div className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">Payload</h3>
        <pre className="max-h-80 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">
          {JSON.stringify({ id: ev.id, payload: ev.payload, versions: ev.versions, parent_id: ev.parent_id, correlation_id: ev.correlation_id }, null, 2)}
        </pre>
      </div>
    </div>
  );
}
