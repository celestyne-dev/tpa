import { routes } from "@/config/navigation";
import { siteConfig } from "@/config/site";
import { absoluteUrl } from "./format";

const url = (path) => absoluteUrl(path, siteConfig.url);

/** Stable identifiers: every page's entities point at the same Organization and WebSite. */
export const organizationId = () => `${siteConfig.url}/#organization`;
export const websiteId = () => `${siteConfig.url}/#website`;
const personId = (slug) => `${url(routes.author(slug))}#person`;

/** Schema.org types for pages that have a more specific one. */
const PAGE_TYPES = { [routes.about]: "AboutPage", [routes.contact]: "ContactPage" };

/**
 * Organization entity from CMS settings (name, logo, social profiles). Editorial and
 * corrections policies are referenced only while those pages are published.
 */
export function organizationJsonLd(site) {
  const socialLinks = site?.social_links ?? [];
  const logo = site?.seo?.organization_logo?.src ?? site?.branding?.logo?.src;
  const editorial = site?.trust?.editorial_policy?.path;
  const corrections = site?.trust?.corrections_policy?.path;
  return {
    "@context": "https://schema.org",
    "@type": "Organization",
    "@id": organizationId(),
    name: site?.name ?? siteConfig.name,
    alternateName: site?.short_name ?? siteConfig.shortName,
    url: siteConfig.url,
    description: site?.description ?? siteConfig.description,
    ...(logo && { logo: url(logo) }),
    ...(socialLinks.length > 0 && { sameAs: socialLinks.map((s) => s.url) }),
    ...(editorial && { publishingPrinciples: url(editorial) }),
    ...(corrections && { correctionsPolicy: url(corrections) }),
  };
}

export function websiteJsonLd(site) {
  return {
    "@context": "https://schema.org",
    "@type": "WebSite",
    "@id": websiteId(),
    name: site?.name ?? siteConfig.name,
    url: siteConfig.url,
    inLanguage: siteConfig.language,
    publisher: { "@id": organizationId() },
  };
}

/** Site-wide entities, honouring the CMS switches (both on by default). */
export function siteJsonLd(site) {
  const out = [];
  if (site?.seo?.organization_schema !== false) out.push(organizationJsonLd(site));
  if (site?.seo?.website_schema !== false) out.push(websiteJsonLd(site));
  return out;
}

/** A CMS page: accurate modified time from its last publish (or shared content change). */
export function webPageJsonLd(page) {
  return {
    "@context": "https://schema.org",
    "@type": PAGE_TYPES[page.path] ?? "WebPage",
    "@id": url(page.path),
    name: page.seo?.title || page.title,
    url: url(page.path),
    ...(page.seo?.description && { description: page.seo.description }),
    ...(page.published_at && { datePublished: page.published_at }),
    ...(page.updated_at && { dateModified: page.updated_at }),
    inLanguage: siteConfig.language,
    isPartOf: { "@type": "WebSite", "@id": websiteId(), url: siteConfig.url },
    ...(PAGE_TYPES[page.path] && { about: { "@id": organizationId() } }),
  };
}

function imageObject(image) {
  return {
    "@type": "ImageObject",
    url: url(image.src),
    width: image.width,
    height: image.height,
    ...(image.caption && { caption: image.caption }),
  };
}

/** Person only for authors marked as real people; editorial bylines stay organisational. */
function authorEntity(article) {
  const profile = article.author_profile;
  if (profile?.is_person) {
    return {
      "@type": "Person",
      ...(profile.has_page && {
        "@id": personId(profile.slug),
        url: url(routes.author(profile.slug)),
      }),
      name: profile.name,
      ...(profile.bio && { description: profile.bio }),
      ...(profile.image?.src && { image: url(profile.image.src) }),
    };
  }
  return {
    "@type": "Organization",
    "@id": organizationId(),
    name: article.author.name,
    url: siteConfig.url,
  };
}

/** The works an article cites in its Sources blocks. */
function citations(article) {
  return (article.body ?? [])
    .filter((block) => block.type === "sources")
    .flatMap((block) => block.items ?? [])
    .map((item) => ({
      "@type": "CreativeWork",
      name: item.title,
      url: item.url,
      ...(item.publisher && { publisher: { "@type": "Organization", name: item.publisher } }),
    }));
}

/** An author's page: the Person and the page about them. */
export function authorPageJsonLd(author) {
  const pageUrl = url(routes.author(author.slug));
  return {
    "@context": "https://schema.org",
    "@type": "ProfilePage",
    "@id": pageUrl,
    url: pageUrl,
    name: author.name,
    isPartOf: { "@id": websiteId() },
    mainEntity: {
      "@type": "Person",
      "@id": personId(author.slug),
      name: author.name,
      url: pageUrl,
      ...(author.bio && { description: author.bio }),
      ...(author.image?.src && { image: url(author.image.src) }),
      worksFor: { "@id": organizationId() },
    },
  };
}

export function articleJsonLd(article) {
  const images = [article.seo?.og_image, article.image].filter((i) => i?.src);
  const cited = citations(article);
  return {
    "@context": "https://schema.org",
    "@type": "BlogPosting",
    "@id": `${url(routes.content(article))}#article`,
    headline: article.title,
    description: article.seo?.description ?? article.excerpt,
    image: images.map(imageObject),
    datePublished: article.published_at,
    // A material update (set by an editor), never an ordinary database save.
    dateModified: article.content_modified_at ?? article.published_at,
    author: authorEntity(article),
    publisher: {
      "@type": "Organization",
      "@id": organizationId(),
      name: siteConfig.name,
      url: siteConfig.url,
    },
    isPartOf: { "@id": websiteId() },
    mainEntityOfPage: { "@type": "WebPage", "@id": url(routes.content(article)) },
    ...(cited.length > 0 && { citation: cited }),
    ...(article.topic && { articleSection: article.topic.name }),
    ...(article.tags?.length && { keywords: article.tags.join(", ") }),
    inLanguage: siteConfig.language,
  };
}

/** The Quotes landing page: a CollectionPage listing the collections shown on it. */
export function quoteCollectionsJsonLd(collections, path) {
  return {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    "@id": `${url(path)}#collections`,
    name: "Quote collections",
    url: url(path),
    isPartOf: { "@id": websiteId() },
    inLanguage: siteConfig.language,
    mainEntity: {
      "@type": "ItemList",
      itemListElement: collections.map((c, index) => ({
        "@type": "ListItem",
        position: index + 1,
        url: url(routes.content(c)),
        name: c.title,
      })),
    },
  };
}

export function breadcrumbJsonLd(items) {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((item, index) => ({
      "@type": "ListItem",
      position: index + 1,
      name: item.name,
      item: url(item.href),
    })),
  };
}

/** Serialises JSON for inline <script> tags without allowing tag breakout. */
export function safeJson(data) {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}

/**
 * Product structured data with accurate offers only: an Offer is included per
 * real price when the product can be bought now. Coming-soon and free products
 * get no Offer. No ratings, reviews or stock counts are ever emitted.
 */
export function productJsonLd(product) {
  const image = product.seo?.og_image ?? product.cover;
  const offers =
    product.availability === "available"
      ? product.prices.map((price) => ({
          "@type": "Offer",
          price: price.amount,
          priceCurrency: price.currency,
          availability: "https://schema.org/InStock",
          url: url(routes.product(product.slug)),
          ...(price.promotion_ends_at && { priceValidUntil: price.promotion_ends_at.slice(0, 10) }),
        }))
      : [];
  return {
    "@context": "https://schema.org",
    "@type": "Product",
    name: product.title,
    description: product.seo?.description || product.description,
    sku: product.id,
    url: url(routes.product(product.slug)),
    ...(image?.src && { image: [url(image.src)] }),
    brand: { "@type": "Brand", name: siteConfig.name },
    ...(product.categories?.[0] && { category: product.categories[0].name }),
    ...(offers.length && { offers: offers.length === 1 ? offers[0] : offers }),
  };
}

/**
 * Course structured data (schema.org/Course) for published courses only. Offers are real
 * prices from the course product; free courses are marked isAccessibleForFree. No ratings
 * or enrolment counts are emitted.
 */
export function courseJsonLd(course, { isoDuration } = {}) {
  const image = course.seo?.image ?? course.cover;
  const offers = course.is_free
    ? [{ "@type": "Offer", price: "0", priceCurrency: "USD", category: "Free" }]
    : course.availability === "available"
      ? (course.prices ?? []).map((price) => ({
          "@type": "Offer",
          price: price.amount,
          priceCurrency: price.currency,
          category: "Paid",
          availability: "https://schema.org/InStock",
          url: url(routes.course(course.slug)),
        }))
      : [];
  return {
    "@context": "https://schema.org",
    "@type": "Course",
    name: course.title,
    description: course.seo?.description || course.summary,
    url: url(routes.course(course.slug)),
    inLanguage: "en",
    isAccessibleForFree: Boolean(course.is_free),
    provider: { "@type": "Organization", name: siteConfig.name, sameAs: siteConfig.url },
    ...(image?.src && { image: [url(image.src)] }),
    ...(course.outcomes?.length && { teaches: course.outcomes }),
    ...(course.level && course.level !== "all_levels" && { educationalLevel: course.level }),
    ...(course.author?.is_person && {
      instructor: [{ "@type": "Person", name: course.author.name }],
    }),
    hasCourseInstance: [
      {
        "@type": "CourseInstance",
        courseMode: "online",
        ...(isoDuration &&
          course.total_minutes && {
            courseWorkload: isoDuration(course.total_minutes),
          }),
      },
    ],
    ...(offers.length && { offers }),
  };
}

/** A learning path as an ordered ItemList of its published programmes (Course items). */
export function learningPathJsonLd(path) {
  return {
    "@context": "https://schema.org",
    "@type": "ItemList",
    name: path.title,
    description: path.summary,
    url: url(`/learning-paths/${path.slug}`),
    numberOfItems: path.curriculum.length,
    itemListOrder: "https://schema.org/ItemListOrderAscending",
    itemListElement: path.curriculum.map((item, index) => ({
      "@type": "ListItem",
      position: index + 1,
      item: {
        "@type": "Course",
        name: item.course.title,
        description: item.course.summary || item.course.title,
        url: url(`/courses/${item.course.slug}`),
        provider: { "@type": "Organization", name: siteConfig.name, sameAs: siteConfig.url },
      },
    })),
  };
}
