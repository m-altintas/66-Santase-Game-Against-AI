import { expect, test } from "@playwright/test";

// Plays one full deal through the real UI: the engine runs in Pyodide in the worker.
test("a full deal against the random bot", async ({ page }) => {
  page.on("console", (msg) => msg.text().startsWith("[santase]") && console.log(msg.text()));
  await page.goto("/");
  await expect(page.locator("#new")).toBeEnabled({ timeout: 120_000 });

  await page.locator("#opponent").selectOption("random");
  await page.locator("#new").click();

  const dealEnd = page.locator("#deal-end");
  const status = page.locator("#status");
  const settled = async () => (await dealEnd.isVisible()) || (await status.textContent()) === "Your turn.";
  for (let moves = 0; moves < 40; moves++) {
    await expect.poll(settled, { timeout: 20_000 }).toBe(true);
    if (await dealEnd.isVisible()) break;
    const card = page.locator(".card.playable").first();
    if (await card.count()) await card.click();
    else await page.locator(".actions button").first().click();
  }

  await expect(dealEnd).toBeVisible();
  await expect(dealEnd).toContainText("Card points");
  await expect(dealEnd).toContainText(/Match: you \d+ : \d+ bot/);
  await dealEnd.locator("summary").click();
  await expect(dealEnd.locator(".developer .card")).toHaveCount(24);

  await dealEnd.getByRole("button", { name: "Next deal" }).click();
  await expect(dealEnd).toBeHidden();
  await expect(page.locator("#status")).toHaveText("Your turn.", { timeout: 20_000 });
});

test("the rules dialog opens and closes", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Rules" }).click();
  await expect(page.locator("#rules")).toContainText("Going out");
  await page.locator("#rules-close").click();
  await expect(page.locator("#rules")).toBeHidden();
});
