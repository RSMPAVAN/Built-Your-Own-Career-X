// Voice input: MediaRecorder in the browser -> POST /api/transcribe (faster-whisper in M2).
import { Loader2, Mic, Square } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

export type RecState = "idle" | "recording" | "transcribing";

export function useRecorder(onText: (text: string) => void) {
  const [state, setState] = useState<RecState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(0);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const tick = useRef<number | null>(null);
  const cb = useRef(onText);
  cb.current = onText;

  const cleanup = () => {
    if (tick.current) window.clearInterval(tick.current);
    tick.current = null;
    rec.current?.stream.getTracks().forEach((t) => t.stop());
    rec.current = null;
  };
  useEffect(() => cleanup, []);

  const start = useCallback(async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("This browser can't record audio. Type instead.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(stream);
      chunks.current = [];
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      r.onstop = async () => {
        const blob = new Blob(chunks.current, { type: r.mimeType || "audio/webm" });
        cleanup();
        setState("transcribing");
        try {
          const t = await api.transcribe(blob);
          cb.current(t.text);
          setState("idle");
        } catch (e) {
          setError(e instanceof ApiError ? e.message : "Transcription failed. Try again.");
          setState("idle");
        }
      };
      rec.current = r;
      r.start();
      setSeconds(0);
      tick.current = window.setInterval(() => setSeconds((s) => s + 1), 1000);
      setState("recording");
    } catch {
      setError("Microphone blocked. Allow it in the browser's site settings, or type instead.");
      setState("idle");
    }
  }, []);

  const stop = useCallback(() => rec.current?.state === "recording" && rec.current.stop(), []);
  const toggle = useCallback(() => (state === "recording" ? stop() : state === "idle" ? start() : undefined), [state, start, stop]);
  return { state, error, seconds, start, stop, toggle };
}

export function MicButton({ label, onText }: { label: string; onText: (text: string) => void }) {
  const r = useRecorder(onText);
  const name = r.state === "recording" ? `Stop recording ${label}` : `Speak ${label}`;
  return (
    <span className="inline-flex items-center gap-1">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            size="icon-xs"
            variant="ghost"
            onClick={r.toggle}
            disabled={r.state === "transcribing"}
            aria-label={name}
            aria-pressed={r.state === "recording"}
            className={cn(r.state === "recording" && "bg-danger-soft text-destructive hover:bg-danger-soft")}
          >
            {r.state === "recording" ? <Square aria-hidden /> : r.state === "transcribing" ? <Loader2 aria-hidden className="animate-spin" /> : <Mic aria-hidden />}
          </Button>
        </TooltipTrigger>
        <TooltipContent>{r.state === "recording" ? `Recording ${r.seconds}s · click to stop` : name}</TooltipContent>
      </Tooltip>
      {r.error && <span role="alert" className="text-xs text-destructive">{r.error}</span>}
    </span>
  );
}
