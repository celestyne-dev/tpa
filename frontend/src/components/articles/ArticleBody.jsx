import { ArrowRight, CircleCheck, Info, Lightbulb, Play, TriangleAlert } from "lucide-react";
import { createContext, useContext, useMemo, useState } from "react";
import { Link } from "react-router";
import { QuoteActions } from "@/components/quotes/QuoteCard";
import { ContentImage, IMAGE_SIZES } from "@/components/ui/ContentImage";
import { imageFit, ratioOf } from "@/components/ui/imageFit";
import { routes } from "@/config/navigation";
import { siteConfig } from "@/config/site";
import { absoluteUrl, cn, formatDate, slugify } from "@/utils/format";
import { parseInline } from "@/utils/inlineLinks";

const calloutStyles = {
  info: { icon: Info, className: "border-sage-200 bg-sage-50" },
  tip: { icon: Lightbulb, className: "border-gold-300 bg-gold-100/60" },
  warning: { icon: TriangleAlert, className: "border-red-200 bg-red-50" },
  success: { icon: CircleCheck, className: "border-sage-300 bg-sage-100/70" },
};

/**
 * Body options for a quote collection: numbered quotes with their attribution, and a
 * "Save to Pinterest" link (an ordinary share link) under each image.
 */
const BodyOptionsContext = createContext({ quotes: false, pinPage: null });

// One quote in a collection (legacy line or quote record): a warm, bordered card with its
// number, the full wording (never clipped: no fixed heights) and its attribution.
const QUOTE_FRAME =
  "relative scroll-mt-28 rounded-2xl border py-4 pr-4 pl-14 sm:py-5 sm:pr-5 sm:pl-16";
const QUOTE_NUMBER =
  "absolute top-[1.15rem] left-4 font-serif text-2xl leading-none text-sage-700 tabular-nums sm:top-[1.4rem] sm:left-5";
const QUOTE_TEXT =
  "font-serif text-[1.3rem] leading-[1.6] text-charcoal break-words sm:text-[1.45rem]";
const QUOTE_ATTRIBUTION = "font-sans text-sm font-semibold text-sage-800 not-italic";

// A quote's attribution at the end of its line: "… — Marcus Aurelius".
const ATTRIBUTION = /\s[—–]\s*([^—–]{1,160})$/;

function QuoteItem({ text, block, number }) {
  const match = ATTRIBUTION.exec(text);
  return (
    <>
      <span aria-hidden className={QUOTE_NUMBER}>
        {number}
      </span>
      <span className={cn("block", QUOTE_TEXT)}>
        <InlineText text={match ? text.slice(0, match.index) : text} block={block} />
      </span>
      <span className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        {match ? (
          <span className={cn("min-w-0", QUOTE_ATTRIBUTION)}>
            — <InlineText text={match[1].trim()} block={block} />
          </span>
        ) : (
          <span />
        )}
        <span className="-mr-2">
          <CopyLine text={plainLine(text)} />
        </span>
      </span>
    </>
  );
}

/** Plain text of a list line (formatting marks and link targets removed). */
function plainLine(text) {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)/g, "$1");
}

function CopyLine({ text }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="inline-flex min-h-10 items-center gap-1 rounded-full px-3 align-middle font-sans text-sm font-medium text-muted hover:bg-sage-50 hover:text-sage-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sage-700"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          setCopied(false);
        }
      }}
    >
      {copied ? "Copied" : "Copy"}
      <span className="sr-only"> this quote</span>
    </button>
  );
}

/** Structured quotes (quote records) in a collection, numbered continuously. */
function StructuredQuotes({ block }) {
  const start = block.start ?? 1;
  return (
    <ol start={start} className="not-prose my-8 list-none space-y-4 p-0">
      {block.items.map((quote, i) => (
        <li
          key={quote.id}
          id={`quote-${start + i}`}
          data-quote="record"
          className={cn(
            QUOTE_FRAME,
            quote.highlight ? "border-gold-300 bg-gold-100/40" : "border-charcoal/10 bg-white/70",
          )}
        >
          <span aria-hidden className={QUOTE_NUMBER}>
            {start + i}
          </span>
          <blockquote className="m-0 border-0 p-0 not-italic">
            <p className={QUOTE_TEXT}>{quote.text}</p>
          </blockquote>
          {quote.attribution && (
            <p className={cn("mt-3", QUOTE_ATTRIBUTION)}>
              — {quote.attribution}
              {quote.source?.title && (
                <span className="font-normal text-muted">, {quote.source.title}</span>
              )}
            </p>
          )}
          <div className="mt-2 -ml-2 flex flex-wrap items-center gap-x-1 gap-y-1">
            <QuoteActions quote={quote} />
            {quote.path && (
              <Link
                to={quote.path}
                className="inline-flex min-h-10 items-center rounded-full px-3 text-sm font-medium text-sage-700 no-underline hover:bg-sage-50 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sage-700"
              >
                Quote page<span className="sr-only">: “{quote.text.slice(0, 60)}”</span>
              </Link>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

function pinterestHref(pinPage, image, description) {
  const media = absoluteUrl(image.src, siteConfig.url);
  return (
    "https://www.pinterest.com/pin/create/button/" +
    `?url=${encodeURIComponent(pinPage)}&media=${encodeURIComponent(media)}` +
    `&description=${encodeURIComponent(description || "")}`
  );
}

const isInternal = (href) => href?.startsWith("/");

/** Internal links use the router; external ones open normally with safe rel. */
// Paid links listed on a sponsored article's sponsorship (rel="sponsored"); others are organic.
const SponsoredLinksContext = createContext(null);

function SmartLink({ href, className, children }) {
  const sponsored = useContext(SponsoredLinksContext)?.has(href);
  if (isInternal(href) && !sponsored)
    return (
      <Link to={href} className={className}>
        {children}
      </Link>
    );
  return (
    <a
      href={href}
      className={className}
      rel={sponsored ? "sponsored noopener noreferrer" : "noopener noreferrer"}
    >
      {children}
    </a>
  );
}

/** Parsed inline parts (see parseInline) as React elements: never raw HTML. */
function InlineParts({ parts }) {
  return parts.map((part, i) => {
    if (part.strong)
      return (
        <strong key={i}>
          <InlineParts parts={part.strong} />
        </strong>
      );
    if (part.em)
      return (
        <em key={i}>
          <InlineParts parts={part.em} />
        </em>
      );
    if (!part.href) return part.text;
    const label = <InlineParts parts={part.children} />;
    if (part.href.toLowerCase().startsWith("mailto:"))
      return (
        <a key={i} href={part.href}>
          {label}
        </a>
      );
    return (
      <SmartLink key={i} href={part.href}>
        {label}
      </SmartLink>
    );
  });
}

/**
 * Text with inline [label](href) links (safe targets only) and **bold** / *italic*. Lesson
 * blocks (with a uid) stay exactly as written: the reader's highlights are stored against
 * that plain text.
 */
function InlineText({ text, block }) {
  if (block?.uid) return text;
  const parts = parseInline(text);
  if (parts.length === 1 && parts[0].text !== undefined) return text;
  return <InlineParts parts={parts} />;
}

/** An article's sources: titled links (and publisher/access date when given). */
function Sources({ block }) {
  const id = `sources-${block.uid ?? "list"}`;
  return (
    <section
      data-block-uid={block.uid}
      aria-labelledby={id}
      className="not-prose mt-12 border-t border-charcoal/10 pt-8"
    >
      <h2 id={id} className="font-serif text-2xl text-charcoal">
        {block.title || "Sources"}
      </h2>
      <ol className="mt-4 list-decimal space-y-2 pl-5 text-base text-charcoal">
        {(block.items ?? []).map((item, i) => (
          <li key={i}>
            <SmartLink
              href={item.url}
              className="text-sage-800 underline underline-offset-4 hover:text-sage-700"
            >
              {item.title}
            </SmartLink>
            {item.publisher && <span className="text-muted">, {item.publisher}</span>}
            {item.accessed && (
              <span className="text-muted">
                {" "}
                (accessed <time dateTime={item.accessed}>{formatDate(item.accessed)}</time>)
              </span>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

const alignClass = {
  center: "",
  wide: "lg:-mx-16",
  full: "lg:-mx-32 xl:-mx-48",
  left: "sm:float-left sm:mr-6 sm:mb-3 sm:w-1/2",
  right: "sm:float-right sm:ml-6 sm:mb-3 sm:w-1/2",
};

function Figure({ image, caption, align = "center", pinDescription }) {
  const { pinPage } = useContext(BodyOptionsContext);
  const credit = image.credit;
  const sizes =
    align === "full"
      ? IMAGE_SIZES.full
      : align === "wide"
        ? IMAGE_SIZES.wide
        : align === "left" || align === "right"
          ? "(min-width: 640px) 360px, 100vw"
          : IMAGE_SIZES.body;
  const text = caption || image.caption;
  return (
    <figure
      className={cn(
        "not-prose",
        alignClass[align],
        // Portrait graphics are shown whole at a readable size, never stretched to the column.
        (ratioOf(image) ?? 1.5) < 0.95 && "mx-auto max-w-[26rem]",
      )}
    >
      <ContentImage image={image} sizes={sizes} className="h-auto w-full rounded-2xl" />
      {(text || credit) && (
        <figcaption className="mt-2 text-sm text-muted">
          {text}
          {credit && <span className="ml-1 text-xs">({credit})</span>}
        </figcaption>
      )}
      {pinPage && image.src && (
        <a
          href={pinterestHref(pinPage, image, pinDescription || text || image.alt || image.title)}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-2 inline-flex min-h-11 items-center text-sm font-semibold text-sage-800 underline-offset-4 hover:underline"
        >
          Save to Pinterest
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      )}
    </figure>
  );
}

/** Privacy-friendly video: nothing loads from the provider until the reader asks for it. */
function VideoEmbed({ provider, videoId, title, caption }) {
  const [active, setActive] = useState(false);
  const src =
    provider === "youtube"
      ? `https://www.youtube-nocookie.com/embed/${videoId}?autoplay=1&rel=0`
      : `https://player.vimeo.com/video/${videoId}?autoplay=1&dnt=1`;
  return (
    <figure className="not-prose">
      <div className="relative aspect-video overflow-hidden rounded-2xl bg-charcoal">
        {active ? (
          <iframe
            src={src}
            title={title}
            className="absolute inset-0 h-full w-full"
            allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
            referrerPolicy="strict-origin-when-cross-origin"
            loading="lazy"
          />
        ) : (
          <button
            type="button"
            onClick={() => setActive(true)}
            className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-ivory"
          >
            <span className="grid size-16 place-items-center rounded-full bg-ivory/15 ring-2 ring-ivory/60">
              <Play aria-hidden className="size-7" />
            </span>
            <span className="px-6 text-center text-base font-medium">Play video: {title}</span>
            <span className="text-xs text-ivory/70">
              Loads from {provider === "youtube" ? "YouTube" : "Vimeo"}
            </span>
          </button>
        )}
      </div>
      {caption && <figcaption className="mt-2 text-sm text-muted">{caption}</figcaption>}
    </figure>
  );
}

/** Renders structured article blocks as semantic HTML (text only, no raw HTML injection). */
export function ArticleBody({ blocks, sponsoredLinks, variant = "article", pinPage = null }) {
  const paid = useMemo(() => new Set(sponsoredLinks ?? []), [sponsoredLinks]);
  const options = useMemo(() => ({ quotes: variant === "quotes", pinPage }), [variant, pinPage]);
  return (
    <SponsoredLinksContext.Provider value={paid}>
      <BodyOptionsContext.Provider value={options}>
        <ArticleBlocks blocks={blocks} />
      </BodyOptionsContext.Provider>
    </SponsoredLinksContext.Provider>
  );
}

function ArticleBlocks({ blocks }) {
  const { quotes } = useContext(BodyOptionsContext);
  return (
    <div className="prose-tpa flow-root">
      {blocks.map((block, index) => {
        switch (block.type) {
          case "paragraph":
            return (
              <p
                key={index}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
              >
                <InlineText text={block.text} block={block} />
              </p>
            );
          case "heading": {
            const Heading = block.level === 3 ? "h3" : "h2";
            return (
              <Heading
                key={index}
                id={block.anchorId ?? block.id ?? slugify(block.text)}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
              >
                {block.text}
              </Heading>
            );
          }
          case "quote_list":
            return <StructuredQuotes key={index} block={block} />;
          case "list": {
            const List = block.ordered ? "ol" : "ul";
            // In a quote collection, numbered lists are the quotes themselves.
            const quoteList = quotes && block.ordered;
            return (
              <List
                key={index}
                start={block.ordered && block.start > 1 ? block.start : undefined}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
                className={quoteList ? "quote-list list-none space-y-4 pl-0" : undefined}
              >
                {block.items.map((item, i) => (
                  <li
                    key={i}
                    data-quote={quoteList ? "line" : undefined}
                    className={
                      quoteList ? cn(QUOTE_FRAME, "border-charcoal/10 bg-white/70") : undefined
                    }
                  >
                    {quoteList ? (
                      <QuoteItem
                        text={item}
                        block={block}
                        number={(block.start > 1 ? block.start : 1) + i}
                      />
                    ) : (
                      <InlineText text={item} block={block} />
                    )}
                  </li>
                ))}
              </List>
            );
          }
          case "quote":
            return (
              <blockquote
                key={index}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
              >
                <p>{block.text}</p>
                {block.cite && (
                  <footer className="mt-3 font-sans text-base text-muted not-italic">
                    — {block.cite}
                  </footer>
                )}
              </blockquote>
            );
          case "pullquote":
            return (
              <figure
                key={index}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
                className="not-prose my-10 border-y-2 border-gold-300 py-8 text-center"
              >
                <blockquote className="font-serif text-3xl leading-snug text-charcoal italic">
                  “{block.text}”
                </blockquote>
                {block.cite && (
                  <figcaption className="mt-4 text-sm font-semibold tracking-wide text-sage-700 uppercase">
                    {block.cite}
                  </figcaption>
                )}
              </figure>
            );
          case "callout": {
            const style = calloutStyles[block.tone] ?? calloutStyles.info;
            const Icon = style.icon;
            return (
              <aside
                key={index}
                data-block-uid={block.uid}
                data-highlightable={block.uid ? "" : undefined}
                className={cn("flex gap-4 rounded-2xl border p-5 text-base", style.className)}
              >
                <Icon aria-hidden className="mt-1 size-5 shrink-0 text-charcoal" />
                <div>
                  {block.title && <p className="font-semibold text-charcoal">{block.title}</p>}
                  <p className={block.title ? "mt-1" : undefined}>
                    <InlineText text={block.text} block={block} />
                  </p>
                </div>
              </aside>
            );
          }
          case "divider":
            return (
              <hr
                key={index}
                data-block-uid={block.uid}
                className="mx-auto w-24 border-t-2 border-gold-300"
              />
            );
          case "image":
            return block.image ? (
              <Figure
                key={index}
                image={block.image}
                caption={block.caption}
                align={block.align}
                pinDescription={block.pin_description}
              />
            ) : null;
          case "gallery":
            return (
              <figure key={index} data-block-uid={block.uid} className="not-prose">
                <ul
                  className={cn(
                    "grid grid-cols-2 gap-3",
                    block.columns === 3 && "sm:grid-cols-3",
                    block.columns === 4 && "sm:grid-cols-4",
                  )}
                >
                  {(block.items ?? []).map((item, i) => (
                    <li key={i}>
                      <ContentImage
                        image={item.image}
                        sizes={IMAGE_SIZES.gallery}
                        className={cn(
                          "aspect-square w-full rounded-xl bg-beige",
                          imageFit(item.image, 1),
                        )}
                      />
                      {item.caption && <p className="mt-1 text-xs text-muted">{item.caption}</p>}
                    </li>
                  ))}
                </ul>
                {block.caption && (
                  <figcaption className="mt-2 text-sm text-muted">{block.caption}</figcaption>
                )}
              </figure>
            );
          case "video":
            return (
              <VideoEmbed
                key={index}
                provider={block.provider}
                videoId={block.video_id}
                title={block.title}
                caption={block.caption}
              />
            );
          case "button":
            return (
              <p
                key={index}
                data-block-uid={block.uid}
                className={cn("not-prose", block.align === "center" && "text-center")}
              >
                <SmartLink
                  href={block.href}
                  className={cn(
                    "inline-flex items-center gap-2 rounded-full px-6 py-3 text-base font-semibold no-underline",
                    block.style === "secondary"
                      ? "border border-charcoal/20 text-charcoal hover:border-sage-600"
                      : "bg-sage-700 text-ivory hover:bg-sage-800",
                  )}
                >
                  {block.label}
                  <ArrowRight aria-hidden className="size-4" />
                </SmartLink>
              </p>
            );
          case "cta":
            return (
              <aside
                key={index}
                data-block-uid={block.uid}
                className="not-prose rounded-[var(--radius-card)] bg-sage-800 p-8 text-ivory"
              >
                <p className="font-serif text-2xl">{block.title}</p>
                {block.text && <p className="mt-2 text-ivory/80">{block.text}</p>}
                <SmartLink
                  href={block.button_href}
                  className="mt-5 inline-flex items-center gap-2 rounded-full bg-gold-300 px-6 py-3 font-semibold text-charcoal no-underline hover:bg-gold-400"
                >
                  {block.button_label}
                  <ArrowRight aria-hidden className="size-4" />
                </SmartLink>
              </aside>
            );
          case "related":
            return (
              <aside
                key={index}
                data-block-uid={block.uid}
                className="not-prose rounded-2xl border border-charcoal/10 p-6"
              >
                <p className="text-sm font-semibold tracking-[0.14em] text-sage-700 uppercase">
                  {block.title || "Related reading"}
                </p>
                <ul className="mt-4 space-y-3">
                  {(block.articles ?? []).map((a) => (
                    <li key={a.slug} className="flex items-center gap-4">
                      <span className="relative block size-16 shrink-0 overflow-hidden rounded-lg bg-beige">
                        <ContentImage
                          image={a.image}
                          fill
                          sizes={IMAGE_SIZES.thumb}
                          className={imageFit(a.image, 1)}
                        />
                      </span>
                      <Link
                        to={routes.content(a)}
                        className="font-serif text-lg leading-snug text-charcoal no-underline hover:text-sage-700"
                      >
                        {a.title}
                      </Link>
                    </li>
                  ))}
                </ul>
              </aside>
            );
          case "resource":
            return (
              <aside
                key={index}
                data-block-uid={block.uid}
                className="not-prose flex flex-col gap-4 rounded-2xl border border-gold-300 bg-cream p-6 sm:flex-row sm:items-center"
              >
                {block.image && (
                  <span className="relative block aspect-[4/3] w-full shrink-0 overflow-hidden rounded-xl sm:w-32">
                    <ContentImage image={block.image} fill sizes="128px" className="object-cover" />
                  </span>
                )}
                <div className="flex-1">
                  <p className="font-serif text-xl text-charcoal">{block.title}</p>
                  {block.description && (
                    <p className="mt-1 text-base text-muted">{block.description}</p>
                  )}
                </div>
                <SmartLink
                  href={block.href}
                  className="inline-flex items-center gap-2 font-semibold text-sage-700 no-underline hover:underline"
                >
                  {block.label || "Learn more"}
                  <ArrowRight aria-hidden className="size-4" />
                </SmartLink>
              </aside>
            );
          case "table": {
            const [head, ...rows] = block.header_row ? block.rows : [null, ...block.rows];
            return (
              <div key={index} data-block-uid={block.uid} className="not-prose overflow-x-auto">
                <table className="w-full border-collapse text-left text-base">
                  {block.caption && (
                    <caption className="mb-2 text-left text-sm text-muted">{block.caption}</caption>
                  )}
                  {head && (
                    <thead>
                      <tr>
                        {head.map((cell, i) => (
                          <th
                            key={i}
                            scope="col"
                            className="border-b-2 border-sage-200 px-3 py-2 font-semibold"
                          >
                            {cell}
                          </th>
                        ))}
                      </tr>
                    </thead>
                  )}
                  <tbody>
                    {rows.map((row, r) => (
                      <tr key={r} className="border-b border-charcoal/10">
                        {row.map((cell, c) => (
                          <td key={c} className="px-3 py-2 align-top">
                            <InlineText text={cell} block={block} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          }
          case "sources":
            return <Sources key={index} block={block} />;
          default:
            return null;
        }
      })}
    </div>
  );
}
