import { Bookmark, BookmarkCheck, Check, Copy, Download, Link2, Share2 } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";
import { useQuoteEvent } from "@/analytics/quoteEvents";
import { ContentImage } from "@/components/ui/ContentImage";
import { siteConfig } from "@/config/site";
import { absoluteUrl, cn } from "@/utils/format";
import { menuPlacement } from "./quoteMenu";
import { useSavedQuotes } from "./savedQuotes";

const lightButton =
  "inline-flex size-10 items-center justify-center rounded-full text-charcoal/70 transition-colors hover:bg-sage-50 hover:text-sage-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sage-700";

/** The text people copy: the exact quote and its attribution (never altered). */
export function quoteText(quote) {
  const attribution =
    quote.attribution && quote.attribution !== "Author unknown" ? ` — ${quote.attribution}` : "";
  return `“${quote.text}”${attribution}`;
}

function shareUrl(quote) {
  return absoluteUrl(quote.path, siteConfig.url);
}

/**
 * Copy, share (device share sheet, WhatsApp, Pinterest, copy link), save and — only when
 * the rights allow it — download. No sign-in to read, copy or share; saving to the
 * account needs one (otherwise favourites stay in this browser).
 */
const darkButton =
  "inline-flex size-10 items-center justify-center rounded-full text-ivory/90 transition-colors hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ivory";

export function QuoteActions({ quote, collection, className, compact = false, tone = "light" }) {
  const iconButton = tone === "dark" ? darkButton : lightButton;
  const track = useQuoteEvent();
  const { isSaved, toggle } = useSavedQuotes();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(false);
  // Where the share menu opens, so it always stays on screen (decided when it opens).
  const [place, setPlace] = useState({ x: "center", y: "above" });
  const shareButton = useRef(null);
  const menuId = useId();
  const timer = useRef(null);
  const menuRef = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    const onClick = (e) => menuRef.current && !menuRef.current.contains(e.target) && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);
  const flash = (message) => {
    setStatus(message);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setStatus(""), 2500);
  };
  const meta = { quote: quote.slug, collection };
  const copyText = async (text, message, event) => {
    try {
      await navigator.clipboard.writeText(text);
      flash(message);
      track(event, meta);
    } catch {
      flash("Copying isn't available in this browser.");
    }
  };
  const url = shareUrl(quote);
  const text = quoteText(quote);
  const nativeShare = async () => {
    track("share_native", meta);
    try {
      await navigator.share({ text, url });
    } catch {
      /* the visitor closed the share sheet */
    }
  };
  const canNativeShare = typeof navigator !== "undefined" && typeof navigator.share === "function";
  const saved = isSaved(quote.id);
  const pinterest = quote.image?.src
    ? `https://www.pinterest.com/pin/create/button/?url=${encodeURIComponent(url)}&media=${encodeURIComponent(absoluteUrl(quote.image.src, siteConfig.url))}&description=${encodeURIComponent(text)}`
    : null;
  return (
    <div className={cn("flex items-center gap-0.5", className)}>
      <button
        type="button"
        className={iconButton}
        onClick={() => copyText(text, "Quote copied", "copy")}
        aria-label="Copy quote"
      >
        <Copy aria-hidden className="size-[18px]" />
      </button>
      <div className="relative" ref={menuRef}>
        <button
          type="button"
          className={iconButton}
          aria-label="Share quote"
          aria-haspopup="true"
          aria-expanded={open}
          aria-controls={menuId}
          ref={shareButton}
          onClick={() => {
            track("share", meta);
            if (!open) setPlace(menuPlacement(shareButton.current));
            setOpen((v) => !v);
          }}
        >
          <Share2 aria-hidden className="size-[18px]" />
        </button>
        {open && (
          <ul
            id={menuId}
            className={cn(
              "absolute z-20 m-0 w-52 list-none space-y-0 rounded-2xl border border-charcoal/10 bg-white p-1.5 text-sm text-charcoal shadow-lg [&_a]:text-charcoal [&_a]:no-underline",
              place.y === "above" ? "bottom-full mb-2" : "top-full mt-2",
              place.x === "start" && "left-0",
              place.x === "end" && "right-0",
              place.x === "center" && "left-1/2 -translate-x-1/2",
            )}
          >
            {canNativeShare && (
              <li>
                <button
                  type="button"
                  className="w-full rounded-xl px-3 py-2 text-left hover:bg-sage-50"
                  onClick={nativeShare}
                >
                  Share…
                </button>
              </li>
            )}
            <li>
              <a
                className="block rounded-xl px-3 py-2 hover:bg-sage-50"
                href={`https://wa.me/?text=${encodeURIComponent(`${text}\n${url}`)}`}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => track("share_whatsapp", meta)}
              >
                WhatsApp <span className="sr-only">(opens in a new tab)</span>
              </a>
            </li>
            {pinterest && quote.can_share_image && (
              <li>
                <a
                  className="block rounded-xl px-3 py-2 hover:bg-sage-50"
                  href={pinterest}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => track("share_pinterest", meta)}
                >
                  Pinterest <span className="sr-only">(opens in a new tab)</span>
                </a>
              </li>
            )}
            <li>
              <button
                type="button"
                className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left hover:bg-sage-50"
                onClick={() => {
                  copyText(url, "Link copied", "share_link");
                  setOpen(false);
                }}
              >
                <Link2 aria-hidden className="size-4" /> Copy link
              </button>
            </li>
          </ul>
        )}
      </div>
      <button
        type="button"
        className={iconButton}
        aria-pressed={saved}
        aria-label={saved ? "Remove from saved quotes" : "Save quote"}
        onClick={async () => flash((await toggle(quote.id)) ? "Saved" : "Removed from saved")}
      >
        {saved ? (
          <BookmarkCheck aria-hidden className="size-[18px] text-sage-700" />
        ) : (
          <Bookmark aria-hidden className="size-[18px]" />
        )}
      </button>
      {quote.download_url && !compact && (
        <a
          className={iconButton}
          href={quote.download_url}
          download
          aria-label="Download image"
          onClick={() => track("download", meta)}
        >
          <Download aria-hidden className="size-[18px]" />
        </a>
      )}
      <span
        role="status"
        aria-live="polite"
        className={cn("ml-1 text-xs", tone === "dark" ? "text-sage-100" : "text-sage-800")}
      >
        {status && (
          <span className="inline-flex items-center gap-1">
            <Check aria-hidden className="size-3.5" />
            {status}
          </span>
        )}
      </span>
    </div>
  );
}

/**
 * A quote card. The full text is always readable as HTML (long quotes are never cut);
 * an optional designed image sits above it with alt text that describes the design only,
 * so screen readers don't hear the quote twice.
 */
export function QuoteCard({
  quote,
  collection,
  variant = "card",
  showImage = true,
  headingLevel,
  className,
}) {
  const long = quote.text.length > 220;
  const Tag = headingLevel ? `h${headingLevel}` : "p";
  return (
    <figure
      className={cn(
        "group flex flex-col rounded-[var(--radius-card)] border border-charcoal/10 bg-white/80",
        variant === "feature" ? "bg-ivory p-7 sm:p-10" : "p-6",
        className,
      )}
    >
      {showImage && quote.image?.src && (
        <div className="-mx-2 -mt-2 mb-5 overflow-hidden rounded-xl bg-beige">
          <ContentImage
            image={quote.image}
            sizes="(min-width: 1024px) 380px, (min-width: 640px) 50vw, 100vw"
            className="h-auto w-full"
            loading="lazy"
          />
        </div>
      )}
      <blockquote className="flex-1">
        <Tag
          className={cn(
            "font-serif text-charcoal",
            variant === "feature"
              ? "text-2xl leading-snug sm:text-3xl"
              : long
                ? "text-lg leading-relaxed"
                : "text-xl leading-snug",
          )}
        >
          <Link to={quote.path} className="hover:text-sage-800 focus-visible:underline">
            “{quote.text}”
          </Link>
        </Tag>
      </blockquote>
      <figcaption className="mt-4 text-sm text-muted">
        <span className="font-medium text-charcoal/80">{quote.attribution}</span>
        {quote.source?.title && <span>, {quote.source.title}</span>}
      </figcaption>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-charcoal/10 pt-3">
        {quote.categories?.[0] ? (
          <Link
            to={quote.categories[0].path}
            className="text-xs font-semibold tracking-[0.12em] text-sage-700 uppercase hover:underline"
          >
            {quote.categories[0].name}
          </Link>
        ) : (
          <span />
        )}
        <QuoteActions quote={quote} collection={collection} />
      </div>
    </figure>
  );
}

export function QuoteGrid({ quotes, layout = "grid", collection, className }) {
  if (!quotes?.length) return null;
  if (layout === "carousel") {
    return (
      <ul
        className={cn(
          "-mx-5 flex snap-x snap-mandatory [scrollbar-width:thin] gap-4 overflow-x-auto px-5 pb-3",
          className,
        )}
      >
        {quotes.map((q) => (
          <li key={q.id} className="w-[82%] shrink-0 snap-start sm:w-[46%] lg:w-[31%]">
            <QuoteCard quote={q} collection={collection} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <ul className={cn("grid items-start gap-5 sm:grid-cols-2 lg:grid-cols-3", className)}>
      {quotes.map((q) => (
        <li key={q.id}>
          <QuoteCard quote={q} collection={collection} />
        </li>
      ))}
    </ul>
  );
}

export function TermChips({ terms, label, className }) {
  if (!terms?.length) return null;
  return (
    <nav aria-label={label} className={cn("-mx-5 sm:mx-0", className)}>
      <ul className="flex [scrollbar-width:none] gap-2 overflow-x-auto px-5 pb-1 sm:flex-wrap sm:overflow-visible sm:px-0">
        {terms.map((t) => (
          <li key={t.path} className="shrink-0">
            <Link
              to={t.path}
              className="inline-flex min-h-11 items-center gap-2 rounded-full border border-charcoal/15 bg-white/70 px-4 text-sm font-medium text-ink transition-colors hover:border-sage-600 hover:text-sage-800"
            >
              {t.name}
              {t.quote_count ? <span className="text-xs text-muted">{t.quote_count}</span> : null}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Quote / Affirmation of the Day. */
export function DailyCard({ item, label = "Quote of the Day", date, className }) {
  const track = useQuoteEvent();
  useEffect(() => {
    if (item) track("daily_view", { quote: item.slug });
  }, [item, track]);
  if (!item) return null;
  return (
    <section
      aria-label={label}
      className={cn(
        "rounded-[var(--radius-card)] bg-sage-800 px-6 py-8 text-ivory sm:px-10 sm:py-12",
        className,
      )}
    >
      <p className="text-xs font-semibold tracking-[0.18em] text-sage-100 uppercase">
        {label}
        {date && (
          <span className="ml-2 font-normal tracking-normal normal-case opacity-80">
            ·{" "}
            {new Date(`${date}T12:00:00`).toLocaleDateString("en-GB", {
              day: "numeric",
              month: "long",
              year: "numeric",
            })}
          </span>
        )}
      </p>
      <blockquote className="mt-4">
        <p className="max-w-3xl font-serif text-2xl leading-snug text-balance sm:text-4xl">
          <Link
            to={item.path}
            className="hover:underline hover:decoration-1 hover:underline-offset-4"
          >
            “{item.text}”
          </Link>
        </p>
      </blockquote>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-sage-100">{item.attribution}</p>
        <QuoteActions quote={item} tone="dark" />
      </div>
    </section>
  );
}
