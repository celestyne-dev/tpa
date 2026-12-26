import { ChevronDown } from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "@/utils/format";
import { contentsIds } from "./collectionContents";

/** The fixed site header (h-20) plus breathing room: headings land below it. */
const HEADER_OFFSET = 112;

/**
 * The heading currently being read: the last one whose top has scrolled above the
 * reading line (just under the header). Uses one IntersectionObserver; no scroll handler.
 */
function useActiveHeading(ids) {
  const [active, setActive] = useState(null);
  const key = ids.join("|");
  useEffect(() => {
    if (typeof window === "undefined" || typeof IntersectionObserver !== "function") return;
    const targets = key
      .split("|")
      .filter(Boolean)
      .map((id) => document.getElementById(id))
      .filter(Boolean);
    if (!targets.length) return;
    const pick = () => {
      let current = null;
      for (const el of targets) {
        if (el.getBoundingClientRect().top - HEADER_OFFSET <= 8) current = el.id;
        else break;
      }
      setActive(current);
    };
    const observer = new IntersectionObserver(pick, {
      rootMargin: `-${HEADER_OFFSET}px 0px -55% 0px`,
      threshold: [0, 1],
    });
    targets.forEach((el) => observer.observe(el));
    const first = requestAnimationFrame(pick);
    return () => {
      cancelAnimationFrame(first);
      observer.disconnect();
    };
  }, [key]);
  return active;
}

function ContentsList({ toc, active, onNavigate, nested = false }) {
  return (
    <ol className={cn(nested ? "mt-1 space-y-0.5 border-l border-charcoal/10 pl-3" : "space-y-1")}>
      {toc.map((entry) => {
        const current = entry.id === active;
        return (
          <li key={entry.id}>
            <a
              href={`#${entry.id}`}
              onClick={onNavigate}
              aria-current={current ? "location" : undefined}
              className={cn(
                "block rounded-lg px-2 py-1.5 leading-snug break-words",
                "hover:bg-sage-50 hover:text-sage-800",
                "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-sage-700",
                nested ? "text-[0.9rem] text-muted" : "text-[0.95rem] text-charcoal",
                current && "bg-sage-50 font-semibold text-sage-800",
              )}
            >
              {entry.text}
            </a>
            {entry.children.length > 0 && (
              <ContentsList toc={entry.children} active={active} onNavigate={onNavigate} nested />
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** "In this collection" for the desktop sidebar (hidden on phones and tablets). */
export function SidebarContents({ toc }) {
  const active = useActiveHeading(contentsIds(toc));
  if (toc.length < 2) return null;
  return (
    <nav
      aria-labelledby="collection-contents-heading"
      data-sidebar-section="contents"
      className="hidden lg:block"
    >
      <h2
        id="collection-contents-heading"
        className="border-b border-charcoal/10 pb-3 text-xl font-medium text-balance"
      >
        In this collection
      </h2>
      <div className="mt-3">
        <ContentsList toc={toc} active={active} />
      </div>
    </nav>
  );
}

/**
 * The same contents as a compact, expandable menu on phones and tablets (where the
 * sidebar sits below the collection). Closed by default; choosing a section closes it.
 */
export function MobileContents({ toc, className }) {
  const [open, setOpen] = useState(false);
  if (toc.length < 2) return null;
  const count = toc.length;
  return (
    <nav aria-label="In this collection" className={cn("lg:hidden", className)}>
      <details
        open={open}
        onToggle={(e) => setOpen(e.currentTarget.open)}
        className="group rounded-2xl border border-charcoal/10 bg-ivory"
      >
        <summary
          className={cn(
            "flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 rounded-2xl px-4 py-3",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sage-700",
            "[&::-webkit-details-marker]:hidden",
          )}
        >
          <span>
            <span className="block text-sm font-semibold tracking-[0.12em] text-sage-700 uppercase">
              In this collection
            </span>
            <span className="text-sm text-muted">
              {count} section{count === 1 ? "" : "s"}
            </span>
          </span>
          <ChevronDown
            aria-hidden
            className="size-5 shrink-0 text-sage-700 transition-transform group-open:rotate-180"
          />
        </summary>
        <div className="max-h-[min(60vh,28rem)] overflow-y-auto border-t border-charcoal/10 px-2 py-3">
          <ContentsList toc={toc} onNavigate={() => setOpen(false)} />
        </div>
      </details>
    </nav>
  );
}
