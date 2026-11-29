import { expect, test } from "@playwright/test";

// Plays one full deal through the real UI: the engine runs in Pyodide in the worker.
test("a full deal against the random bot", async ({ page }) => {
  page.on("console", (msg) => msg.text().startsWith("[santase]") && console.log(msg.text()));
  await page.goto("/");
  await expect(page.locator("#new")).toBeEnabled({ timeout: 120_000 });

  await page.locator("#opponent").selectOption("random");
  await page.locator("#new").click();

  const result = page.locator("#deal-result");
  for (let moves = 0; moves < 40 && !(await result.textContent()); moves++) {
    await expect(page.locator("#status")).toHaveText(/Your turn|won the match/, { timeout: 20_000 });
    if (await result.textContent()) break;
    const card = page.locator(".card.playable").first();
    if (await card.count()) await card.click();
    else await page.locator(".actions button").first().click();
  }
  await expect(result).toContainText("Card points");
  await expect(page.locator("#score")).toContainText(/You \d+ : \d+ Bot/);
});
