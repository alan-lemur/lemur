/*
  WHAT THIS FILE DOES:
  Settings for Vite, the tool that serves the frontend while you use the app
  (at http://localhost:5173) and reloads the page instantly when code changes.

  The "proxy" part means: whenever the page asks for something starting with
  /api, Vite quietly forwards that request to the Python backend on port 8000.
  That way the browser only ever talks to one address.
*/
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      // LEMUR_API_PORT lets a second copy talk to a different backend (normally 8000).
      "/api": `http://127.0.0.1:${process.env.LEMUR_API_PORT || 8000}`,
    },
  },
});
