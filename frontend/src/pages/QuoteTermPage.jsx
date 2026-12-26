import { useParams, useSearchParams } from "react-router";
import { ArticleGrid } from "@/components/articles/ArticleGrid";
import { QuoteGrid, TermChips } from "@/components/quotes/QuoteCard";
import { ResourceCards } from "@/components/quotes/QuoteHub";
import { Seo } from "@/components/seo/Seo";
import { ContentImage } from "@/components/ui/ContentImage";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { ErrorState } from "@/components/ui/ErrorState";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pagination } from "@/components/ui/Pagination";
import { Section } from "@/components/ui/Section";
import { ArticleSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { pageParam } from "@/data/queries";
import { useQuoteData } from "@/hooks/useContent";
import { quoteKeys } from "@/store/slices/quoteLibrarySlice";
import { breadcrumbJsonLd } from "@/utils/structuredData";
import { NotFoundPage } from "./NotFoundPage";

const KINDS = {
  category: { base: routes.quotes, crumb: "Quotes", pathFor: routes.quoteTopic, suffix: "quotes" },
  emotion: { base: routes.quotes, crumb: "Quotes", pathFor: routes.quoteEmotion, suffix: "" },
  affirmation: {
    base: routes.affirmations,
    crumb: "Affirmations",
    pathFor: routes.affirmationCategory,
    suffix: "affirmations",
  },
};

/**
 * A curated landing page: /quotes/topics/:slug, /quotes/emotions/:slug or
 * /affirmations/:slug. Indexable only when an editor approved it and it has published
 * quotes (the API decides); ?p=N pages are noindex.
 */
export function QuoteTermPage({ kind }) {
  const { slug } = useParams();
  const [search] = useSearchParams();
  const page = pageParam(search.get("p") ?? undefined) ?? 1;
  const { data, isLoading, isNotFound, isError, retry } = useQuoteData(
    quoteKeys.term(kind, slug, page),
  );
  const cfg = KINDS[kind];
  if (isNotFound) return <NotFoundPage />;
  if (isError) return <ErrorState title="We couldn't load this page" onRetry={retry} />;
  if (isLoading || !data) return <ArticleSkeleton />;
  const { term } = data;
  const path = cfg.pathFor(term.slug);
  const title =
    kind === "emotion"
      ? `Quotes for when you're ${term.name.replace(/^Feeling /i, "feeling ").toLowerCase()}`
      : `${term.name} ${cfg.suffix}`.trim();
  const heading = kind === "emotion" ? term.name : title.replace(/^./, (c) => c.toUpperCase());
  const crumbs = [
    { name: "Home", href: routes.home },
    { name: cfg.crumb, href: cfg.base },
    { name: term.name, href: path },
  ];
  const hrefFor = (n) => (n > 1 ? `${path}?p=${n}` : path);
  return (
    <>
      <Seo
        title={term.seo?.title || heading}
        description={
          term.seo?.description || term.description || `${heading} from Think Positive Always.`
        }
        path={path}
        canonicalUrl={term.seo?.canonical_url ?? undefined}
        noIndex={term.seo?.no_index || page > 1}
        image={term.image ?? undefined}
        jsonLd={[
          breadcrumbJsonLd(crumbs),
          {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            name: heading,
            description: term.seo?.description || term.description || undefined,
            url: path,
          },
        ]}
      />
      <PageHeader
        eyebrow={kind === "emotion" ? "When you're…" : cfg.crumb}
        title={heading}
        size="wide"
        description={term.description || undefined}
        breadcrumbs={crumbs}
      />
      {(term.introduction || term.image?.src) && (
        <Section spacing="sm" size="wide">
          <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_22rem]">
            {term.introduction && (
              <div className="prose-tpa max-w-[46rem]">
                {term.introduction.split(/\n{2,}/).map((p) => (
                  <p key={p.slice(0, 40)}>{p}</p>
                ))}
              </div>
            )}
            {term.image?.src && (
              <div className="overflow-hidden rounded-[var(--radius-card)] bg-beige">
                <ContentImage image={term.image} sizes="352px" className="h-auto w-full" />
              </div>
            )}
          </div>
        </Section>
      )}
      <Section tone="cream" spacing="sm" size="wide" aria-labelledby="term-quotes">
        <EditorialHeading
          id="term-quotes"
          title={page > 1 ? `${heading} · Page ${page}` : heading}
          description={`${data.pagination.total} ${data.pagination.total === 1 ? "entry" : "entries"}`}
        />
        <QuoteGrid quotes={data.quotes} className="mt-6" />
        {data.pagination.total_pages > 1 && (
          <Pagination
            page={page}
            totalPages={data.pagination.total_pages}
            hrefFor={hrefFor}
            label={`${heading} pages`}
          />
        )}
      </Section>
      {data.collections.length > 0 && (
        <Section spacing="sm" size="wide" aria-labelledby="term-collections">
          <EditorialHeading id="term-collections" title="Collections on this theme" />
          <ArticleGrid articles={data.collections} className="mt-6" />
        </Section>
      )}
      {data.resources.length > 0 && (
        <Section tone="cream" spacing="sm" size="wide" aria-labelledby="term-resources">
          <EditorialHeading id="term-resources" title="Helpful next steps" />
          <ResourceCards items={data.resources} />
        </Section>
      )}
      {data.related_terms.length > 0 && (
        <Section spacing="sm" size="wide" aria-labelledby="term-related">
          <EditorialHeading id="term-related" title="Related themes" size="sm" />
          <TermChips terms={data.related_terms} label="Related themes" className="mt-5" />
        </Section>
      )}
    </>
  );
}
