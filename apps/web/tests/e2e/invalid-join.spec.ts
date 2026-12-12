import { expect, test } from "@playwright/test";

test("an invalid code shows a clear error", async ({ page }) => {
  await page.goto("/join");
  await page.getByLabel("Six-character join code").fill("ABC234");
  await page.getByLabel("Name to display").fill("Taylor");
  await page.getByRole("button", { name: "Join classroom" }).click();
  await expect(
    page
      .getByRole("alert")
      .getByText("That join code is invalid. Check it and try again."),
  ).toBeVisible();
});
