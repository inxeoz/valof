import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";

const frontendDir = fileURLToPath(new URL(".", import.meta.url));
const rootDir = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => {
  const frontendViteEnv = loadEnv(mode, frontendDir, "VITE_");
  const frontendProxyEnv = loadEnv(mode, frontendDir, "BACKENDURL");
  const rootViteEnv = loadEnv(mode, rootDir, "VITE_");
  const backendUrl = process.env.VITE_BACKEND_URL
    || frontendViteEnv.VITE_BACKEND_URL
    || rootViteEnv.VITE_BACKEND_URL
    || process.env.BACKENDURL
    || frontendProxyEnv.BACKENDURL;
  const publicBackendUrl = process.env.VITE_BACKEND_URL
    || frontendViteEnv.VITE_BACKEND_URL
    || rootViteEnv.VITE_BACKEND_URL
    || "";
  const proxy = backendUrl
    ? Object.fromEntries(["/api", "/healthz", "/readyz"].map((path) => [path, { target: backendUrl, changeOrigin: true }]))
    : undefined;
  return {
    plugins: [react(), tailwindcss()],
    envDir: frontendDir,
    define: {
      "import.meta.env.VITE_BACKEND_URL": JSON.stringify(publicBackendUrl),
    },
    server: { port: 5173, proxy },
    test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], restoreMocks: true },
  };
});
