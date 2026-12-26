import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";

const TYPE_LABEL = {
  article: "Article",
  quotes: "Quote collection",
  quote: "Quote",
  daily_quote: "Quote of the Day",
  daily_affirmation: "Affirmation of the Day",
  social_draft: "Social draft",
  course: "Course",
  page: "Page",
  newsletter: "Newsletter",
};
const WEEK = 7 * 24 * 3600 * 1000;

function dayKey(iso) {
  return new Date(iso).toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** Read-only publishing calendar: scheduled and recently published content by day. */
export function CalendarPage() {
  const api = useAdminApi();
  const [start, setStart] = useState(() => new Date(Date.now() - WEEK).toISOString());
  const query = useAdminQuery(() => api.imports.calendar({ from: start, days: 42 }), [start]);
  const items = query.data?.items ?? [];
  const days = [];
  for (const item of items) {
    const key = dayKey(item.at);
    if (days.at(-1)?.key !== key) days.push({ key, items: [] });
    days.at(-1).items.push(item);
  }
  const shift = (weeks) =>
    setStart((s) => new Date(new Date(s).getTime() + weeks * WEEK).toISOString());

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Publishing calendar"
        description="Scheduled and published articles, quote collections, courses, pages and newsletters. Change dates in each item's editor."
      />
      <div className="flex gap-2">
        <Button variant="secondary" onClick={() => shift(-6)}>
          Earlier
        </Button>
        <Button variant="secondary" onClick={() => shift(6)}>
          Later
        </Button>
      </div>
      {query.error && <ErrorState error={query.error} />}
      {!query.loading && !query.error && days.length === 0 && (
        <p className="text-sm text-charcoal/60">Nothing scheduled or published in this period.</p>
      )}
      <ol className="space-y-4" aria-label="Calendar">
        {days.map((day) => (
          <li key={day.key} className="rounded-2xl border border-charcoal/10 bg-white p-4">
            <h2 className="font-semibold">{day.key}</h2>
            <ul className="mt-2 space-y-1 text-sm">
              {day.items.map((item) => (
                <li key={`${item.type}-${item.id}`} className="flex items-center gap-2">
                  <span className="w-14 text-charcoal/60">
                    {new Date(item.at).toLocaleTimeString(undefined, {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                  <span className="w-24 text-charcoal/60">{TYPE_LABEL[item.type]}</span>
                  <Link className="underline" to={item.link}>
                    {item.title}
                  </Link>
                  <StatusBadge status={item.status} />
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}
