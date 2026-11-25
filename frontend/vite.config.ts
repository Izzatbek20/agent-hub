import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

const HUB = process.env.AGENTHUB_DEV_URL ?? "http://127.0.0.1:8090"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  server: {
    host: "0.0.0.0",
    proxy: { "/api": HUB, "/ws": { target: HUB.replace("http", "ws"), ws: true } },
  },
  build: { chunkSizeWarningLimit: 1500 },
})
