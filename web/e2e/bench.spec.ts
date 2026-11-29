import { expect, test } from "@playwright/test";

// Timing, not correctness: first-load time and per-move bot time inside Pyodide.
// Run with BENCH=1 npx playwright test bench
test.skip(!process.env.BENCH, "set BENCH=1 to run");
test.setTimeout(900_000);

const OPPONENTS = ["policy", "greedy", "ismcts:200", "ismcts:1000"];

test("engine load and bot move times", async ({ page }) => {
  const lines: string[] = [];
  page.on("console", (msg) => msg.text().startsWith("[santase]") && lines.push(msg.text()));
  await page.goto("/");
  await expect(page.locator("#new")).toBeEnabled({ timeout: 120_000 });
  console.log(lines.find((l) => l.includes("ready")));

  for (const opponent of OPPONENTS) {
    await page.evaluate((value) => {
      const select = document.querySelector<HTMLSelectElement>("#opponent")!;
      if (![...select.options].some((o) => o.value === value)) select.add(new Option(value, value));
      select.value = value.startsWith("policy") ? select.options[0].value : value;
    }, opponent);
    lines.length = 0;
    await page.locator("#new").click();
    const result = page.locator("#deal-result");
    while (!(await result.textContent())) {
      await expect(page.locator("#status")).toHaveText(/Your turn|won the match/, { timeout: 300_000 });
      if (await result.textContent()) break;
      const card = page.locator(".card.playable").first();
      if (await card.count()) await card.click();
      else await page.locator(".actions button").first().click();
    }
    const ms = lines.map((l) => Number(l.match(/bot move (\d+) ms/)?.[1])).filter((n) => !Number.isNaN(n));
    ms.sort((a, b) => a - b);
    const median = ms[Math.floor(ms.length / 2)];
    console.log(`${opponent}: ${ms.length} moves, median ${median} ms, max ${ms.at(-1)} ms`);
  }
});
