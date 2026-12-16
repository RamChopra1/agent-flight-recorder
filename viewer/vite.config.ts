import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// base "./" lets the built files work from any path the Python server mounts them on.
export default defineConfig({
  base: "./",
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
