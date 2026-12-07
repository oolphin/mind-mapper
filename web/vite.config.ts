import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
  // Aucun fichier en data: (polices comprises) : compatible avec une CSP stricte.
  build: { sourcemap: false, assetsInlineLimit: 0 },
});
