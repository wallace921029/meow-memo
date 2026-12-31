import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";

const apiTarget = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";
const devPort = Number(process.env.VITE_PORT || 5173);

// https://vite.dev/config/
const buildId = randomUUID();

export default defineConfig({
  define: { __MEOW_BUILD_ID__: JSON.stringify(buildId) },
  plugins: [
    react(),
    tailwindcss(),
    {
      name: "meow-build-version",
      apply: "build",
      generateBundle() {
        this.emitFile({
          type: "asset",
          fileName: "version.json",
          source: JSON.stringify({ buildId }),
        });
      },
    },
  ],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    port: devPort,
    strictPort: Boolean(process.env.VITE_PORT),
    proxy: {
      "/api": apiTarget,
      "/mcp": apiTarget,
    },
  },
});
