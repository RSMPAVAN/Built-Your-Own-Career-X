// Starts MSW in the browser (default in dev; VITE_MOCK=0 turns it off and /api goes to FastAPI).
import { setupWorker } from "msw/browser";
import { createDb } from "./db";
import { createHandlers } from "./handlers";

export const SIM_KEY = "enc.sim";

export async function startMockApi() {
  const db = createDb();
  const params = new URLSearchParams(location.search);
  if (params.has("sim")) localStorage.setItem(SIM_KEY, params.get("sim") === "off" ? "off" : "on");
  const simulate = () => localStorage.getItem(SIM_KEY) !== "off";
  const latencyMs = Number(localStorage.getItem("enc.latency") ?? 350);
  if (!simulate()) db.replyDelayMs = 1200;
  const worker = setupWorker(...createHandlers(db, { simulate, tickMs: 4000, latencyMs }));
  await worker.start({ onUnhandledRequest: "bypass", quiet: true });
  (window as unknown as { __mockDb: typeof db }).__mockDb = db;
  return db;
}
