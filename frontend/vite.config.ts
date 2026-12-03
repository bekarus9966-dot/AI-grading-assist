import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  // "/" locally and on Netlify; "/<repo>/" on GitHub Pages (set by the Pages workflow).
  base: process.env.VITE_BASE || "/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: {
    rollupOptions: {
      output: {
        // Big libraries change rarely: separate files stay cached between our releases.
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          // React first: otherwise Rollup hoists it into whichever library chunk imports it (e.g. charts).
          if (/[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/.test(id)) return "react";
          if (/[\\/](@codemirror|@uiw|@lezer|codemirror)[\\/]/.test(id)) return "editor";
          if (/[\\/](recharts|d3-[^\\/]+|victory-vendor)[\\/]/.test(id)) return "charts";
          if (/[\\/]@supabase[\\/]/.test(id)) return "supabase";
          return undefined;
        },
      },
    },
    chunkSizeWarningLimit: 600, // the code editor alone is ~480 kB and loads only on Practicum / Tasks
  },
});
