// Inline artifact preview (§14.6): image, audio, video, JSON; anything else is a download link.
import { useQuery } from "@tanstack/react-query";
import { Download, FileJson } from "lucide-react";
import { artifactUrl } from "@/api/client";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export type ArtifactKind = "image" | "audio" | "video" | "json" | "other";

export function artifactKind(path: string): ArtifactKind {
  const p = path.toLowerCase();
  if (/\.(png|jpe?g|webp|gif)$/.test(p)) return "image";
  if (/\.(wav|mp3|m4a|ogg)$/.test(p) || /read_through|\/voice\//.test(p)) return "audio";
  if (/\.(mp4|webm|mov)$/.test(p)) return "video";
  if (/\.json$/.test(p)) return "json";
  return "other";
}

export const fileName = (p: string) => p.split("/").pop() ?? p;

function JsonPreview({ url }: { url: string }) {
  const q = useQuery({ queryKey: ["artifact", url], queryFn: async () => (await fetch(url)).json() as Promise<unknown>, staleTime: Infinity });
  if (q.isPending) return <Skeleton className="h-24 w-full" />;
  if (q.isError) return <p className="text-xs text-destructive">Couldn't read this file.</p>;
  return (
    <pre className="max-h-64 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{JSON.stringify(q.data, null, 2)}</pre>
  );
}

export function ArtifactPreview({ path, episodeId, className, compact }: { path: string; episodeId?: string | null; className?: string; compact?: boolean }) {
  const url = artifactUrl(path, episodeId);
  const kind = artifactKind(path);
  return (
    <figure className={cn("min-w-0 space-y-1.5", className)}>
      {kind === "image" && (
        <img src={url} alt={`Preview of ${fileName(path)}`} width={640} height={360} loading="lazy" className="aspect-video w-full rounded-md border bg-muted object-cover" />
      )}
      {kind === "video" && (
        <video src={url} controls muted playsInline preload="metadata" width={640} height={360} className="aspect-video w-full rounded-md border bg-black" aria-label={`Video ${fileName(path)}`} />
      )}
      {kind === "audio" && <audio src={url} controls preload="none" className="w-full" aria-label={`Audio ${fileName(path)}`} />}
      {kind === "json" && !compact && <JsonPreview url={url} />}
      <figcaption className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        {kind === "json" && <FileJson aria-hidden className="size-3.5 shrink-0" />}
        <span className="truncate font-mono" title={path} translate="no">{fileName(path)}</span>
        <a href={url} download className="ml-auto shrink-0 rounded-sm p-1 hover:text-foreground" aria-label={`Download ${fileName(path)}`}>
          <Download aria-hidden className="size-3.5" />
        </a>
      </figcaption>
    </figure>
  );
}
