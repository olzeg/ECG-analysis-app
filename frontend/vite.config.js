import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Serwer deweloperski na porcie 3000 (ten port backend ma w CORS).
// Zapytania /api/... są przekazywane do backendu na porcie 8000.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
  build: {
    outDir: "build",
  },
});
