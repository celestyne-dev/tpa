import { Link } from "react-router";
import { ArticleMeta } from "@/components/articles/ArticleMeta";
import { ContentImage } from "@/components/ui/ContentImage";
import { routes } from "@/config/navigation";

/** The byline: author (linked to their page when they have one), dates and reading time. */
export function Byline({ article }) {
  const { author } = article;
  const portrait = article.author_profile?.image;
  return (
    <div className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-3 border-y border-charcoal/10 py-4">
      {portrait?.src && author.has_page && (
        <span className="relative block size-11 shrink-0 overflow-hidden rounded-full bg-beige">
          <ContentImage image={portrait} fill sizes="44px" className="object-cover" />
        </span>
      )}
      <div className="flex min-w-0 flex-col gap-1 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-4">
        <p className="text-sm font-medium text-charcoal">
          By{" "}
          {author.has_page ? (
            <Link
              to={routes.author(author.slug)}
              rel="author"
              className="underline-offset-4 hover:text-sage-700 hover:underline"
            >
              {author.name}
            </Link>
          ) : (
            author.name
          )}
        </p>
        <ArticleMeta
          publishedAt={article.published_at}
          updatedAt={article.content_modified_at}
          readingTimeMinutes={article.reading_time_minutes}
        />
      </div>
    </div>
  );
}
