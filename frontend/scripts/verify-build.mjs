/**
 * Validates a finished production build (dist/) before it can be published:
 *
 * - every prerendered page: one <h1>, a canonical URL, the release id, valid JSON-LD,
 *   and no executable inline script (the page state is inert JSON, so a strict
 *   Content-Security-Policy can forbid inline scripts)
 * - crawlable pagination: listing pages 2..N exist, are self-canonical, and are linked
 *   with real <a href> links from the page before
 * - robots.txt: search engines and AI search crawlers allowed, AI training crawlers
 *   blocked unless approved, private paths closed, sitemap listed
 * - sitemap.xml and feed.xml: well formed, indexable URLs only, summaries not full text
 * - 404.html exists and is noindex
 * - policy pages: all prerendered; legal documents pending review are noindex and not in
 *   the sitemap
 *
 * Usage: node scripts/verify-build.mjs [distDir]   (exit 1 with a list of problems)
 */
import { readFile, readdir, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SCRIPT_ELEMENT } from "./lib/html.mjs";
import { policyPages } from "../src/config/navigation.js";
import { isAllowed, SEARCH_CRAWLERS } from "./lib/robots.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.resolve(process.argv[2] || path.join(root, "dist"));
const problems = [];
const fail = (where, message) => problems.push(`${where}: ${message}`);

const read = (file) => readFile(path.join(dist, file), "utf8");
const exists = (file) =>
  stat(path.join(dist, file)).then(
    () => true,
    () => false,
  );

const manifest = JSON.parse(await read("prerender-manifest.json"));
const siteUrl = manifest.siteUrl.replace(/\/$/, "");
if (!manifest.release || manifest.release === "unknown") fail("manifest", "no release id");

const SCRIPT = SCRIPT_ELEMENT;
const INERT = /type="application\/(ld\+)?json"/;

function checkScripts(where, html) {
  let state = 0;
  for (const [, attrs, body] of html.matchAll(SCRIPT)) {
    if (/\bsrc=/.test(attrs)) continue;
    if (!INERT.test(attrs)) {
      fail(where, `inline executable <script ${attrs.trim()}> (breaks a strict CSP)`);
      continue;
    }
    try {
      JSON.parse(body);
    } catch {
      fail(where, `invalid JSON in <script ${attrs.trim()}>`);
    }
    if (attrs.includes('id="tpa-state"')) state += 1;
  }
  return state;
}

const pages = manifest.pages.map((p) => p.path);
for (const { path: route, file } of manifest.pages) {
  const html = await read(file);
  const where = route;
  const noindex = /name="robots" content="noindex/.test(html);
  checkScripts(where, html);
  if (!html.includes(`<meta name="tpa-build" content="${manifest.release}"`))
    fail(where, "missing the tpa-build release meta tag");
  if (noindex) continue; // private shells: no content to check
  const h1 = (html.match(/<h1[\s>]/g) ?? []).length;
  if (h1 !== 1) fail(where, `${h1} <h1> elements (expected exactly 1)`);
  const canonical = html.match(/<link data-seo rel="canonical" href="([^"]+)"/)?.[1];
  if (!canonical) fail(where, "no canonical link");
}

// Crawlable pagination: page N is self-canonical and linked from page N-1 with <a href>.
const paged = pages.filter((p) => /\/page\/\d+$/.test(p));
for (const route of paged) {
  const n = Number(route.split("/").pop());
  const base = route.replace(/\/page\/\d+$/, "");
  const html = await read(manifest.pages.find((p) => p.path === route).file);
  const canonical = html.match(/<link data-seo rel="canonical" href="([^"]+)"/)?.[1];
  if (canonical !== `${siteUrl}${route}`) fail(route, `canonical is ${canonical}, not itself`);
  if (/name="robots" content="noindex/.test(html)) fail(route, "pagination page is noindex");
  const previous = n === 2 ? base : `${base}/page/${n - 1}`;
  const prevFile = manifest.pages.find((p) => p.path === previous)?.file;
  if (!prevFile) fail(route, `previous page ${previous} was not prerendered`);
  else if (!(await read(prevFile)).includes(`href="${route}"`))
    fail(previous, `has no <a href="${route}"> link to the next page`);
}
if (paged.length === 0) fail("pagination", "no /page/N listing pages were prerendered");
if (!pages.some((p) => p.startsWith("/authors/"))) fail("authors", "no author page prerendered");

// Newsletter confirm / preferences / unsubscribe: crawlable (see robots.txt) but never
// indexable. Their token is only ever in the #fragment, never in the HTML.
for (const route of ["/newsletter/confirm", "/newsletter/preferences", "/newsletter/unsubscribe"]) {
  const entry = manifest.pages.find((p) => p.path === route);
  if (!entry) {
    fail(route, "not prerendered");
    continue;
  }
  const html = await read(entry.file);
  if (!/<meta name="robots" content="noindex/.test(html))
    fail(route, "newsletter page is indexable");
  if (/[?#&]token=[A-Za-z0-9_-]{8,}/.test(html)) fail(route, "contains a token");
}

// robots.txt
const robots = await read("robots.txt");
if (manifest.indexing) {
  for (const bot of SEARCH_CRAWLERS) {
    if (!isAllowed(robots, bot, "/articles/example")) fail("robots.txt", `${bot} is blocked`);
    if (isAllowed(robots, bot, "/admin/")) fail("robots.txt", `${bot} may crawl /admin/`);
    // /newsletter/ must stay fetchable (crawlers follow its 301 to /newsletter), and so must
    // the newsletter's noindex pages: a robots block would hide their noindex.
    for (const path of ["/newsletter", "/newsletter/", "/newsletter/confirm"])
      if (!isAllowed(robots, bot, path)) fail("robots.txt", `${bot} is blocked from ${path}`);
  }
  for (const bot of ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot"]) {
    if (isAllowed(robots, bot, "/articles/example"))
      fail("robots.txt", `${bot} (AI training) is not blocked by default`);
  }
  if (!robots.includes(`Sitemap: ${siteUrl}/sitemap.xml`)) fail("robots.txt", "no Sitemap line");
} else if (robots !== "User-agent: *\nDisallow: /\n") {
  fail("robots.txt", "a non-indexable build must disallow everything");
}

// sitemap.xml: indexable URLs only (no pagination, search, private or admin URLs).
const sitemap = await read("sitemap.xml");
if (!sitemap.startsWith("<?xml") || !sitemap.includes("<urlset")) fail("sitemap.xml", "malformed");
for (const bad of ["/page/", "/search", "/admin", "/account", "/cart", "/learn/"]) {
  if (sitemap.includes(`${siteUrl}${bad}`)) fail("sitemap.xml", `lists a ${bad} URL`);
}
// Every listed URL: once, on this site's own address (never staging or another host), a
// page that was actually prerendered (not a redirect or a 404), and, on an indexable
// build, indexable with a canonical pointing at itself.
const locs = [...sitemap.matchAll(/<url>\s*<loc>([^<]+)<\/loc>/g)].map((m) =>
  m[1].replace(/&amp;/g, "&"),
);
const seenLocs = new Set();
const pageFile = new Map(manifest.pages.map((p) => [p.path, p.file]));
const bare = (url) => (url.length > 1 ? url.replace(/\/$/, "") : url);
for (const loc of locs) {
  if (seenLocs.has(loc)) fail("sitemap.xml", `lists ${loc} twice`);
  seenLocs.add(loc);
  if (loc !== siteUrl && !loc.startsWith(`${siteUrl}/`)) {
    fail("sitemap.xml", `lists ${loc}, which is not on ${siteUrl}`);
    continue;
  }
  const route = bare(loc.slice(siteUrl.length) || "/");
  const file = pageFile.get(route);
  if (!file) {
    fail("sitemap.xml", `lists ${route}, which was not prerendered`);
    continue;
  }
  if (!manifest.indexing) continue;
  const head = (await read(file)).split("</head>")[0];
  if (/name="robots" content="noindex/.test(head)) fail(route, "in the sitemap but noindex");
  const canonical = head.match(/<link data-seo rel="canonical" href="([^"]+)"/)?.[1];
  if (!canonical || bare(canonical) !== bare(loc))
    fail(route, `in the sitemap but canonical is ${canonical ?? "missing"}`);
}
// Previews and staging (indexing off): pages say noindex too, not only robots.txt.
if (!manifest.indexing) {
  for (const route of ["/", "/articles", "/newsletter", "/free-resources"]) {
    const file = pageFile.get(route);
    if (file && !/name="robots" content="noindex/.test(await read(file)))
      fail(route, "indexable on a build with indexing disabled");
  }
}
for (const lastmod of sitemap.matchAll(/<lastmod>([^<]*)<\/lastmod>/g)) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(lastmod[1])) fail("sitemap.xml", `bad lastmod ${lastmod[1]}`);
}

// Policy pages: each answers (prerendered). Any legal document pending review (the
// built-in drafts, or a CMS page not yet approved) is noindex and never in the sitemap.
for (const { path: route } of policyPages) {
  if (!manifest.pages.some((p) => p.path === route)) fail(route, "policy page was not prerendered");
}
for (const { path: route, file } of manifest.pages) {
  const html = await read(file);
  if (!html.includes('data-review="pending"')) continue;
  if (!/name="robots" content="noindex/.test(html)) fail(route, "legal draft is indexable");
  if (sitemap.includes(`<loc>${siteUrl}${route}</loc>`))
    fail("sitemap.xml", `lists the ${route} legal draft`);
}

// Pinterest website verification: exactly one tag in the prerendered <head> (homepage and
// every other page), with a safe value.
for (const route of ["/", "/articles", "/quotes"]) {
  const entry = manifest.pages.find((p) => p.path === route);
  if (!entry) continue;
  const html = await read(entry.file);
  const head = html.split("</head>")[0];
  const tags = head.match(/<meta name="p:domain_verify"[^>]*>/g) ?? [];
  if (tags.length !== 1)
    fail(route, `expected one Pinterest verification tag, found ${tags.length}`);
  else if (!/^<meta name="p:domain_verify" content="[A-Za-z0-9_-]{8,100}" \/>$/.test(tags[0]))
    fail(route, `unexpected Pinterest verification tag: ${tags[0]}`);
}

// Quote collections (CI fixtures): prerendered with their text and continued numbering;
// only the indexable one (and the landing page) is in the sitemap.
{
  const route = "/quotes/ci-fixture-quotes";
  const entry = manifest.pages.find((p) => p.path === route);
  if (!entry) fail(route, "quote collection was not prerendered");
  else {
    const html = await read(entry.file);
    if (!html.includes("Fixture quote 7")) fail(route, "quotes are missing from the static HTML");
    if (!/<ol[^>]*start="6"/.test(html)) fail(route, "continued numbering (start=6) is missing");
    if (/name="robots" content="noindex/.test(html)) fail(route, "indexable collection is noindex");
  }
  if (!sitemap.includes(`<loc>${siteUrl}${route}</loc>`)) fail("sitemap.xml", `no ${route}`);
  if (!sitemap.includes(`<loc>${siteUrl}/quotes</loc>`)) fail("sitemap.xml", "no /quotes");
  const hidden = "/quotes/ci-fixture-quotes-draft";
  if (sitemap.includes(`<loc>${siteUrl}${hidden}</loc>`)) fail("sitemap.xml", `lists ${hidden}`);
  const hiddenEntry = manifest.pages.find((p) => p.path === hidden);
  if (hiddenEntry && !/name="robots" content="noindex/.test(await read(hiddenEntry.file)))
    fail(hidden, "noindex collection is indexable");
  if ((await read("feed.xml")).includes("/quotes/")) fail("feed.xml", "lists a quote collection");
}

// feed.xml: summaries of indexable articles only.
const feed = await read("feed.xml");
if (!feed.startsWith("<?xml") || !feed.includes('<rss version="2.0"'))
  fail("feed.xml", "malformed");
for (const [, link] of feed.matchAll(/<item>[\s\S]*?<link>([^<]+)<\/link>/g)) {
  if (!sitemap.includes(`<loc>${link}</loc>`)) fail("feed.xml", `${link} is not in the sitemap`);
}
for (const [, text] of feed.matchAll(/<description>([^<]*)<\/description>/g)) {
  if (text.length > 1200) fail("feed.xml", "an item description is longer than a summary");
}

// 404 page
if (!(await exists("404.html"))) fail("404.html", "missing");
else {
  const notFound = await read("404.html");
  checkScripts("404.html", notFound);
  if (!/name="robots" content="noindex/.test(notFound)) fail("404.html", "not noindex");
  // It answers for every unknown address, so it must not claim a canonical one.
  if (/rel="canonical"/.test(notFound)) fail("404.html", "declares a canonical URL");
}

// Stray files that must never ship.
for (const name of await readdir(dist)) {
  if (name.startsWith(".env") || name.endsWith(".map")) fail(name, "must not be published");
}

if (problems.length > 0) {
  console.error(`✖ Build validation failed (${problems.length}):\n  - ${problems.join("\n  - ")}`);
  process.exit(1);
}
console.log(
  `✓ Build valid: ${pages.length} pages (${paged.length} pagination pages), release ${manifest.release}`,
);
