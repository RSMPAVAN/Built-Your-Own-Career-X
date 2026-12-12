import "@fontsource-variable/inter";
import "./index.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";

// Mocks are on unless VITE_MOCK=0 (then /api is proxied to FastAPI on 127.0.0.1:8787).
const useMocks = import.meta.env.VITE_MOCK !== "0";

async function boot() {
  if (useMocks) {
    const { startMockApi } = await import("./mocks/browser");
    await startMockApi();
  }
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void boot();
