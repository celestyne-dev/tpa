import { siteConfig } from "@/config/site";
import { absoluteUrl } from "@/utils/format";
import { safeJson } from "@/utils/structuredData";

function comparable(text) {
  const lower = String(text ?? "").toLowerCase();
  return lower.replace(/\s+/g, " ").trim();
}

/**
 * "<title> | <site name>", unless the title already names the site (e.g. a CMS SEO title
 * "The Positive Reset | Free Daily Encouragement from Think Positive Always"), so the brand
 * is never repeated. Case and spacing differences don't count as a different name.
 */
export function brandedTitle(title, name) {
  if (!name || comparable(title).includes(comparable(name))) return title;
  return `${title} | ${name}`;
}

/** Builds a serialisable description of the document head for a page. */
export function buildHead({
  title,
  description = siteConfig.description,
  path = "/",
  image = siteConfig.defaultOgImage,
  type = "website",
  article,
  canonicalUrl,
  // Error pages answer for many addresses, so they declare no canonical (or og:url) at all.
  noCanonical = false,
  noIndex = false,
  jsonLd = [],
  defaults,
  siteName,
  socialTitle,
  socialDescription,
  fullTitle: exactTitle,
  branding,
}) {
  // CMS-managed SEO defaults (GET /api/v1/site) take precedence over build-time config.
  const name = siteName || siteConfig.name;
  const brandImage = branding?.social_image?.src
    ? {
        src: branding.social_image.src,
        width: branding.social_image.width,
        height: branding.social_image.height,
        alt: branding.social_image.alt || name,
      }
    : null;
  const defaultImage =
    brandImage ??
    (defaults?.default_og_image
      ? { src: defaults.default_og_image, width: 1200, height: 630, alt: name }
      : siteConfig.defaultOgImage);
  if (description === siteConfig.description && defaults?.default_description) {
    description = defaults.default_description;
  }
  if (image === siteConfig.defaultOgImage) image = defaultImage;
  const fullTitle =
    exactTitle ||
    (title ? brandedTitle(title, name) : defaults?.default_title || siteConfig.defaultTitle);
  const url = absoluteUrl(path, siteConfig.url);
  const imageUrl = absoluteUrl(image.src, siteConfig.url);
  let robots = "index, follow, max-image-preview:large";
  if (!siteConfig.allowIndexing) robots = "noindex, nofollow";
  else if (noIndex) robots = "noindex, follow";

  const meta = [
    { name: "description", content: description },
    { name: "robots", content: robots },
    { property: "og:title", content: socialTitle ?? title ?? name },
    { property: "og:description", content: socialDescription ?? description },
    ...(noCanonical ? [] : [{ property: "og:url", content: url }]),
    { property: "og:site_name", content: name },
    { property: "og:locale", content: siteConfig.locale },
    { property: "og:type", content: type },
    { property: "og:image", content: imageUrl },
    { property: "og:image:width", content: String(image.width) },
    { property: "og:image:height", content: String(image.height) },
    { property: "og:image:alt", content: image.alt },
    { name: "twitter:card", content: "summary_large_image" },
    { name: "twitter:title", content: socialTitle ?? title ?? name },
    { name: "twitter:description", content: socialDescription ?? description },
    { name: "twitter:image", content: imageUrl },
  ];
  if (type === "article" && article) {
    meta.push({ property: "article:published_time", content: article.publishedTime });
    if (article.modifiedTime)
      meta.push({ property: "article:modified_time", content: article.modifiedTime });
    if (article.section) meta.push({ property: "article:section", content: article.section });
    (article.authors ?? []).forEach((a) => meta.push({ property: "article:author", content: a }));
    (article.tags ?? []).forEach((t) => meta.push({ property: "article:tag", content: t }));
  }

  const links = noCanonical ? [] : [{ rel: "canonical", href: canonicalUrl ?? url }];
  const favicon = branding?.favicon;
  if (favicon) {
    links.push(
      { rel: "icon", href: favicon.ico, sizes: "48x48" },
      { rel: "icon", type: "image/png", sizes: "32x32", href: favicon.png32 },
      { rel: "apple-touch-icon", sizes: "180x180", href: favicon.apple },
    );
  }
  return {
    title: fullTitle,
    meta,
    links,
    jsonLd: Array.isArray(jsonLd) ? jsonLd : [jsonLd],
  };
}

const escapeAttr = (value) =>
  String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

const attrs = (obj) =>
  Object.entries(obj)
    .map(([k, v]) => `${k}="${escapeAttr(v)}"`)
    .join(" ");

/** Serialises a head description to HTML (used by the prerenderer). */
export function renderHeadToString(head) {
  return [
    `<title>${escapeAttr(head.title)}</title>`,
    ...head.meta.map((m) => `<meta data-seo ${attrs(m)} />`),
    ...head.links.map((l) => `<link data-seo ${attrs(l)} />`),
    ...head.jsonLd.map(
      (data) => `<script data-seo type="application/ld+json">${safeJson(data)}</script>`,
    ),
  ].join("\n    ");
}

/** Applies a head description to the live document (client navigation). */
export function applyHead(head, doc = document) {
  doc.title = head.title;
  doc.head.querySelectorAll("[data-seo]").forEach((el) => el.remove());
  const add = (tag, props, text) => {
    const el = doc.createElement(tag);
    el.setAttribute("data-seo", "");
    Object.entries(props).forEach(([k, v]) => el.setAttribute(k, v));
    if (text) el.textContent = text;
    doc.head.appendChild(el);
  };
  head.meta.forEach((m) => add("meta", m));
  head.links.forEach((l) => add("link", l));
  head.jsonLd.forEach((data) => add("script", { type: "application/ld+json" }, safeJson(data)));
}
