import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// The built page goes to runtime/web/static (deployed into the brain, served by runtime/web/app.py).
// No inline scripts in the output: the server's CSP allows scripts only from 'self'.
export default defineConfig({
  plugins: [svelte()],
  build: {
    outDir: "../runtime/web/static",
    emptyOutDir: true,
    assetsDir: "assets",
    modulePreload: { polyfill: false },
    cssCodeSplit: false,
    chunkSizeWarningLimit: 1500,
  },
  server: { proxy: { "/api": "http://127.0.0.1:7373" } },
});
