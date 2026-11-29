import { defineConfig } from "vite";

export default defineConfig({
  base: "./", // GitHub Pages serves the site from a sub-path
  worker: { format: "es" },
  optimizeDeps: { exclude: ["pyodide"] },
});
