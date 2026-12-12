import type { Page } from "@playwright/test";

/** Deterministic mock: no live simulation, no artificial latency, fixed theme. */
export async function prepare(page: Page, opts: { theme?: "light" | "dark"; sim?: boolean; latency?: number } = {}) {
  await page.addInitScript(({ theme, sim, latency }) => {
    localStorage.setItem("enc.theme", theme);
    localStorage.setItem("enc.sim", sim ? "on" : "off");
    localStorage.setItem("enc.latency", String(latency));
  }, { theme: opts.theme ?? "light", sim: opts.sim ?? false, latency: opts.latency ?? 0 });
}

export async function settle(page: Page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.locator('[aria-busy="true"]').first().waitFor({ state: "detached", timeout: 5000 }).catch(() => {});
  await page.waitForTimeout(400);
}

import path from "node:path";
/** Screenshot path inside tests/e2e/screenshots, independent of the working directory. */
export const shot = (name: string) => path.join(__dirname, "screenshots", `${name}.png`);
