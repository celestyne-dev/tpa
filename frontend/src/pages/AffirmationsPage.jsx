import { Link } from "react-router";
import { HubSections, QuoteSearch } from "@/components/quotes/QuoteHub";
import { Seo } from "@/components/seo/Seo";
import { EditorialHeading } from "@/components/ui/EditorialHeading";
import { PageHeader } from "@/components/ui/PageHeader";
import { Section } from "@/components/ui/Section";
import { routes } from "@/config/navigation";
import { useQuoteData } from "@/hooks/useContent";
import { quoteKeys } from "@/store/slices/quoteLibrarySlice";

const DESCRIPTION =
  "Short, kind affirmations for mornings, work and evenings, from Think Positive Always. For reflection and encouragement; not a substitute for professional support.";

/** /affirmations: the affirmation hub (configurable sections, like /quotes). */
export function AffirmationsPage() {
  const hub = useQuoteData(quoteKeys.home("affirmations"));
  const hero = hub.data?.hero;
  const hasAny = hub.data?.sections?.some((s) => s.items || s.terms || s.item);
  return (
    <>
      <Seo
        title="Daily Affirmations"
        description={DESCRIPTION}
        path={routes.affirmations}
        noIndex={hub.data ? !hasAny : false}
      />
      <PageHeader
        eyebrow={hero?.eyebrow || "Gentle words for every day"}
        title={hero?.title || "Affirmations"}
        size="wide"
        description={hero?.text || DESCRIPTION}
        breadcrumbs={[
          { name: "Home", href: routes.home },
          { name: "Affirmations", href: routes.affirmations },
        ]}
      >
        <QuoteSearch target={routes.quotes} placeholder="Search affirmations and quotes" />
      </PageHeader>
      <HubSections
        data={hub.data}
        page="affirmations"
        renderSaved={(section) => (
          <Section spacing="sm" size="wide">
            <EditorialHeading title={section.title} size="sm" />
            <p className="mt-4 text-sm text-muted">
              Tap the bookmark on any affirmation to keep it.{" "}
              <Link to={routes.savedQuotes} className="font-semibold text-sage-700 hover:underline">
                See your saved affirmations
              </Link>
            </p>
          </Section>
        )}
      />
      {hub.data && !hasAny && (
        <Section spacing="sm" size="wide">
          <p className="text-muted">
            Our first affirmations are on the way. In the meantime, explore our{" "}
            <Link className="font-semibold text-sage-700 hover:underline" to={routes.quotes}>
              quotes
            </Link>
            .
          </p>
        </Section>
      )}
      <Section tone="cream" spacing="sm" size="wide">
        <p className="max-w-3xl text-sm text-muted">
          Affirmations are words for reflection and encouragement. They don't diagnose, treat or
          replace professional support; if you're struggling, please reach out to someone you trust
          or a qualified professional.
        </p>
      </Section>
    </>
  );
}
