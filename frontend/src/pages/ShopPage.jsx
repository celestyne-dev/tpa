import { BookOpen, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { useMemo } from "react";
import { useSearchParams } from "react-router";
import { NewsletterPanel } from "@/components/newsletter/NewsletterPanel";
import { CurrencySwitcher } from "@/components/products/CurrencySwitcher";
import { ProductCard } from "@/components/products/ProductCard";
import { ResourcesNav } from "@/components/products/ResourcesNav";
import { Seo } from "@/components/seo/Seo";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { IconFeature } from "@/components/ui/IconFeature";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Section } from "@/components/ui/Section";
import { SectionHeading } from "@/components/ui/SectionHeading";
import { CardGridSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { shopPromise } from "@/data/marketing";
import { useProducts, useSite } from "@/hooks/useContent";
import { useDisplayCurrency } from "@/hooks/useShop";
import { breadcrumbJsonLd } from "@/utils/structuredData";
import { PRICE_BANDS, SHELVES, filterProducts, typesIn } from "@/commerce/filterProducts";
import { cn } from "@/utils/format";

const SORTS = {
  featured: "Featured",
  newest: "Newest",
  price_asc: "Price: low to high",
  price_desc: "Price: high to low",
  title: "Title A–Z",
};
const PAGE_SIZE = 12;
const selectClass = "w-full rounded-xl border border-charcoal/15 bg-white px-3 py-2.5 text-base";

export function ShopPage() {
  const { data: site } = useSite();
  const { data: products, meta, isLoading, isError, retry } = useProducts();
  const { currency, setCurrency, currencies } = useDisplayCurrency();
  const [params, setParams] = useSearchParams();
  const filters = {
    q: params.get("q") ?? "",
    category: params.get("category") ?? "",
    collection: params.get("collection") ?? "",
    sort: SORTS[params.get("sort")] ? params.get("sort") : "featured",
    shelf: SHELVES[params.get("shelf")] ? params.get("shelf") : "",
    type: params.get("type") ?? "",
    price: PRICE_BANDS[params.get("price")] ? params.get("price") : "",
  };
  const update = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next, { replace: key !== "page", preventScrollReset: key !== "page" });
  };
  const visible = useMemo(
    () =>
      filterProducts(
        products ?? [],
        { ...filters, sort: filters.sort === "featured" && filters.shelf ? "" : filters.sort },
        currency,
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [
      products,
      filters.q,
      filters.category,
      filters.collection,
      filters.sort,
      filters.shelf,
      filters.type,
      filters.price,
      currency,
    ],
  );
  const pages = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const page = Math.min(pages, Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1));
  const shown = visible.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const types = useMemo(() => typesIn(products ?? []), [products]);
  const available = useMemo(
    () =>
      Object.keys(SHELVES).filter(
        (key) => filterProducts(products ?? [], { shelf: key }, currency).length > 0,
      ),
    [products, currency],
  );
  const shop = site?.shop ?? {};
  const categories = meta.categories ?? [];
  const collections = meta.collections ?? [];
  const hasFilters =
    filters.q ||
    filters.category ||
    filters.collection ||
    filters.shelf ||
    filters.type ||
    filters.price;
  const crumbs = [
    { name: "Home", href: routes.home },
    { name: "Shop", href: routes.shop },
  ];

  return (
    <>
      <Seo
        title="Shop — eBooks, Workbooks & Personal Growth Guides"
        description={
          shop.intro ||
          "Original Think Positive Always eBooks, workbooks and journals for a stronger mindset, confidence and resilience."
        }
        path={routes.shop}
        jsonLd={[breadcrumbJsonLd(crumbs)]}
      />
      <ResourcesNav />
      <PageHeader
        eyebrow="The shop"
        title={shop.title || "Tools for Your Growth Journey"}
        description={shop.intro}
        breadcrumbs={crumbs}
      />

      <Section aria-labelledby="catalog-heading">
        <SectionHeading
          id="catalog-heading"
          eyebrow="Digital resources"
          title="Browse the collection"
          description="Every title is an original Think Positive Always resource. Products marked “Coming soon” are still being written and can't be bought yet."
        />
        {shop.notice && (
          <div className="mt-8 max-w-3xl">
            <Notice title="Good to know">{shop.notice}</Notice>
          </div>
        )}

        {available.length > 0 && (
          <nav aria-label="Shop shelves" className="mt-10">
            <ul className="flex gap-2 overflow-x-auto pb-1">
              {[["", "All"], ...available.map((k) => [k, SHELVES[k]])].map(([key, label]) => (
                <li key={key || "all"} className="shrink-0">
                  <button
                    type="button"
                    aria-pressed={filters.shelf === key}
                    onClick={() => update("shelf", key)}
                    className={cn(
                      "rounded-full px-4 py-1.5 text-sm whitespace-nowrap",
                      filters.shelf === key
                        ? "bg-charcoal font-medium text-ivory"
                        : "border border-charcoal/20 bg-white hover:border-charcoal/40",
                    )}
                  >
                    {label}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        )}

        <form
          role="search"
          aria-label="Filter products"
          className="mt-6 grid gap-4 rounded-2xl border border-charcoal/10 bg-white/70 p-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-[1.4fr_repeat(5,minmax(0,1fr))]"
          onSubmit={(event) => event.preventDefault()}
        >
          <label className="relative block">
            <span className="sr-only">Search products</span>
            <Search
              aria-hidden
              className="absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted"
            />
            <input
              type="search"
              value={filters.q}
              onChange={(e) => update("q", e.target.value)}
              placeholder="Search titles"
              className="w-full rounded-xl border border-charcoal/15 bg-white py-2.5 pr-3 pl-10 text-base focus:border-sage-600 focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="sr-only">Category</span>
            <select
              value={filters.category}
              onChange={(e) => update("category", e.target.value)}
              className={selectClass}
            >
              <option value="">All categories</option>
              {categories.map((c) => (
                <option key={c.slug} value={c.slug}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="sr-only">Collection</span>
            <select
              value={filters.collection}
              onChange={(e) => update("collection", e.target.value)}
              className={selectClass}
            >
              <option value="">All collections</option>
              {collections.map((c) => (
                <option key={c.slug} value={c.slug}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="sr-only">Type</span>
            <select
              value={filters.type}
              onChange={(e) => update("type", e.target.value)}
              className={selectClass}
            >
              <option value="">All types</option>
              {types.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="sr-only">Price</span>
            <select
              value={filters.price}
              onChange={(e) => update("price", e.target.value)}
              className={selectClass}
            >
              <option value="">Any price</option>
              {Object.entries(PRICE_BANDS).map(([value, band]) => (
                <option key={value} value={value}>
                  {value === "free" ? band.label : `${band.label} (${currency})`}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="sr-only">Sort by</span>
            <select
              value={filters.sort}
              onChange={(e) => update("sort", e.target.value === "featured" ? "" : e.target.value)}
              className={selectClass}
            >
              {Object.entries(SORTS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </form>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
          <p className="text-sm text-muted" aria-live="polite">
            {isLoading
              ? "Loading products…"
              : `${visible.length} ${visible.length === 1 ? "product" : "products"}${
                  pages > 1 ? ` · page ${page} of ${pages}` : ""
                }`}
          </p>
          <CurrencySwitcher currency={currency} currencies={currencies} onChange={setCurrency} />
        </div>

        <div className="mt-8">
          {isLoading ? (
            <CardGridSkeleton count={4} className="lg:grid-cols-3" />
          ) : isError ? (
            <ErrorState onRetry={retry} title="We couldn't load the shop" />
          ) : visible.length === 0 ? (
            <EmptyState
              icon={BookOpen}
              title={hasFilters ? "No products match" : "No products yet"}
              description={
                hasFilters
                  ? "Try a different search or clear the filters."
                  : "Our first titles are being written. Please check back soon."
              }
            />
          ) : (
            <>
              <ul className="grid gap-8 sm:grid-cols-2 lg:grid-cols-3">
                {shown.map((product) => (
                  <li key={product.id}>
                    <ProductCard product={product} currency={currency} showHighlights />
                  </li>
                ))}
              </ul>
              {pages > 1 && (
                <nav
                  aria-label="Shop pages"
                  className="mt-10 flex flex-wrap items-center justify-center gap-2"
                >
                  <button
                    type="button"
                    disabled={page === 1}
                    onClick={() => update("page", String(page - 1))}
                    className="inline-flex items-center gap-1 rounded-full border border-charcoal/20 px-3 py-1.5 text-sm disabled:opacity-40"
                  >
                    <ChevronLeft aria-hidden className="size-4" /> Previous
                  </button>
                  {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
                    <button
                      key={n}
                      type="button"
                      aria-label={`Page ${n}`}
                      aria-current={n === page ? "page" : undefined}
                      onClick={() => update("page", n === 1 ? "" : String(n))}
                      className={cn(
                        "size-9 rounded-full text-sm tabular-nums",
                        n === page ? "bg-charcoal text-ivory" : "border border-charcoal/20",
                      )}
                    >
                      {n}
                    </button>
                  ))}
                  <button
                    type="button"
                    disabled={page === pages}
                    onClick={() => update("page", String(page + 1))}
                    className="inline-flex items-center gap-1 rounded-full border border-charcoal/20 px-3 py-1.5 text-sm disabled:opacity-40"
                  >
                    Next <ChevronRight aria-hidden className="size-4" />
                  </button>
                </nav>
              )}
            </>
          )}
        </div>
      </Section>

      <Section tone="cream" aria-labelledby="shop-promise-heading">
        <SectionHeading
          id="shop-promise-heading"
          title="What to expect from our resources"
          align="center"
        />
        <ul className="mt-12 grid gap-10 sm:grid-cols-2 lg:grid-cols-4">
          {shopPromise.map((item) => (
            <li key={item.title}>
              <IconFeature icon={item.icon} title={item.title} className="flex-col">
                {item.text}
              </IconFeature>
            </li>
          ))}
        </ul>
      </Section>

      <Section spacing="sm" size="wide" aria-label="Newsletter">
        <NewsletterPanel description="Want to know when new titles launch? The Positive Reset will share news about new resources once sign-ups open." />
      </Section>
    </>
  );
}
