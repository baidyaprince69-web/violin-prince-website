import { mkdir } from "node:fs/promises";
import { build } from "esbuild";

await mkdir(new URL("./dist/", import.meta.url), { recursive: true });
await build({
  entryPoints: [new URL("./src/render.js", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "browser",
  target: "es2020",
  outfile: new URL("./dist/render.js", import.meta.url).pathname,
  sourcemap: false,
  minify: false
});
console.log("Built isolated Three.js character adapter at 3d-character-spike/dist/render.js");
