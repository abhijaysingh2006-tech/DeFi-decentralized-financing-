import { test, expect } from "@playwright/test";

test("Risk Copilot answers 3 distinct questions in one conversation", async ({ page }) => {
  await page.goto("http://localhost:5173/copilot");
  const input = page.getByLabel("Ask Risk Copilot");

  const questions = [
    "Is the market safe right now?",
    "What is Health Factor?",
    "Are any oracle feeds stale?",
  ];

  for (const q of questions) {
    await input.fill(q);
    await page.getByLabel("Send message").click();
    await expect(page.getByText(q)).toBeVisible();
  }

  // Verify 3 distinct Show my work traces appeared
  await expect(page.getByText(/Show my work/i)).toHaveCount(3, { timeout: 15000 });
});
