import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ArticleGrid } from "@/components/articles/ArticleGrid";
import { QuoteGrid } from "@/components/quotes/QuoteCard";
import { HubSections, QuoteSearch } from "@/components/quotes/QuoteHub";
import { Seo } from "@/components/seo/Seo";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pagination } from "@/components/ui/Pagination";
import { Section } from "@/components/ui/Section";
import { routes } from "@/config/navigation";
import { pageParam, quoteListQuery } from "@/data/queries";
import { useQuoteCollections, useQuoteData } from "@/hooks/useContent";
import { useContentApi } from "@/services/contentApiContext";
import { quoteKeys } from "@/store/slices/quoteLibrarySlice";
import { quoteCollectionsJsonLd } from "@/utils/structuredData";
import { NotFoundPage } from "./NotFoundPage";

const TITLE = "Quotes for a Better Mindset";
const DESCRIPTION =
  "Original Think Positive Always reflections and carefully attributed quotes on confidence, resilience, healing and hope, with curated collections to read, save and share.";
const SORTS = [
  ["relevance", "Most relevant"],
  ["latest", "Latest"],
  ["popular", "Most popular"],
  ["featured", "Featured"],
  ["random", "Random inspiration"],
];
const chip =
  "inline-flex min-h-11 items-center rounded-full border px-4 text-sm font-medium whitespace-nowrap transition-colors";
const FILTER_KEYS = ["q", "category", "emotion", "type", "author", "sort", "p"];

/** Search results (client-side; the URL keeps the filters, and filtered views are noindex). */
function QuoteResults({ params, setParams }) {
  const api = useContentApi();
  const [state, setState] = useState({ status: "loading" });
  const query = Object.fromEntries(
    FILTER_KEYS.filter((k) => params.get(k)).map((k) => [k, params.get(k)]),
  );
  const page = Number(query.p) || 1;
  const signature = JSON.stringify(query);
  useEffect(() => {
    let live = true;
    const { p, ...rest } = JSON.parse(signature);
    api
      .quoteSearch({ ...rest, page: Number(p) || 1, page_size: 24 })
      .then((res) => live && setState({ status: "ok", items: res.data, meta: res.meta }))
      .catch(() => live && setState({ status: "error" }));
    return () => {
      live = false;
    };
  }, [api, signature]);
  const set = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "p") next.delete("p");
    setParams(next);
  };
  const pagination = state.meta?.pagination;
  const hrefFor = (n) => {
    const next = new URLSearchParams(params);
    if (n > 1) next.set("p", String(n));
    else next.delete("p");
    return `${routes.quotes}?${next}`;
  };
  return (
    <Section spacing="sm" size="wide" aria-labelledby="quote-results-heading">
      <EditorialHeading
        id="quote-results-heading"
        title={
          query.q
            ? `Quotes matching “${query.q}”`
            : query.author
              ? `Quotes by ${query.author}`
              : "Matching quotes"
        }
        description={
          pagination
            ? `${pagination.total} ${pagination.total === 1 ? "quote" : "quotes"}`
            : undefined
        }
      />
      <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-muted">Sort</span>
          <select
            value={state.meta?.sort ?? query.sort ?? ""}
            onChange={(e) => set("sort", e.target.value)}
            className="min-h-10 rounded-full border border-charcoal/15 bg-white px-3"
          >
            {SORTS.filter(([k]) => k !== "relevance" || query.q).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2">
          <span className="text-muted">Show</span>
          <select
            value={query.type ?? ""}
            onChange={(e) => set("type", e.target.value)}
            className="min-h-10 rounded-full border border-charcoal/15 bg-white px-3"
          >
            <option value="">Quotes and affirmations</option>
            <option value="quotes">Quotes only</option>
            <option value="affirmations">Affirmations only</option>
          </select>
        </label>
        <Link to={routes.quotes} className="font-semibold text-sage-700 hover:underline">
          Clear filters
        </Link>
      </div>
      {state.status === "loading" && <p className="mt-6 text-muted">Searching…</p>}
      {state.status === "error" && (
        <p className="mt-6 text-muted">Search isn't available right now. Please try again.</p>
      )}
      {state.status === "ok" && state.meta?.terms?.length > 0 && (
        <p className="mt-6 text-sm">
          Browse:{" "}
          {state.meta.terms.map((t, i) => (
            <span key={t.path}>
              {i > 0 && " · "}
              <Link to={t.path} className="font-semibold text-sage-700 hover:underline">
                {t.name}
              </Link>
            </span>
          ))}
        </p>
      )}
      {state.status === "ok" && state.items.length > 0 && (
        <QuoteGrid quotes={state.items} className="mt-6" />
      )}
      {state.status === "ok" && state.items.length === 0 && (
        <div className="mt-6 rounded-[var(--radius-card)] bg-cream p-6">
          <p className="font-medium">No quotes match yet.</p>
          <p className="mt-1 text-sm text-muted">
            Try a shorter word, a feeling such as “hopeful”, or browse the topics below.
          </p>
        </div>
      )}
      {state.meta?.collections?.length > 0 && (
        <div className="mt-10">
          <EditorialHeading title="Matching collections" size="sm" />
          <ArticleGrid articles={state.meta.collections} className="mt-5" />
        </div>
      )}
      {pagination && pagination.total_pages > 1 && (
        <Pagination
          page={page}
          totalPages={pagination.total_pages}
          hrefFor={hrefFor}
          label="Quote result pages"
        />
      )}
    </Section>
  );
}

/**
 * /quotes: the inspiration hub (configurable sections from Quotes Studio), quote search
 * with filters and pagination, and the quote collections (unchanged URLs, with
 * /quotes/page/N for older collections).
 */
export function QuotesPage() {
  const params = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const page = pageParam(params.page);
  // Old links: ?topic= filtered collections by editorial topic; still honoured.
  const topic = searchParams.get("topic") || undefined;
  const searching = FILTER_KEYS.some((k) => k !== "sort" && k !== "p" && searchParams.get(k));
  const filtered = searching || Boolean(topic);
  const hub = useQuoteData(quoteKeys.home("quotes"));
  const list = useQuoteCollections({ ...quoteListQuery(page ?? 1), topic });

  const outOfRange =
    page === null ||
    (params.page !== undefined && list.pagination && page > list.pagination.total_pages);
  if (outOfRange && !filtered) return <NotFoundPage />;
  const hero = hub.data?.hero;
  const empty = list.data && list.data.length === 0 && hub.data && !hub.data.has_quotes;
  const firstPage = (page ?? 1) === 1;

  return (
    <>
      <Seo
        title={page > 1 ? `Quote Collections (Page ${page})` : TITLE}
        description={DESCRIPTION}
        path={routes.quotesPage(page)}
        noIndex={empty || filtered}
        jsonLd={list.data?.length ? [quoteCollectionsJsonLd(list.data, routes.quotes)] : []}
      />
      <PageHeader
        eyebrow={hero?.eyebrow || "Words to live by"}
        title={
          page > 1
            ? `Quote collections · Page ${page}`
            : hero?.title || "Quotes for a better mindset"
        }
        size="wide"
        description={firstPage ? hero?.text || DESCRIPTION : undefined}
        breadcrumbs={[
          { name: "Home", href: routes.home },
          { name: "Quotes", href: routes.quotes },
        ]}
      >
        <QuoteSearch key={searchParams.get("q") ?? ""} defaultValue={searchParams.get("q") ?? ""} />
      </PageHeader>

      {searching && <QuoteResults params={searchParams} setParams={setSearchParams} />}
      {!filtered && firstPage && <HubSections data={hub.data} page="quotes" />}

      <Section
        tone="cream"
        spacing="sm"
        size="wide"
        aria-labelledby="latest-collections-heading"
        id="all-collections"
      >
        <EditorialHeading
          id="latest-collections-heading"
          title={
            topic
              ? "Matching collections"
              : page > 1
                ? `Quote collections · Page ${page}`
                : "Quote collections"
          }
          description={
            firstPage && !topic
              ? "Curated collections with our own reflections and practical ways to use each idea."
              : undefined
          }
        />
        {list.topics?.length > 0 && (
          <nav aria-label="Quote categories" className="-mx-5 mt-5 sm:mx-0">
            <ul className="flex [scrollbar-width:none] gap-2 overflow-x-auto px-5 pb-1 sm:flex-wrap sm:overflow-visible sm:px-0">
              <li className="shrink-0">
                <Link
                  to={`${routes.quotes}#all-collections`}
                  aria-current={!topic ? "page" : undefined}
                  className={`${chip} ${!topic ? "border-sage-700 bg-sage-700 text-white" : "border-charcoal/15 bg-white/60 text-ink hover:border-sage-600"}`}
                >
                  All
                </Link>
              </li>
              {list.topics.map((t) => (
                <li key={t.slug} className="shrink-0">
                  <Link
                    to={`${routes.quotes}?topic=${encodeURIComponent(t.slug)}`}
                    aria-current={topic === t.slug ? "page" : undefined}
                    className={`${chip} ${topic === t.slug ? "border-sage-700 bg-sage-700 text-white" : "border-charcoal/15 bg-white/60 text-ink hover:border-sage-600"}`}
                  >
                    {t.name}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        )}
        {list.isLoading ? (
          <p className="mt-6 text-muted">Loading collections…</p>
        ) : list.data?.length > 0 ? (
          <ArticleGrid articles={list.data} className="mt-6" />
        ) : (
          <p className="mt-6 text-muted">
            {topic
              ? "No collections match yet. Try another topic or search."
              : "Our first quote collections are on the way."}
          </p>
        )}
        {!topic && (
          <Pagination
            page={page ?? 1}
            totalPages={list.pagination?.total_pages}
            hrefFor={routes.quotesPage}
            label="Quote collection pages"
          />
        )}
      </Section>
    </>
  );
}
