import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [tailwindcss(), react()],
  server: {
    port: 5173,
    proxy: {
      "/api/auth": {
        target: "http://127.0.0.1:8001",
        changeOrigin: true,
      },
      "/api/datasets": {
        target: "http://127.0.0.1:8002",
        changeOrigin: true,
      },
      "/api/features": {
        target: "http://127.0.0.1:8003",
        changeOrigin: true,
      },
      "/api/pipelines": {
        target: "http://127.0.0.1:8003",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/pipelines/, "/api/features/pipelines"),
      },
      "/api/experiments": {
        target: "http://127.0.0.1:8004",
        changeOrigin: true,
      },
      "^/api/models/\\d+/validate": {
        target: "http://127.0.0.1:8005",
        changeOrigin: true,
      },
      "/api/models": {
        target: "http://127.0.0.1:8004",
        changeOrigin: true,
      },
      "/api/drift": {
        target: "http://127.0.0.1:8005",
        changeOrigin: true,
      },
      "/api/shift": {
        target: "http://127.0.0.1:8005",
        changeOrigin: true,
      },
      "/api/analysis": {
        target: "http://127.0.0.1:8005",
        changeOrigin: true,
      },
      "/api/validations": {
        target: "http://127.0.0.1:8005",
        changeOrigin: true,
      },
      "/api/platform": {
        target: "http://127.0.0.1:8002",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/platform/, "/api"),
      },
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
