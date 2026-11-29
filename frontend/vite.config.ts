import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";

const frontendDir = fileURLToPath(new URL(".", import.meta.url));

export default defineConfig(({ mode }) => {
  const frontendConfigEnv = loadEnv(mode, frontendDir, "CONFIG_");
  const backendUrl = process.env.CONFIG_BACKENDURL
    || frontendConfigEnv.CONFIG_BACKENDURL;
  const proxy = backendUrl
    ? Object.fromEntries(["/api", "/healthz", "/readyz"].map((path) => [path, { target: backendUrl, changeOrigin: true }]))
    : undefined;
  return {
    plugins: [react(), tailwindcss()],
    envDir: frontendDir,
    server: { port: 5173, proxy },
    test: { environment: "jsdom", pool: "vmThreads", setupFiles: ["./src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], restoreMocks: true },
  };
});
