import { Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ArticleGrid } from "@/components/articles/ArticleGrid";
import { NewsletterPromo } from "@/components/newsletter/NewsletterPromo";
import { ContentImage } from "@/components/ui/ContentImage";
import { imageFit } from "@/components/ui/imageFit";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { Section } from "@/components/ui/Section";
import { routes } from "@/config/navigation";
import { useContentApi } from "@/services/contentApiContext";
import { DailyCard, QuoteGrid, TermChips } from "./QuoteCard";

/** Quote search with privacy-friendly suggestions (nothing typed is stored). */
export function QuoteSearch({
  defaultValue = "",
  placeholder = "Search quotes, authors and themes",
  target = routes.quotes,
  className,
}) {
  const api = useContentApi();
  const navigate = useNavigate();
  const [value, setValue] = useState(defaultValue);
  const [suggestions, setSuggestions] = useState([]);
  const [active, setActive] = useState(-1);
  const listId = useId();
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  const onChange = (event) => {
    const next = event.target.value;
    setValue(next);
    setActive(-1);
    clearTimeout(timer.current);
    if (next.trim().length < 2) {
      setSuggestions([]);
      return;
    }
    timer.current = setTimeout(() => {
      api
        .quoteSuggest(next.trim())
        .then((res) => setSuggestions(res.data ?? []))
        .catch(() => setSuggestions([]));
    }, 200);
  };
  const go = (s) => {
    setSuggestions([]);
    if (s.path) navigate(s.path);
    else if (s.query?.author) navigate(`${target}?author=${encodeURIComponent(s.query.author)}`);
  };
  const submit = (event) => {
    event.preventDefault();
    if (active >= 0 && suggestions[active]) return go(suggestions[active]);
    setSuggestions([]);
    navigate(value.trim() ? `${target}?q=${encodeURIComponent(value.trim())}` : target);
  };
  const onKeyDown = (event) => {
    if (!suggestions.length) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((a) => (a + 1) % suggestions.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((a) => (a <= 0 ? suggestions.length - 1 : a - 1));
    } else if (event.key === "Escape") setSuggestions([]);
  };
  const label = {
    category: "Topic",
    emotion: "Feeling",
    affirmation: "Affirmations",
    author: "Author",
    collection: "Collection",
  };
  return (
    <form role="search" onSubmit={submit} className={className}>
      <div className="relative flex max-w-xl gap-2">
        <label htmlFor={`${listId}-input`} className="sr-only">
          Search quotes
        </label>
        <input
          id={`${listId}-input`}
          name="q"
          type="search"
          value={value}
          onChange={onChange}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-expanded={suggestions.length > 0}
          aria-controls={listId}
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          className="min-h-12 w-full rounded-full border border-charcoal/15 bg-white px-5 text-base"
        />
        <button
          type="submit"
          className="inline-flex min-h-12 min-w-12 items-center justify-center rounded-full bg-sage-700 px-4 text-white hover:bg-sage-800"
        >
          <Search aria-hidden className="size-4" />
          <span className="sr-only">Search</span>
        </button>
        {suggestions.length > 0 && (
          <ul
            id={listId}
            role="listbox"
            className="absolute top-full right-14 left-0 z-30 mt-2 rounded-2xl border border-charcoal/10 bg-white p-1.5 shadow-lg"
          >
            {suggestions.map((s, i) => (
              <li
                key={`${s.type}-${s.label}`}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-sm ${i === active ? "bg-sage-50" : "hover:bg-sage-50"}`}
                onMouseDown={(e) => {
                  e.preventDefault();
                  go(s);
                }}
              >
                <span>{s.label}</span>
                <span className="text-xs text-muted">{label[s.type]}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </form>
  );
}

function ResourceCards({ items }) {
  return (
    <ul className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((r) => (
        <li key={r.path}>
          <Link
            to={r.path}
            className="group flex h-full flex-col overflow-hidden rounded-[var(--radius-card)] border border-charcoal/10 bg-white/80 hover:border-sage-600"
          >
            {r.image?.src && (
              <div className="aspect-[16/10] overflow-hidden bg-beige">
                <ContentImage
                  image={r.image}
                  sizes="(min-width: 1024px) 380px, 100vw"
                  className={`size-full ${imageFit(r.image, 16 / 10)}`}
                  loading="lazy"
                />
              </div>
            )}
            <div className="flex flex-1 flex-col p-5">
              <p className="text-xs font-semibold tracking-[0.12em] text-sage-700 uppercase">
                {r.label || r.type_label}
              </p>
              <p className="mt-2 font-serif text-xl text-charcoal group-hover:text-sage-800">
                {r.title}
              </p>
              {r.excerpt && <p className="mt-2 line-clamp-3 text-sm text-muted">{r.excerpt}</p>}
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export { ResourceCards };

/**
 * The configurable sections of /quotes and /affirmations (Quotes Studio › Homepage).
 * The API only returns sections with something to show.
 */
export function HubSections({ data, page, renderSaved }) {
  if (!data) return null;
  const tones = ["ivory", "cream"];
  let n = 0;
  return data.sections.map((section) => {
    const id = `qs-${section.key}`;
    switch (section.key) {
      case "hero":
      case "search":
        return null; // rendered in the page header
      case "newsletter":
        return <NewsletterPromo key={id} className="bg-ivory py-12 sm:py-16" />;
      case "saved":
        return renderSaved ? <div key={id}>{renderSaved(section)}</div> : null;
      case "daily":
        return (
          <Section key={id} spacing="sm" size="wide">
            <DailyCard item={section.item} date={section.date} label={section.title} />
          </Section>
        );
      default: {
        const tone = tones[n++ % 2];
        const action =
          section.path && section.items?.length
            ? { to: section.path, label: "See all" }
            : section.key === "collections"
              ? { to: `${routes.quotes}#collections`, label: "All collections" }
              : null;
        return (
          <Section
            key={id}
            tone={tone}
            spacing="sm"
            size="wide"
            aria-labelledby={id}
            id={section.key === "collections" ? "collections" : undefined}
          >
            <EditorialHeading id={id} title={section.title} action={action} />
            {section.terms && (
              <TermChips terms={section.terms} label={section.title} className="mt-6" />
            )}
            {section.items && (
              <QuoteGrid quotes={section.items} layout={section.layout} className="mt-6" />
            )}
            {section.collections && <ArticleGrid articles={section.collections} className="mt-6" />}
            {section.resources && <ResourceCards items={section.resources} />}
            {page === "quotes" && section.key === "affirmations" && (
              <p className="mt-4 text-sm">
                <Link
                  to={routes.affirmations}
                  className="font-semibold text-sage-700 hover:underline"
                >
                  Explore all affirmations
                </Link>
              </p>
            )}
          </Section>
        );
      }
    }
  });
}
