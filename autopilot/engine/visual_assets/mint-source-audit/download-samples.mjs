import { mkdir, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import path from "node:path";

const pageUrl = "https://mint.gg/free-3d-models/png/collection/music-and-audio";
const outDir = path.resolve(process.argv[2] ?? "./audit-output/assets");
const headers = {
  "user-agent": "ViolinPrince-Autopilot-AssetAudit/1.0 (read-only CC0 asset compatibility test)",
  "accept": "image/png,text/html,application/xhtml+xml",
};
const samples = [
  "violin",
  "cello",
  "grand-piano",
  "acoustic-guitar",
  "drum-kit",
  "synthesizer-keyboard",
  "studio-condenser-microphone",
  "turntable-record-player",
];

const pageResponse = await fetch(pageUrl, { headers });
if (!pageResponse.ok) throw new Error(`Mint collection returned HTTP ${pageResponse.status}`);
const html = await pageResponse.text();

const decode = s => s.replaceAll("&amp;", "&").replaceAll("&#x27;", "'").replaceAll("&quot;", '"');
const links = new Map();
for (const match of html.matchAll(/href\s*=\s*["']([^"']+)["']/gi)) {
  const href = decode(match[1]);
  const url = new URL(href, pageUrl);
  const m = url.pathname.match(/^\/free-3d-models\/png\/([a-z0-9-]+)\.png$/i);
  if (m) links.set(m[1].toLowerCase(), url.toString());
}

await mkdir(outDir, { recursive: true });
const records = [];
for (const slug of samples) {
  const url = links.get(slug);
  if (!url) throw new Error(`Mint page did not publish a direct PNG link for ${slug}`);
  const response = await fetch(url, { headers, redirect: "follow" });
  if (!response.ok) throw new Error(`Mint PNG ${slug} returned HTTP ${response.status} (${url})`);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (bytes.length < 1024) throw new Error(`Mint PNG ${slug} is unexpectedly small: ${bytes.length} bytes`);
  const signature = bytes.subarray(0, 8).toString("hex");
  if (signature !== "89504e470d0a1a0a") throw new Error(`Mint asset ${slug} is not a PNG (signature ${signature})`);
  if (bytes.toString("ascii", 12, 16) !== "IHDR") throw new Error(`Mint asset ${slug} has no PNG IHDR chunk`);
  const width = bytes.readUInt32BE(16);
  const height = bytes.readUInt32BE(20);
  const bitDepth = bytes[24];
  const colorType = bytes[25];
  if (width !== 1200 || height !== 1200) throw new Error(`Mint PNG ${slug} expected 1200x1200, got ${width}x${height}`);
  if (![4, 6].includes(colorType)) throw new Error(`Mint PNG ${slug} does not declare an alpha-capable color type (type ${colorType})`);
  const filename = `${slug}.png`;
  const sha256 = createHash("sha256").update(bytes).digest("hex");
  await writeFile(path.join(outDir, filename), bytes);
  records.push({
    slug,
    source_page: `https://mint.gg/free-3d-models/${slug}`,
    download_url: url,
    final_url: response.url,
    license: "CC0 1.0 Universal (as stated by Mint collection/model page)",
    file: filename,
    bytes: bytes.length,
    sha256,
    width,
    height,
    bit_depth: bitDepth,
    png_color_type: colorType,
    alpha_channel_declared: true,
  });
  console.log(`Downloaded ${slug}: ${width}x${height}, ${bytes.length} bytes, PNG color type ${colorType}`);
}

await writeFile(path.join(outDir, "asset-manifest.json"), JSON.stringify({
  collection_page: pageUrl,
  selection: samples,
  note: "Binary compatibility sample only; not imported into production.",
  assets: records,
}, null, 2) + "\n");
console.log(JSON.stringify({status:"downloaded",assets:records.length,output:outDir},null,2));
