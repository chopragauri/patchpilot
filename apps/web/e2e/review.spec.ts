import { expect, test } from "@playwright/test";

test("start a run, approve the diff, and see the pull request", async ({ page }) => {
  await page.goto("/repos");
  await page.getByRole("button", { name: "Dev sign in" }).click();
  await page.getByRole("button", { name: "Seed local task" }).click();
  await page.getByRole("link", { name: /local-task/ }).click();
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByRole("heading", { name: "waiting_approval" })).toBeVisible();
  await expect(page.getByText("Before: failed")).toBeVisible();
  await expect(page.getByText("After: passed")).toBeVisible();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("link", { name: /Pull request/ })).toBeVisible();
});
