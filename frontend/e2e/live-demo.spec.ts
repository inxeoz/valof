import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { loadEnv } from "vite";

const frontendDir = fileURLToPath(new URL("..", import.meta.url));
const backendDir = fileURLToPath(new URL("../../backend", import.meta.url));
const backendEnv = loadEnv("test", backendDir, "OFFERTRUST_");
const frontendViteEnv = loadEnv("test", frontendDir, "VITE_");
const seedPassword = process.env.SEED_PASSWORD
  || loadEnv("test", backendDir, "SEED_").SEED_PASSWORD;
const envValue = (key: string) => process.env[key] ?? backendEnv[key];
const candidateEmail = envValue("OFFERTRUST_CANDIDATE_EMAIL") || "asha@example.com";
const candidatePassword = envValue("OFFERTRUST_CANDIDATE_PASSWORD") || seedPassword;
const hrEmail = envValue("OFFERTRUST_ENROLLED_HR_EMAIL") || "priya@acmetech.example";
const hrPassword = envValue("OFFERTRUST_ENROLLED_HR_PASSWORD") || seedPassword;
const adminEmail = envValue("OFFERTRUST_PLATFORM_ADMIN_EMAIL") || "admin@example.com";
const adminPassword = envValue("OFFERTRUST_PLATFORM_ADMIN_PASSWORD") || seedPassword;
const backendOrigin = process.env.VITE_BACKEND_URL ?? frontendViteEnv.VITE_BACKEND_URL ?? "";

test("seeded Candidate signs in to the live backend", async ({ page }) => {
  test.skip(!candidateEmail || !candidatePassword, "Set OFFERTRUST_CANDIDATE_PASSWORD or SEED_PASSWORD for the live demo test.");
  await page.goto("/login");
  await page.getByLabel("Email").fill(candidateEmail!);
  await page.getByLabel("Password").fill(candidatePassword!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/candidate\/offers$/);
  await expect(page.getByRole("heading", { name: "Offers", exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("seeded Candidate can sign out and sign in again", async ({ page }) => {
  test.skip(!candidateEmail || !candidatePassword, "Set OFFERTRUST_CANDIDATE_PASSWORD or SEED_PASSWORD for the live demo test.");
  await page.goto("/login");
  await page.getByLabel("Email").fill(candidateEmail!);
  await page.getByLabel("Password").fill(candidatePassword!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/candidate\/offers$/);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(await page.evaluate(async (origin) => (await fetch(`${origin}/api/v1/auth/me`, { credentials: "include" })).status, backendOrigin)).toBe(401);
  await page.getByLabel("Email").fill(candidateEmail!);
  await page.getByLabel("Password").fill(candidatePassword!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/candidate\/offers$/);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("seeded HR signs in to the live backend", async ({ page }) => {
  test.skip(!hrEmail || !hrPassword, "Set OFFERTRUST_ENROLLED_HR_PASSWORD or SEED_PASSWORD for the live demo test.");
  await page.goto("/login");
  await page.getByLabel("Email").fill(hrEmail!);
  await page.getByLabel("Password").fill(hrPassword!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/hr$/);
  await expect(page.getByRole("heading", { name: "Company workspace" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("seeded Admin signs in to the live backend", async ({ page }) => {
  test.skip(!adminEmail || !adminPassword, "Set OFFERTRUST_PLATFORM_ADMIN_PASSWORD or SEED_PASSWORD for the Admin test.");
  await page.goto("/login");
  await page.getByLabel("Email").fill(adminEmail!);
  await page.getByLabel("Password").fill(adminPassword!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("heading", { name: "Admin dashboard" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
