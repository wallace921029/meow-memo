import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import path from "path";
import tailwindcss from "@tailwindcss/vite";

const apiTarget = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";
const devPort = Number(process.env.VITE_PORT || 5173);

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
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
