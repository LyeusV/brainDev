import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { createHash } from "node:crypto";
import { existsSync, readdirSync } from "node:fs";
import { rolldown } from "rolldown";

// Every browser that runs the page reads woff2: the fonts' older .woff copies stay out of the build.
const onlyWoff2 = {
  name: "brainOnlyWoff2", enforce: "pre" as const,
  transform: (code: string, id: string) => (id.includes("@fontsource") && id.endsWith(".css")
    ? code.replace(/,\s*url\([^)]*\.woff\)\s*format\((['"])woff\1\)/g, "") : null),
};

// The parts that can be switched on (src/lib/features.ts) may have a worker.ts of their own; one whose folder is gone is left out.
const PARTS = "src/features", WORKER = "brain:worker";
const workerFiles = () => ["./src/sw.ts", ...(existsSync(PARTS) ? readdirSync(PARTS) : []).map((d) => `./${PARTS}/${d}/worker.ts`).filter((f) => existsSync(f))];
const workerEntry = { name: "brainWorkerEntry", resolveId: (id: string) => (id === WORKER ? id : null),
  load: (id: string) => (id === WORKER ? workerFiles().map((f) => `import ${JSON.stringify(process.cwd().replace(/\\/g, "/") + f.slice(1))};`).join("\n") : null) };

// sw.js: src/sw.ts as one script, with the names of this build's files (they change with every version, so the kept page does too).
const serviceWorker = {
  name: "brainServiceWorker", enforce: "post" as const,  // after Vite's own plugins: they add the styles last
  async generateBundle(this: any, _: unknown, bundle: Record<string, unknown>) {
    const files = [...Object.keys(bundle).filter((f) => !f.endsWith(".html") && !f.endsWith(".woff")).map((f) => "/" + f).sort(), "/icon.svg"];
    const built = await rolldown({ input: WORKER, plugins: [workerEntry] }), { output } = await built.generate({ format: "iife", minify: true });
    await built.close();
    const version = createHash("sha256").update(output[0].code + files.join()).digest("hex").slice(0, 12);
    this.emitFile({ type: "asset", fileName: "sw.js", source: `const VERSION=${JSON.stringify(version)},FILES=${JSON.stringify(files)};\n${output[0].code}` });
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
