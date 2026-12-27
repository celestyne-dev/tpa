/** Client-side catalogue filtering and sorting (the full catalogue is prerendered). */
function priceOf(product, currency) {
  if (product.availability === "free") return 0;
  if (product.availability !== "available") return null;
  return product.prices.find((p) => p.currency === currency)?.amount_minor ?? null;
}

/**
 * Shelves (Commerce Studio 2027). Each is a plain fact about the product, never a claim
 * about sales or popularity: "new" means first published in the last NEW_DAYS days.
 */
export const SHELVES = {
  featured: "Featured",
  new: "New releases",
  free: "Free resources",
  courses: "Courses & masterclasses",
  bundles: "Bundles",
  membership: "Included with membership",
};
export const NEW_DAYS = 90;

/** Price bands in the shown currency's major units (no conversion between currencies). */
export const PRICE_BANDS = {
  free: { label: "Free", test: (minor) => minor === 0 },
  under10: { label: "Under 10", test: (minor) => minor > 0 && minor < 1000 },
  "10to25": { label: "10 to 25", test: (minor) => minor >= 1000 && minor <= 2500 },
  over25: { label: "Over 25", test: (minor) => minor > 2500 },
};

const COURSE_TYPES = new Set(["course", "masterclass"]);

function onShelf(product, shelf, now) {
  switch (shelf) {
    case "featured":
      return product.featured;
    case "new": {
      const at = Date.parse(product.published_at ?? "");
      return Number.isFinite(at) && now - at <= NEW_DAYS * 86_400_000;
    }
    case "free":
      return product.availability === "free";
    case "courses":
      return COURSE_TYPES.has(product.type) || Boolean(product.course);
    case "bundles":
      return product.type === "bundle";
    case "membership":
      return Boolean(product.included_with_membership);
    default:
      return true;
  }
}

export function filterProducts(
  products,
  { q, category, collection, type, sort, shelf, price },
  currency,
  now = Date.now(),
) {
  let items = products;
  if (shelf && SHELVES[shelf]) items = items.filter((p) => onShelf(p, shelf, now));
  if (category) items = items.filter((p) => p.categories.some((c) => c.slug === category));
  if (collection) items = items.filter((p) => p.collections?.includes(collection));
  if (type) items = items.filter((p) => p.type === type);
  if (price && PRICE_BANDS[price]) {
    items = items.filter((p) => {
      const minor = priceOf(p, currency);
      return minor !== null && PRICE_BANDS[price].test(minor);
    });
  }
  if (q) {
    const needle = q.toLowerCase();
    items = items.filter((p) =>
      `${p.title} ${p.subtitle} ${p.description} ${p.type_label}`.toLowerCase().includes(needle),
    );
  }
  const sorted = [...items];
  if (sort === "newest" || (shelf === "new" && !sort))
    sorted.sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));
  else if (sort === "title") sorted.sort((a, b) => a.title.localeCompare(b.title));
  else if (sort === "price_asc" || sort === "price_desc") {
    const dir = sort === "price_asc" ? 1 : -1;
    sorted.sort((a, b) => {
      const pa = priceOf(a, currency);
      const pb = priceOf(b, currency);
      if (pa === null) return 1;
      if (pb === null) return -1;
      return (pa - pb) * dir;
    });
  }
  return sorted;
}

/** The product types present in a catalogue, for the type filter (label from the data). */
export function typesIn(products) {
  const seen = new Map();
  for (const p of products) if (!seen.has(p.type)) seen.set(p.type, p.type_label);
  return [...seen].map(([value, label]) => ({ value, label }));
}
