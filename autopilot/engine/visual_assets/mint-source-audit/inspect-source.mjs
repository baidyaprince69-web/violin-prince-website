import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const pageUrl = "https://mint.gg/free-3d-models/png/collection/music-and-audio";
const outDir = path.resolve(process.argv[2] ?? "./audit-output");
const headers = {
  "user-agent": "ViolinPrince-Autopilot-AssetAudit/1.0 (read-only licence and compatibility audit)",
  "accept": "text/html,application/xhtml+xml",
};

const response = await fetch(pageUrl, { headers, redirect: "follow" });
const html = await response.text();

if (!response.ok) {
  throw new Error(`Mint collection page returned HTTP ${response.status}; final URL: ${response.url}`);
}
if (!/musical instruments/i.test(html) || !/CC0/i.test(html)) {
  throw new Error("Mint page response did not include the expected musical-instrument collection and CC0 metadata.");
}

const decode = value => value
  .replaceAll("&amp;", "&")
  .replaceAll("&quot;", '"')
  .replaceAll("&#x27;", "'")
  .replaceAll("&#39;", "'")
  .replaceAll("&lt;", "<")
  .replaceAll("&gt;", ">");

const links = [];
for (const match of html.matchAll(/<a\b([^>]*?)>([\s\S]*?)<\/a>/gi)) {
  const attrs = match[1] ?? "";
  const inner = match[2] ?? "";
  const href = attrs.match(/\bhref\s*=\s*["']([^"']+)["']/i)?.[1];
  const text = inner.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const title = attrs.match(/\btitle\s*=\s*["']([^"']+)["']/i)?.[1] ?? "";
  if (href && (/violin|png|download|owned-artifact|render/i.test(href + " " + text + " " + title))) {
    links.push({ href: decode(href), text: decode(text), title: decode(title) });
  }
}

const urls = [...new Set([
  ...[...html.matchAll(/(?:src|href|data-src|data-download-url)\s*=\s*["']([^"']+)["']/gi)].map(m => decode(m[1])),
  ...[...html.matchAll(/https?:\\?\/\\?\/[^\s"'<>]+/g)].map(m => decode(m[0]).replaceAll("\\/", "/")),
])].filter(u => /png|violin|owned-artifact|render|download/i.test(u));

const violinIndex = html.search(/violin/i);
const violinContext = violinIndex >= 0
  ? html.slice(Math.max(0, violinIndex - 1200), Math.min(html.length, violinIndex + 3600))
  : "";

const report = {
  page_url: pageUrl,
  final_url: response.url,
  http_status: response.status,
  fetched_bytes: Buffer.byteLength(html),
  has_cc0: /CC0\s*(?:1\.0|Universal)/i.test(html),
  has_transparent_png_metadata: /1200\s*[×x]\s*1200/i.test(html) && /alpha channel|transparent/i.test(html),
  violin_mentioned: violinIndex >= 0,
  candidate_links: links.slice(0, 120),
  candidate_image_or_download_urls: urls.slice(0, 180),
  violin_html_context: violinContext,
};

await mkdir(outDir, { recursive: true });
await writeFile(path.join(outDir, "mint-source-scan.json"), JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify({
  status: "page-inspected",
  http_status: report.http_status,
  fetched_bytes: report.fetched_bytes,
  cc0_metadata_found: report.has_cc0,
  transparent_png_metadata_found: report.has_transparent_png_metadata,
  violin_mentioned: report.violin_mentioned,
  candidate_link_count: report.candidate_links.length,
  candidate_url_count: report.candidate_image_or_download_urls.length,
  output: path.join(outDir, "mint-source-scan.json"),
}, null, 2));
