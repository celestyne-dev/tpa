import { useId } from "react";
import { DailyCard, QuoteGrid } from "@/components/quotes/QuoteCard";
import { CtaButton, SectionHeader, SectionShell } from "./primitives";

const LABELS = { quote: "Quote of the Day", affirmation: "Affirmation of the Day" };

/** Today's Quote / Affirmation of the Day (resolved by the API; hidden when empty). */
export function DailyInspirationSection({ section }) {
  const { data, variant } = section;
  if (!data.items?.length) return null;
  return (
    <SectionShell
      section={section}
      label={data.heading || LABELS[data.items[0].kind]}
      width={variant === "banner" ? "wide" : "default"}
    >
      <div
        className={
          variant === "compact"
            ? "grid gap-4"
            : "grid gap-6 lg:grid-cols-[repeat(auto-fit,minmax(18rem,1fr))]"
        }
      >
        {data.items.map(({ kind, item }) => (
          <DailyCard
            key={kind}
            item={item}
            date={data.date}
            label={data.items.length === 1 && data.heading ? data.heading : LABELS[kind]}
            className={variant === "compact" ? "px-5 py-6 sm:px-6 sm:py-7" : undefined}
          />
        ))}
      </div>
      {data.cta?.label && (
        <div className="mt-6 text-center">
          <CtaButton cta={data.cta} />
        </div>
      )}
    </SectionShell>
  );
}

/** Individual quote cards from the library (hidden until there is a published quote). */
export function QuoteCardsSection({ section }) {
  const id = useId();
  const { data, variant } = section;
  if (!data.quotes?.length) return null;
  return (
    <SectionShell
      section={section}
      labelledBy={data.heading ? id : undefined}
      label="Quotes"
      width="wide"
    >
      <SectionHeader id={id} data={data} />
      <QuoteGrid
        quotes={data.quotes}
        layout={variant === "carousel" ? "carousel" : "grid"}
        className="mt-8"
      />
      {data.cta?.label && (
        <div className="mt-8 text-center">
          <CtaButton cta={data.cta} />
        </div>
      )}
    </SectionShell>
  );
}
