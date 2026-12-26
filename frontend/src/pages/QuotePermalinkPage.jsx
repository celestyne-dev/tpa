import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { ArticleGrid } from "@/components/articles/ArticleGrid";
import { QuoteActions, QuoteGrid } from "@/components/quotes/QuoteCard";
import { ResourceCards } from "@/components/quotes/QuoteHub";
import { Seo } from "@/components/seo/Seo";
import { Container } from "@/components/ui/Container";
import { cn } from "@/utils/format";
import { ContentImage } from "@/components/ui/ContentImage";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { ErrorState } from "@/components/ui/ErrorState";
import { Section } from "@/components/ui/Section";
import { ArticleSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { useQuoteData } from "@/hooks/useContent";
import { quoteKeys } from "@/store/slices/quoteLibrarySlice";
import { NotFoundPage } from "./NotFoundPage";

/**
 * A shareable quote page (/quotes/q/:slug): the exact text and attribution, the graphic
 * if there is one (as the Open Graph image), then related inspiration. Noindex unless an
 * editor approved the quote for indexing (no thin pages in search results).
 */
export function QuotePermalinkPage() {
  const { slug } = useParams();
  const { data, isLoading, isNotFound, isError, retry } = useQuoteData(quoteKeys.quote(slug));
  if (isNotFound) return <NotFoundPage />;
  if (isError) return <ErrorState title="We couldn't load this quote" onRetry={retry} />;
  if (isLoading || !data) return <ArticleSkeleton />;
  const { quote } = data;
  const short =
    quote.text.length > 90 ? `${quote.text.slice(0, 87).replace(/\s+\S*$/, "")}…` : quote.text;
  const isAffirmation = quote.content_type === "affirmation";
  return (
    <>
      <Seo
        title={`“${short}” — ${quote.attribution}`}
        description={quote.reflection || `${quote.text} — ${quote.attribution}`}
        path={quote.path}
        noIndex={data.seo.no_index}
        image={quote.image ?? undefined}
        type="article"
      />
      <Container size="wide" className="pt-8 pb-12 sm:pt-12">
        <nav aria-label="Breadcrumb" className="text-sm text-muted">
          <Link
            to={isAffirmation ? routes.affirmations : routes.quotes}
            className="inline-flex items-center gap-1 hover:text-sage-800"
          >
            <ArrowLeft aria-hidden className="size-4" /> {isAffirmation ? "Affirmations" : "Quotes"}
          </Link>
        </nav>
        <article
          className={cn(
            "mx-auto mt-8",
            // Without a graphic the quote uses the same centred reading column as the
            // reflection below, instead of leaving an empty second column on desktop.
            quote.image?.src
              ? "grid max-w-5xl items-center gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]"
              : "max-w-[46rem]",
          )}
        >
          <div>
            <p className="text-xs font-semibold tracking-[0.16em] text-sage-700 uppercase">
              {quote.type_label}
            </p>
            <blockquote className="mt-4">
              <h1 className="font-serif text-3xl leading-snug font-medium text-balance text-charcoal sm:text-5xl">
                “{quote.text}”
              </h1>
            </blockquote>
            <p className="mt-5 text-base font-medium text-sage-800">
              — {quote.attribution}
              {quote.attribution_detail && (
                <span className="font-normal text-muted">, {quote.attribution_detail}</span>
              )}
            </p>
            {quote.source && (
              <p className="mt-1 text-sm text-muted">
                Source:{" "}
                {quote.source.url ? (
                  <a
                    href={quote.source.url}
                    rel="noopener noreferrer nofollow"
                    target="_blank"
                    className="underline"
                  >
                    {quote.source.title || "original source"}
                  </a>
                ) : (
                  quote.source.title
                )}
                {quote.source.date && ` (${quote.source.date})`}
              </p>
            )}
            <QuoteActions quote={quote} className="mt-5 -ml-2" />
            {quote.categories.length > 0 && (
              <ul className="mt-6 flex flex-wrap gap-2">
                {quote.categories.map((c) => (
                  <li key={c.path}>
                    <Link
                      to={c.path}
                      className="inline-flex min-h-9 items-center rounded-full border border-charcoal/15 px-3 text-sm hover:border-sage-600"
                    >
                      {c.name}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {quote.image?.src && (
            <div className="overflow-hidden rounded-[var(--radius-card)] bg-beige shadow-sm">
              <ContentImage
                image={quote.image}
                priority
                sizes="(min-width: 1024px) 384px, 100vw"
                className="h-auto w-full"
              />
            </div>
          )}
        </article>
        {(quote.reflection || quote.journal_prompt || quote.audio) && (
          <div className="mx-auto mt-12 max-w-[46rem] space-y-6">
            {quote.reflection && (
              <section aria-labelledby="reflection-heading">
                <h2 id="reflection-heading" className="font-serif text-2xl">
                  A reflection
                </h2>
                <p className="mt-3 text-lg leading-relaxed">{quote.reflection}</p>
              </section>
            )}
            {quote.journal_prompt && (
              <aside className="rounded-2xl border-l-4 border-sage-600 bg-sage-50 p-5">
                <p className="font-semibold">Journal prompt</p>
                <p className="mt-2">{quote.journal_prompt}</p>
              </aside>
            )}
            {quote.audio && (
              <section aria-labelledby="audio-heading">
                <h2 id="audio-heading" className="font-serif text-xl">
                  Listen
                </h2>
                <audio controls preload="none" src={quote.audio.url} className="mt-3 w-full">
                  <track kind="captions" />
                </audio>
                <details className="mt-2">
                  <summary className="cursor-pointer text-sm font-semibold text-sage-700">
                    Transcript
                  </summary>
                  <p className="mt-2 whitespace-pre-line">{quote.audio.transcript}</p>
                </details>
              </section>
            )}
          </div>
        )}
      </Container>
      {data.collections.length > 0 && (
        <Section tone="cream" spacing="sm" size="wide" aria-labelledby="permalink-collections">
          <EditorialHeading id="permalink-collections" title="Found in these collections" />
          <ArticleGrid articles={data.collections} className="mt-6" />
        </Section>
      )}
      {data.related.length > 0 && (
        <Section spacing="sm" size="wide" aria-labelledby="permalink-related">
          <EditorialHeading
            id="permalink-related"
            title="More inspiration"
            action={{ to: routes.quotes, label: "All quotes" }}
          />
          <QuoteGrid quotes={data.related} className="mt-6" />
        </Section>
      )}
      {data.resources.length > 0 && (
        <Section tone="cream" spacing="sm" size="wide" aria-labelledby="permalink-resources">
          <EditorialHeading id="permalink-resources" title="Helpful next steps" />
          <ResourceCards items={data.resources} />
        </Section>
      )}
    </>
  );
}
