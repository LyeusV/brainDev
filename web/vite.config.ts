import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

// sw.js with the names of this build's files (they change with every version, so the kept page does too).
// Every browser that runs the page reads woff2: the fonts' older .woff copies stay out of the build.
const onlyWoff2 = {
  name: "brainOnlyWoff2", enforce: "pre" as const,
  transform: (code: string, id: string) => (id.includes("@fontsource") && id.endsWith(".css")
    ? code.replace(/,\s*url\([^)]*\.woff\)\s*format\((['"])woff\1\)/g, "") : null),
};

const serviceWorker = {
  name: "brainServiceWorker",
  generateBundle(this: any, _: unknown, bundle: Record<string, unknown>) {
    const files = [...Object.keys(bundle).filter((f) => !f.endsWith(".html") && !f.endsWith(".woff")).map((f) => "/" + f).sort(), "/icon.svg"];
    const source = readFileSync("src/sw.js", "utf8");
    const version = createHash("sha256").update(source + files.join()).digest("hex").slice(0, 12);
    this.emitFile({ type: "asset", fileName: "sw.js",
      source: source.replace("__VERSION__", version).replace("__FILES__", JSON.stringify(files)) });
  },
};

// The built page goes to runtime/web/static (deployed into the brain, served by runtime/web/app.py).
// No inline scripts in the output: the server's CSP allows scripts only from 'self'.
export default defineConfig({
  plugins: [onlyWoff2, svelte(), serviceWorker],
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
