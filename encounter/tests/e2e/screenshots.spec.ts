// Screenshots of every page at 1440 and 390 px, light and dark (spec §12 M1, §20.1).
import { expect, test } from "@playwright/test";
import { prepare, settle, shot } from "./helpers";

const PAGES: [string, string, string][] = [
  ["episodes", "/", "Episodes"],
  ["new-episode", "/new", "New episode"],
  ["timeline", "/timeline", "Timeline"],
  ["episode-timeline", "/episodes/20261205-amul", "Amul"],
  ["gate", "/episodes/20261208-swami-vivekananda/gates/g3_script", "G3 Script"],
  ["gate-quick", "/episodes/20261212-apj-abdul-kalam/gates/g1_brief", "G1 Brief"],
  ["inbox", "/inbox", "Gate inbox"],
  ["claude-tasks", "/claude-tasks?status=all", "Claude tasks"],
  ["manual-tasks", "/manual-tasks", "Manual tasks"],
  ["system", "/system", "System"],
  ["design", "/design", "Design system"],
];
const SIZES = [
  { w: 1440, h: 900 },
  { w: 390, h: 844 },
];

for (const theme of ["light", "dark"] as const) {
  for (const size of SIZES) {
    for (const [name, path, heading] of PAGES) {
      test(`${name} ${size.w} ${theme}`, async ({ page }) => {
        const errors: string[] = [];
        page.on("pageerror", (e) => errors.push(String(e)));
        await page.setViewportSize({ width: size.w, height: size.h });
        await prepare(page, { theme });
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
        await settle(page);
        await page.screenshot({ path: shot(`${name}-${size.w}-${theme}`), fullPage: true, animations: "disabled" });
        expect(errors).toEqual([]);
        // No horizontal overflow at any width.
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow).toBeLessThanOrEqual(0);
      });
    }
  }
}
