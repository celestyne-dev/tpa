import { Link } from "react-router";
import { ContentImage } from "@/components/ui/ContentImage";
import { imageFit } from "@/components/ui/imageFit";
import { useQuoteData } from "@/hooks/useContent";
import { quoteKeys } from "@/store/slices/quoteLibrarySlice";
import { QuoteActions } from "./QuoteCard";

/** A sidebar block heading, matching the article sidebar (small serif on a rule). */
function BlockHeading({ id, children }) {
  return (
    <h2 id={id} className="border-b border-charcoal/10 pb-3 text-xl font-medium text-balance">
      {children}
    </h2>
  );
}

/**
 * Quote (or Affirmation) of the Day in the collection sidebar, from the public daily
 * endpoint (published, approved quotes only). While it loads, its space is reserved so
 * the sections below don't jump; when there is nothing to show, the block is left out.
 */
export function CollectionDailyQuote() {
  const daily = useQuoteData(quoteKeys.daily());
  const item = daily.data?.quote ?? daily.data?.affirmation;
  if (daily.isLoading && !item)
    return <div aria-hidden data-sidebar-section="daily" className="min-h-48" />;
  if (!item) return null;
  const label = daily.data.quote ? "Quote of the Day" : "Affirmation of the Day";
  return (
    <section aria-labelledby="collection-daily-heading" data-sidebar-section="daily">
      <BlockHeading id="collection-daily-heading">{label}</BlockHeading>
      <figure className="mt-4 rounded-2xl border border-charcoal/10 bg-white/70 p-5">
        <blockquote className="m-0">
          <p className="font-serif text-xl leading-snug break-words text-charcoal">
            <Link to={item.path} className="hover:text-sage-800 hover:underline">
              “{item.text}”
            </Link>
          </p>
        </blockquote>
        {item.attribution && (
          <figcaption className="mt-3 text-sm font-semibold text-sage-800">
            — {item.attribution}
          </figcaption>
        )}
        <QuoteActions quote={item} compact className="mt-2 -ml-2" />
      </figure>
    </section>
  );
}

/** Recommended next steps chosen for this collection (published items only). */
export function CollectionResources({ items }) {
  if (!items?.length) return null;
  return (
    <section aria-labelledby="collection-resources-heading" data-sidebar-section="resources">
      <BlockHeading id="collection-resources-heading">Helpful next steps</BlockHeading>
      <ul className="mt-4 divide-y divide-charcoal/10">
        {items.map((r) => (
          <li key={r.path} className="py-4 first:pt-0 last:pb-0">
            <Link to={r.path} className="group flex gap-4">
              {r.image?.src && (
                <span className="relative block aspect-square w-20 shrink-0 overflow-hidden rounded-xl bg-beige">
                  <ContentImage
                    image={r.image}
                    fill
                    sizes="80px"
                    className={imageFit(r.image, 1)}
                    loading="lazy"
                  />
                </span>
              )}
              <span className="min-w-0">
                <span className="block text-xs font-semibold tracking-[0.12em] text-sage-700 uppercase">
                  {r.label || r.type_label}
                </span>
                <span className="mt-1 block font-serif text-lg leading-snug break-words text-charcoal group-hover:text-sage-800 group-hover:underline">
                  {r.title}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
