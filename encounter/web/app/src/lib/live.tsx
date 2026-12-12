// One SSE connection for the whole app: keeps caches fresh, raises toasts for background events,
// and exposes the connection status for the top bar (§20.1 real-time behaviour).
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { api, streamUrl } from "@/api/client";
import { addEventToCache, qk } from "@/api/queries";
import { connectEventStream, type StreamStatus } from "@/api/sse";
import type { Event } from "@/api/types";
import { isGateId } from "@/api/types";

interface LiveCtx {
  status: StreamStatus;
  /** Ids of events that arrived live in this session (for the slide-in highlight). */
  fresh: Set<string>;
}
const Ctx = createContext<LiveCtx>({ status: "connecting", fresh: new Set() });

export function LiveProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const freshRef = useRef(new Set<string>());
  const [, force] = useState(0);
  const navRef = useRef(navigate);
  navRef.current = navigate;

  useEffect(() => {
    const onEvent = (ev: Event) => {
      freshRef.current.add(ev.id);
      addEventToCache(qc, ev);
      force((n) => n + 1);
      if (ev.episode_id) qc.invalidateQueries({ queryKey: qk.episodes });
      if (ev.type.startsWith("gate.") && ev.episode_id && ev.stage) {
        qc.invalidateQueries({ queryKey: qk.gates });
        qc.invalidateQueries({ queryKey: qk.gate(ev.episode_id, ev.stage) });
      }
      if (ev.type.startsWith("claude.") || ev.type === "gate.reply") qc.invalidateQueries({ queryKey: ["claude-tasks"] });
      if (ev.type.startsWith("manual.")) qc.invalidateQueries({ queryKey: qk.manualTasks });
      if (ev.type.startsWith("gpu.") || ev.type.startsWith("cost.") || ev.status === "error") {
        qc.invalidateQueries({ queryKey: qk.health });
      }
      notify(ev, (to) => navRef.current(to));
    };
    return connectEventStream({
      url: streamUrl(),
      onEvent,
      onStatus: setStatus,
      backfill: (since) => api.events({ since, limit: 500 }),
    });
  }, [qc]);

  return <Ctx.Provider value={{ status, fresh: freshRef.current }}>{children}</Ctx.Provider>;
}

export const useLive = () => useContext(Ctx);

function notify(ev: Event, go: (to: string) => void) {
  if (ev.actor === "user") return; // your own actions already show inline
  if (ev.type === "gate.opened" && ev.episode_id && isGateId(ev.stage)) {
    const to = `/episodes/${ev.episode_id}/gates/${ev.stage}`;
    toast(ev.summary, { action: { label: "Open gate", onClick: () => go(to) } });
  } else if (ev.type === "gate.reply" && ev.episode_id && ev.stage) {
    if (location.pathname === `/episodes/${ev.episode_id}/gates/${ev.stage}`) return; // shown inline
    toast("Claude replied at the gate.", { description: String(ev.payload.text ?? "").slice(0, 120) });
  } else if (ev.status === "error" || ev.type === "stage.failed") {
    toast.error(ev.summary);
  } else if (ev.type === "gpu.pod_stopped" || ev.type === "qa.failed" || ev.type === "manual.requested") {
    toast(ev.summary);
  }
}
