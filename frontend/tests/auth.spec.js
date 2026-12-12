const { test, expect } = require("@playwright/test");

const RESIDENT_PASSWORD = "resident-playwright-password";
const OWNER_PASSWORD = "owner-playwright-password";

test("sign-in offers a neutral password reset request", async ({ page }) => {
  await page.goto("/login.html");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page
    .getByLabel("Email address", { exact: true })
    .last()
    .fill("nobody@example.test");
  await page.getByRole("button", { name: "Email a reset link" }).click();
  await expect(page.getByRole("status")).toContainText(
    "If an active account uses this address",
  );
});

test("reset page explains missing and invalid links", async ({ page }) => {
  await page.goto("/reset-password.html");
  await expect(page.getByRole("alert")).toContainText("token");
  await expect(
    page.getByRole("button", { name: "Save new password" }),
  ).toBeDisabled();

  await page.goto("/reset-password.html?token=not-a-valid-token");
  await page.getByLabel("New password").fill("new-password-123");
  await page.getByLabel("Confirm new password").fill("new-password-123");
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "invalid or has already been used",
  );
});

test("reset form catches mismatched passwords before sending", async ({
  page,
}) => {
  await page.goto("/reset-password.html?token=placeholder");
  await page.getByLabel("New password").fill("new-password-123");
  await page.getByLabel("Confirm new password").fill("different-password");
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "The passwords do not match.",
  );
});

test("resident can open the notices feature module", async ({ page }) => {
  await page.goto("/login.html");
  await page
    .getByLabel("Email address", { exact: true })
    .first()
    .fill("resident1@sgl.example");
  await page.getByLabel("Password", { exact: true }).fill(RESIDENT_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/resident/announcements.html");
  await expect(
    page.getByRole("heading", { name: "Notices for your stay" }),
  ).toBeVisible();
});

test("owner can open the bookings feature module", async ({ page }) => {
  await page.goto("/login.html");
  await page
    .getByLabel("Email address", { exact: true })
    .first()
    .fill("owner@sgl.example");
  await page.getByLabel("Password", { exact: true }).fill(OWNER_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/admin/bookings.html");
  await expect(
    page.getByRole("heading", { name: "Booking requests" }),
  ).toBeVisible();
});
