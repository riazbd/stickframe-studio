import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built UI is served by the FastAPI backend at http://127.0.0.1:8765.
// In development (`npm run dev`) API calls are proxied to the backend.
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: false } } },
  build: { outDir: "dist", assetsDir: "assets", sourcemap: false, chunkSizeWarningLimit: 900 },
});
