import { ArrowLeft } from "lucide-react";
import { useMemo } from "react";
import { Link, useParams } from "react-router";
import { ArticleRows } from "@/components/articles/ArticleGrid";
import { AuthorBox } from "@/components/articles/AuthorBox";
import { Byline } from "@/components/articles/Byline";
import { ShareLinks } from "@/components/articles/ShareLinks";
import { LessonBody } from "@/components/courses/LessonBody";
import { ArticleNewsletterCta } from "@/components/newsletter/ArticleNewsletterCta";
import { NEWSLETTER_DESCRIPTION } from "@/components/newsletter/NewsletterPanel";
import { MobileContents, SidebarContents } from "@/components/quotes/CollectionContents";
import { collectionContents } from "@/components/quotes/collectionContents";
import { CollectionDailyQuote, CollectionResources } from "@/components/quotes/CollectionSidebar";
import { Seo } from "@/components/seo/Seo";
import { ArticleSidebar } from "@/components/sidebar/ArticleSidebar";
import { Badge } from "@/components/ui/Badge";
import { Breadcrumbs } from "@/components/ui/Breadcrumbs";
import { Container } from "@/components/ui/Container";
import { ContentImage } from "@/components/ui/ContentImage";
import { imageFit, ratioOf } from "@/components/ui/imageFit";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { ErrorState } from "@/components/ui/ErrorState";
import { ArticleSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { siteConfig } from "@/config/site";
import { useQuoteCollection, useTopics } from "@/hooks/useContent";
import { absoluteUrl } from "@/utils/format";
import { articleJsonLd, breadcrumbJsonLd } from "@/utils/structuredData";
import { CmsRoute } from "./CmsPage";

/**
 * One quote collection (/quotes/:slug), laid out like an article page: the collection
 * (breadcrumbs, category, title, introduction, byline, image, quotes, reflections, sharing,
 * related content) with a sidebar beside it on wide screens and below it on phones and
 * tablets. The sidebar is built from what the collection API returns (there is no CMS
 * article-sidebar payload for collections): its contents, topics, the Quote of the Day,
 * The Positive Reset and recommended resources.
 */
export function QuoteCollectionView({
  collection,
  relatedArticles = [],
  relatedCollections = [],
  resources = [],
  topics = [],
}) {
  const topic = collection.topic;
  const path = routes.quote(collection.slug);
  const pinPage = collection.canonical_url || absoluteUrl(path, siteConfig.url);
  const { blocks, toc } = useMemo(() => collectionContents(collection.body), [collection.body]);
  // Never recommend the collection itself, and never show the same link twice.
  const otherCollections = relatedCollections.filter((c) => c.slug !== collection.slug);
  const shown = new Set([
    path,
    ...otherCollections.map((c) => routes.quote(c.slug)),
    ...relatedArticles.map((a) => routes.article(a.slug)),
  ]);
  const extraResources = resources.filter((r) => r.path && !shown.has(r.path));
  const sidebar = [
    { type: "element", key: "contents", element: <SidebarContents key="contents" toc={toc} /> },
    topics.length > 0 && {
      type: "topics_grid",
      key: "collection-topics",
      data: { heading: "Relevant topics", topics },
    },
    {
      type: "element",
      key: "daily",
      element: <CollectionDailyQuote key="daily" />,
    },
    {
      // Same wording as the article sidebar's default newsletter section (the quotes API
      // sends no sidebar); the readiness check and form come from ArticleSidebar unchanged.
      type: "newsletter_cta",
      key: "collection-newsletter",
      variant: "compact",
      data: {
        eyebrow: "Daily newsletter",
        description: NEWSLETTER_DESCRIPTION,
        show_first_name: false,
        show_learn_more: true,
      },
    },
    extraResources.length > 0 && {
      type: "element",
      key: "resources",
      element: <CollectionResources key="resources" items={extraResources} />,
    },
  ].filter(Boolean);
  const hasRelated = otherCollections.length > 0 || relatedArticles.length > 0;

  return (
    <Container size="wide" className="pt-8 pb-16 sm:pt-10 sm:pb-24">
      <Breadcrumbs
        items={[
          { name: "Home", href: routes.home },
          { name: "Quotes", href: routes.quotes },
          { name: collection.title, href: path },
        ]}
      />
      <div className="quote-collection mt-8 lg:grid lg:grid-cols-[minmax(0,1fr)_19rem] lg:gap-12 xl:grid-cols-[minmax(0,1fr)_21rem] xl:gap-16">
        <article aria-labelledby="collection-title" className="min-w-0">
          <header>
            {topic && (
              <Link
                to={`${routes.quotes}?topic=${encodeURIComponent(topic.slug)}`}
                className="text-sm font-semibold tracking-[0.14em] text-sage-700 uppercase hover:underline hover:underline-offset-4"
              >
                {topic.name} quotes
              </Link>
            )}
            <h1
              id="collection-title"
              className="mt-4 text-4xl leading-[1.1] font-medium text-balance break-words sm:text-5xl lg:text-[3.25rem]"
            >
              {collection.title}
            </h1>
            {(collection.subtitle || collection.excerpt) && (
              <p className="mt-5 font-serif text-xl text-muted italic sm:text-2xl">
                {collection.subtitle || collection.excerpt}
              </p>
            )}
            <Byline article={collection} />
          </header>

          {collection.image?.src && <CollectionImage image={collection.image} />}

          <div className="mt-10 max-w-[46rem] sm:mt-12">
            <MobileContents toc={toc} className="mb-10" />
            {/* Article blocks plus the read-only lesson blocks (key points, examples,
                reflections, further reading); exercises show their prompt only. */}
            <LessonBody blocks={blocks} articleProps={{ variant: "quotes", pinPage }} />

            <footer className="mt-14 space-y-8 border-t border-charcoal/10 pt-8">
              {collection.tags?.length > 0 && (
                <ul aria-label="Tags" className="flex flex-wrap gap-2">
                  {collection.tags.map((tag) => (
                    <li key={tag}>
                      <Badge tone="outline">{tag}</Badge>
                    </li>
                  ))}
                </ul>
              )}
              <ShareLinks
                title={collection.title}
                path={path}
                canonicalUrl={collection.canonical_url}
                label="Share this collection"
              />
              <AuthorBox author={collection.author} profile={collection.author_profile} />
            </footer>
          </div>

          <ArticleNewsletterCta sidebarHasForm className="mt-14 max-w-[46rem]" />

          {hasRelated && (
            <div className="mt-16 max-w-[46rem] space-y-16">
              {otherCollections.length > 0 && (
                <section aria-labelledby="related-collections-heading">
                  <EditorialHeading
                    id="related-collections-heading"
                    title="More quote collections"
                    action={{ to: routes.quotes, label: "All collections" }}
                  />
                  <ArticleRows articles={otherCollections} className="mt-6" />
                </section>
              )}
              {relatedArticles.length > 0 && (
                <section aria-labelledby="related-articles-heading">
                  <EditorialHeading
                    id="related-articles-heading"
                    title="Related articles"
                    action={
                      topic
                        ? { to: routes.topic(topic.slug), label: `More on ${topic.name}` }
                        : null
                    }
                  />
                  <ArticleRows articles={relatedArticles} className="mt-6" />
                </section>
              )}
            </div>
          )}

          <div className="mt-14 max-w-[46rem]">
            <Link
              to={routes.quotes}
              className="inline-flex min-h-10 items-center gap-2 text-sm font-semibold text-sage-700 hover:underline hover:underline-offset-4"
            >
              <ArrowLeft aria-hidden className="size-4" />
              Back to all quote collections
            </Link>
          </div>
        </article>

        <ArticleSidebar
          sections={sidebar}
          formBelowArticle
          className="mt-16 border-t border-charcoal/10 pt-12 lg:mt-0 lg:border-t-0 lg:pt-0"
        />
      </div>
    </Container>
  );
}

/**
 * The collection's main image, prerendered at its final size (no layout shift):
 * - landscape photographs: the article pages' 16:10 frame (cover only when the photo is
 *   close to that shape, so nothing meaningful is cropped);
 * - portrait and square quote graphics: shown whole at their own aspect ratio, never
 *   cropped, at most about half the screen tall (and 34rem) so phones aren't filled by
 *   one image, centred in the column.
 */
function CollectionImage({ image }) {
  const ratio = ratioOf(image);
  if (!ratio || ratio >= 1.3) {
    return (
      <div className="relative mt-8 aspect-[16/10] overflow-hidden rounded-[var(--radius-card)] bg-beige">
        <ContentImage
          image={image}
          fill
          priority
          sizes="(min-width: 1280px) 860px, (min-width: 1024px) 62vw, 100vw"
          className={imageFit(image, 16 / 10)}
        />
      </div>
    );
  }
  const portrait = ratio < 0.95;
  return (
    <div
      className="relative mx-auto mt-8 overflow-hidden rounded-[var(--radius-card)] bg-beige"
      style={{
        aspectRatio: `${image.width} / ${image.height}`,
        width: `min(100%, calc(min(55svh, 34rem) * ${ratio.toFixed(4)}))`,
      }}
      data-orientation={portrait ? "portrait" : "square"}
    >
      <ContentImage
        image={image}
        fill
        priority
        sizes="(min-width: 640px) 544px, 100vw"
        className="object-contain"
      />
    </div>
  );
}

/** The collection's topics: its main topic, then its other topics (named from the topic list). */
function collectionTopics(collection, allTopics) {
  const bySlug = new Map((allTopics ?? []).map((t) => [t.slug, t]));
  const main = collection.topic ? [bySlug.get(collection.topic.slug) ?? collection.topic] : [];
  const others = (collection.secondary_topic_slugs ?? [])
    .filter((slug) => slug !== collection.topic?.slug)
    .map((slug) => bySlug.get(slug))
    .filter(Boolean);
  return [...main, ...others];
}

export function QuoteCollectionPage() {
  const { slug } = useParams();
  const { data, isLoading, isNotFound, isError, retry } = useQuoteCollection(slug);
  const { data: allTopics } = useTopics();
  // Not a collection: a CMS page published at this path (if any), otherwise a 404.
  if (isNotFound) return <CmsRoute />;
  if (isError)
    return (
      <Container className="py-20">
        <Seo title="Quote collection unavailable" path={routes.quote(slug)} noIndex />
        <ErrorState title="We couldn't load this collection" onRetry={retry} />
      </Container>
    );
  if (isLoading || !data) return <ArticleSkeleton />;
  const { collection } = data;
  const path = routes.quote(collection.slug);
  const crumbs = [
    { name: "Home", href: routes.home },
    { name: "Quotes", href: routes.quotes },
    { name: collection.title, href: path },
  ];
  return (
    <>
      <Seo
        title={collection.seo?.title ?? collection.title}
        description={collection.seo?.description ?? collection.excerpt}
        path={path}
        canonicalUrl={collection.canonical_url ?? undefined}
        noIndex={collection.seo?.no_index}
        image={collection.seo?.og_image ?? undefined}
        socialTitle={collection.seo?.og_title}
        socialDescription={collection.seo?.og_description}
        type="article"
        article={{
          publishedTime: collection.published_at,
          modifiedTime: collection.content_modified_at ?? undefined,
          section: collection.topic?.name,
          authors: [collection.author?.name].filter(Boolean),
          tags: collection.tags,
        }}
        jsonLd={[articleJsonLd(collection), breadcrumbJsonLd(crumbs)]}
      />
      <QuoteCollectionView
        collection={collection}
        relatedArticles={data.related_articles ?? []}
        relatedCollections={data.related_collections ?? []}
        resources={data.resources ?? []}
        topics={collectionTopics(collection, allTopics)}
      />
    </>
  );
}
