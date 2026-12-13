// TanStack Query hooks: server state for every page. Live updates arrive over SSE and patch or
// invalidate these keys (see live.tsx), so pages never poll except /health (a slow 30 s refresh).
import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { api } from "./client";
import type { Event, Gate, GateDecide, GateId, GatePick, ManualTask, TaskState } from "./types";

export const qk = {
  health: ["health"] as const,
  episodes: ["episodes"] as const,
  episode: (id: string) => ["episodes", id] as const,
  gates: ["gates", "open"] as const,
  gate: (ep: string, gate: string) => ["gate", ep, gate] as const,
  events: (episodeId: string | null) => ["events", episodeId ?? "all"] as const,
  claudeTasks: (status?: TaskState) => ["claude-tasks", status ?? "all"] as const,
  manualTasks: ["manual-tasks"] as const,
};

export const useHealth = () => useQuery({ queryKey: qk.health, queryFn: ({ signal }) => api.health(signal), refetchInterval: 30_000 });
export const useEpisodes = () => useQuery({ queryKey: qk.episodes, queryFn: ({ signal }) => api.episodes(signal) });
export const useEpisode = (id: string) =>
  useQuery({ queryKey: qk.episode(id), queryFn: ({ signal }) => api.episode(id, signal), enabled: !!id });
export const useOpenGates = () => useQuery({ queryKey: qk.gates, queryFn: ({ signal }) => api.gates("open", signal) });
export const useGate = (ep: string, gate: GateId) =>
  useQuery({ queryKey: qk.gate(ep, gate), queryFn: ({ signal }) => api.gate(ep, gate, signal) });
export const useEvents = (episodeId: string | null) =>
  useQuery({
    queryKey: qk.events(episodeId),
    queryFn: ({ signal }) => api.events({ episode_id: episodeId ?? undefined, limit: 300 }, signal),
    staleTime: Infinity, // kept fresh by the stream
  });
export const useClaudeTasks = () => useQuery({ queryKey: qk.claudeTasks(), queryFn: ({ signal }) => api.claudeTasks(undefined, signal) });
export const useManualTasks = () => useQuery({ queryKey: qk.manualTasks, queryFn: ({ signal }) => api.manualTasks(signal) });

/** Prepends a live event to every cached event list it belongs to. Returns true if it was new. */
export function addEventToCache(qc: ReturnType<typeof useQueryClient>, ev: Event) {
  const keys: QueryKey[] = [qk.events(null)];
  if (ev.episode_id) keys.push(qk.events(ev.episode_id));
  for (const key of keys) {
    qc.setQueryData<Event[]>(key, (old) => (old && !old.some((e) => e.id === ev.id) ? [ev, ...old] : old));
  }
}

export function useRunEpisode() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.runEpisode(id),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.episodes }),
  });
}

function useGateMutation<V>(ep: string, gate: GateId, fn: (v: V) => Promise<Gate>, optimistic?: (g: Gate, v: V) => Gate) {
  const qc = useQueryClient();
  const key = qk.gate(ep, gate);
  return useMutation({
    mutationFn: fn,
    onMutate: async (v: V) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData<Gate>(key);
      if (prev && optimistic) qc.setQueryData(key, optimistic(prev, v));
      return { prev };
    },
    onError: (_e, _v, ctx) => {
      if (ctx?.prev) qc.setQueryData(key, ctx.prev); // rollback
    },
    onSuccess: (g) => qc.setQueryData(key, g),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.gates });
      qc.invalidateQueries({ queryKey: qk.episodes });
    },
  });
}

export const usePickGate = (ep: string, gate: GateId, optimistic?: (g: Gate, v: GatePick) => Gate) =>
  useGateMutation(ep, gate, (v: GatePick) => api.pickGate(ep, gate, v), optimistic);
export const useWhyGate = (ep: string, gate: GateId) =>
  useGateMutation(ep, gate, (text: string) => api.whyGate(ep, gate, { text }), (g, text) => ({
    ...g, status: "debating", rounds: [...g.rounds, { who: "user", text, at: new Date().toISOString() }],
  }));
export const useDecideGate = (ep: string, gate: GateId) =>
  useGateMutation(ep, gate, (v: GateDecide) => api.decideGate(ep, gate, v));

export function useUploadManual() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, files }: { id: string; files: File[] }) => api.uploadManualTask(id, files),
    onMutate: async ({ id, files }) => {
      await qc.cancelQueries({ queryKey: qk.manualTasks });
      const prev = qc.getQueryData<ManualTask[]>(qk.manualTasks);
      qc.setQueryData<ManualTask[]>(qk.manualTasks, (old) =>
        old?.map((t) => (t.id === id ? { ...t, status: "uploaded", uploads: [...t.uploads, ...files.map((f) => `pending/${f.name}`)] } : t)),
      );
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx?.prev && qc.setQueryData(qk.manualTasks, ctx.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.manualTasks }),
  });
}

export function usePickManual() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, path }: { id: string; path: string }) => api.pickManualTask(id, path),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.manualTasks }),
  });
}

export function useDoneManual() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.doneManualTask(id),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.manualTasks }),
  });
}
