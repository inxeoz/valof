import { expect, test } from "@playwright/test";

test("candidate login is keyboard accessible and reports API errors", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ status: 401, json: { error: { code: "AUTH_UNAUTHORIZED", message: "Sign in required." } } }));
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "test-token" } }));
  await page.route("**/api/v1/auth/login", (route) => route.fulfill({ status: 401, json: { error: { code: "AUTH_INVALID_CREDENTIALS", message: "Email or password is incorrect.", details: { internal: "do-not-show" }, request_id: "request-login-1" } } }));
  await page.goto("/login");
  await page.getByLabel("Email").fill("asha@example.com");
  await page.getByLabel("Password").fill("incorrect-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("Email or password is incorrect.");
  await expect(alert).toContainText("Check your email and password, then try again.");
  await expect(alert).toContainText("Request ID: request-login-1");
  await expect(alert).not.toContainText("do-not-show");
});

test("a session processing failure stays on the protected route with retry feedback", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ status: 500, json: { error: { code: "PROCESSING_FAILED", message: "The request could not be completed. Try again.", request_id: "request-session-1" } } }));
  await page.goto("/candidate/offers");
  await expect(page).toHaveURL(/\/candidate\/offers$/);
  await expect(page.getByRole("heading", { name: "Session unavailable" })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Code: PROCESSING_FAILED");
  await expect(page.getByRole("alert")).toContainText("Request ID: request-session-1");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("a failed sign out shows mutation feedback without leaving the workspace", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "candidate-1", email: "asha@example.com", role: "CANDIDATE", full_name: "Asha", company_id: null, memberships: [], is_active: true } }));
  await page.route("**/api/v1/notifications", (route) => route.fulfill({ json: { items: [], total: 0, limit: 20, offset: 0 } }));
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "test-token" } }));
  await page.route("**/api/v1/auth/logout", (route) => route.fulfill({ status: 500, json: { error: { code: "PROCESSING_FAILED", message: "The request could not be completed. Try again.", request_id: "request-logout-1" } } }));
  await page.goto("/candidate/offers");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Code: PROCESSING_FAILED");
  await expect(page.getByRole("alert")).toContainText("Request ID: request-logout-1");
  await expect(page).toHaveURL(/\/candidate\/offers$/);
});
