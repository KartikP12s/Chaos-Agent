import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          "react-flow": ["@xyflow/react"],
          motion: ["motion/react"],
        },
      },
    },
  },
  server: {
    strictPort: true,
    proxy: { "/api": process.env.CHAOS_API_PROXY || "http://127.0.0.1:8000" },
  },
});
