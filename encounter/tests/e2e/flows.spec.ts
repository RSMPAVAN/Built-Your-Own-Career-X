// Click-throughs: gate protocol (desktop and phone), quick accept, manual upload with rollback,
// new episode, live stream, keyboard shortcuts.
import { expect, test } from "@playwright/test";
import { prepare, shot } from "./helpers";

const G3 = "/episodes/20261208-swami-vivekananda/gates/g3_script";

for (const size of [{ w: 1440, h: 900 }, { w: 390, h: 844 }]) {
  test(`gate: blind pick, disagree, why, Claude replies, decide (${size.w})`, async ({ page }) => {
    await page.setViewportSize({ width: size.w, height: size.h });
    await prepare(page, { latency: 150 });
    await page.goto(G3);
    // Claude's pick is hidden before the blind pick.
    await expect(page.getByText("Claude's pick", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Accept Claude's pick" })).toHaveCount(0); // G3 never allows quick accept
    await page.getByRole("radio", { name: "Option B" }).click();
    await page.getByRole("button", { name: "Pick B" }).click();
    await expect(page.getByText("You picked B. Claude picked A.")).toBeVisible();
    await expect(page.getByTestId("option-A").getByText("Claude's pick")).toBeVisible();
    await page.getByLabel("Why B?").fill("The Kanyakumari image is quieter and fits Youth Day.");
    await page.getByRole("button", { name: "Send to Claude" }).click();
    await expect(page.getByText("Claude is writing a reply")).toBeVisible();
    await expect(page.getByRole("list", { name: "Discussion" }).getByText("Fair point")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText("Round 2 of 2")).toBeVisible();
    await page.getByRole("button", { name: /^Decide B/ }).click();
    await expect(page.getByText("Decided: B", { exact: true })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: shot(`flow-gate-decided-${size.w}`), fullPage: true, animations: "disabled" });
    // The gate leaves the inbox.
    await page.getByRole("link", { name: "Back to inbox" }).click();
    await expect(page.getByTestId("inbox").getByText("G3 Script")).toHaveCount(0);
  });
}

test("gate: agreeing pick goes straight to decide", async ({ page }) => {
  await prepare(page);
  await page.goto(G3);
  await page.getByRole("radio", { name: "Option A" }).click();
  await page.getByRole("button", { name: "Pick A" }).click();
  await expect(page.getByText("Claude also picked A. You agree.")).toBeVisible();
  await expect(page.getByLabel("Why A?")).toHaveCount(0);
  await page.getByRole("button", { name: /^Decide A/ }).click();
  await expect(page.getByText("Decided: A", { exact: true })).toBeVisible();
});

test("gate: quick accept at G1 on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await prepare(page);
  await page.goto("/episodes/20261212-apj-abdul-kalam/gates/g1_brief");
  await page.getByRole("button", { name: "Accept Claude's pick" }).click();
  await expect(page.getByText("You accepted Claude's pick: A")).toBeVisible();
  await expect(page.getByText("Decided: A (quick accept)")).toBeVisible();
});

test("manual task: failed upload rolls back, retry succeeds, approve", async ({ page }) => {
  await prepare(page);
  await page.goto("/manual-tasks");
  const card = page.locator("article#mt_01");
  const input = card.locator('input[type="file"]');
  await input.setInputFiles({ name: "fail_take.png", mimeType: "image/png", buffer: Buffer.from("x") });
  await card.getByRole("button", { name: "Upload 1 file" }).click();
  await expect(card.getByRole("alert")).toContainText("interrupted");
  await expect(card.getByText("Waiting for you")).toBeVisible(); // rolled back
  await card.getByRole("button", { name: "Remove fail_take.png" }).click();
  await input.setInputFiles([
    { name: "kurien_a4_1.png", mimeType: "image/png", buffer: Buffer.from("a") },
    { name: "kurien_a4_2.png", mimeType: "image/png", buffer: Buffer.from("b") },
  ]);
  await card.getByRole("button", { name: "Upload 2 files" }).click();
  await expect(card.getByText("Uploaded", { exact: true })).toBeVisible();
  await card.getByRole("button", { name: "Approve and resume" }).click();
  await expect(page.locator("article#mt_01").getByText("Approved", { exact: true })).toBeVisible();
});

test("new episode: name required, then created and opened", async ({ page }) => {
  await prepare(page);
  await page.goto("/new");
  await page.getByRole("button", { name: "Create episode" }).click();
  await expect(page.getByText("Type or speak the guest's name.")).toBeVisible();
  await page.getByRole("textbox", { name: "Guest name" }).fill("Sarojini Naidu");
  await page.getByRole("textbox", { name: "Context" }).fill("The Nightingale of India and the 1925 Congress presidency.");
  await expect(page.getByText("2 fields from you")).toBeVisible();
  await page.getByRole("button", { name: "Create episode" }).click();
  await expect(page).toHaveURL(/\/episodes\/\d{8}-sarojini-naidu$/);
  await expect(page.getByRole("heading", { level: 1, name: "Sarojini Naidu" })).toBeVisible();
  await expect(page.getByTestId("event-feed").getByText(/Brief saved for Sarojini Naidu/)).toBeVisible();
});

test("live: stream connects and simulated events slide into the timeline", async ({ page }) => {
  await prepare(page, { sim: true });
  await page.goto("/episodes/20261205-amul");
  await expect(page.getByTestId("live-indicator")).toHaveAttribute("data-status", "live");
  await expect(page.getByTestId("event-feed").getByText("Batch 2: 16 of 27 shots rendered.")).toBeVisible({ timeout: 15_000 });
});

test("keyboard: g e, g t, g i, /, j/k", async ({ page }) => {
  await prepare(page);
  await page.goto("/system");
  await expect(page.getByRole("heading", { level: 1, name: "System" })).toBeVisible();
  await page.keyboard.press("g");
  await page.keyboard.press("t");
  await expect(page).toHaveURL(/\/timeline$/);
  await page.getByTestId("event-feed").waitFor();
  await page.keyboard.press("j");
  await expect(page).toHaveURL(/event=/);
  const first = new URL(page.url()).searchParams.get("event");
  await page.keyboard.press("j");
  await expect.poll(() => new URL(page.url()).searchParams.get("event")).not.toBe(first);
  await page.keyboard.press("k");
  await expect.poll(() => new URL(page.url()).searchParams.get("event")).toBe(first);
  await page.keyboard.press("/");
  await expect(page.getByLabel("Search events")).toBeFocused();
  await page.keyboard.press("Escape");
  await page.locator("body").click({ position: { x: 5, y: 500 } });
  await page.keyboard.press("g");
  await page.keyboard.press("i");
  await expect(page).toHaveURL(/\/inbox$/);
  await page.keyboard.press("g");
  await page.keyboard.press("e");
  await expect(page).toHaveURL(/\/$/);
});

test("timeline filters live in the URL and survive reload", async ({ page }) => {
  await prepare(page);
  await page.goto("/timeline?actor=claude&type=claude");
  const feed = page.getByTestId("event-feed");
  await expect(feed).toBeVisible();
  const n = await feed.locator("[data-event-id]").count();
  expect(n).toBeGreaterThan(0);
  await expect(feed.getByText("You", { exact: true })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("radio", { name: "Claude" })).toHaveAttribute("aria-checked", "true");
});

test("gate: send back for a redo needs a note, then the gate reopens as attempt 2", async ({ page }) => {
  await prepare(page);
  await page.goto(G3);
  await page.getByRole("radio", { name: "Option A" }).click();
  await page.getByRole("button", { name: "Pick A" }).click();
  await page.getByRole("button", { name: "Send back for a redo" }).click();
  await expect(page.getByRole("alert")).toContainText("Write what to change");
  await page.getByLabel(/^Note/).fill("Cold open under 15 seconds; keep the Chicago ovation.");
  await page.getByRole("button", { name: "Send back for a redo" }).click();
  await expect(page.getByText("Sent back for a redo")).toBeVisible();
  await expect(page.getByText("Attempt 2")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Choose an option" })).toBeVisible();
});

test("timeline: a deep link to an event opens its detail", async ({ page, request }) => {
  await prepare(page);
  await page.goto("/timeline");
  const id = await page.getByTestId("event-feed").locator("[data-event-id]").nth(3).getAttribute("data-event-id");
  await page.goto(`/timeline?event=${id}`);
  await expect(page.getByRole("complementary", { name: "Event detail" }).getByText("Payload")).toBeVisible();
  expect(request).toBeTruthy();
});
