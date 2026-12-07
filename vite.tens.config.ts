import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { fileURLToPath } from "node:url";

// Kaptus TENS: segunda PWA del repositorio, publicada en <base>/tens/ con su propio nombre,
// ícono y service worker. `build:tens` corre DESPUÉS de `build` (que vacía dist).
export default defineConfig({
  root: "tens",
  publicDir: "../public-tens",
  base: (process.env.VITE_BASE ?? "/") + "tens/",
  build: {
    outDir: "../dist/tens",
    emptyOutDir: true
  },
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["pwa-192.png", "pwa-512.png", "pwa-maskable-512.png", "apple-touch-icon.png"],
      manifest: {
        name: "Kaptus TENS · Temperatura y pérdidas",
        short_name: "Kaptus TENS",
        description: "Temperatura y pérdidas a pie de cama · UCI Adulto",
        lang: "es",
        theme_color: "#2a347a",
        background_color: "#2a347a",
        display: "standalone",
        orientation: "portrait",
        // Sin start_url: el teléfono usa la dirección de la página (que trae el enlace de conexión).
        start_url: undefined as unknown as string,
        scope: "./",
        icons: [
          { src: "pwa-192.png", sizes: "192x192", type: "image/png" },
          { src: "pwa-512.png", sizes: "512x512", type: "image/png" },
          { src: "pwa-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" }
        ]
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,png,svg}"],
        navigateFallback: "index.html",
        // Las llamadas al servicio NO pasan por la caché: los datos viven en IndexedDB.
        runtimeCaching: []
      }
    })
  ],
  resolve: {
    alias: {
      "@core": fileURLToPath(new URL("./src/core", import.meta.url))
    }
  }
});
