import { Link } from "react-router";
import { ButtonLink } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const CARDS = [
  ["total", "Quote records", "/admin/quotes-studio/quotes?status=all"],
  ["published", "Published quotes", "/admin/quotes-studio/quotes?status=published"],
  ["drafts", "Drafts and in review", "/admin/quotes-studio/quotes?status=draft"],
  ["scheduled", "Scheduled", "/admin/quotes-studio/quotes?status=scheduled"],
  [
    "affirmations_published",
    "Published affirmations",
    "/admin/quotes-studio/affirmations?status=published",
  ],
  ["awaiting_attribution_review", "Awaiting attribution review", "/admin/quotes-studio/quality"],
  ["awaiting_approval", "Awaiting approval", "/admin/quotes-studio/quotes?approval_status=pending"],
  ["duplicate_groups", "Duplicate warnings", "/admin/quotes-studio/quality"],
];

export function QuotesStudioOverviewPage() {
  const api = useAdminApi();
  const q = useAdminQuery(() => api.quotesStudio.overview(), []);
  if (q.error) return <ErrorState title="We couldn't load Quotes Studio" onRetry={q.reload} />;
  const data = q.data;
  return (
    <QuotesStudioShell
      title="Quotes Studio"
      description="Quotes, affirmations, daily content and branded graphics in one place. All counts come from the records."
      actions={
        <>
          <ButtonLink to="/admin/quotes-studio/quotes/new">New quote</ButtonLink>
          <ButtonLink variant="secondary" to="/admin/studio/import?kind=quote_library">
            Bulk import
          </ButtonLink>
        </>
      }
    >
      {!data ? (
        <p role="status" className="text-muted">
          Loading…
        </p>
      ) : (
        <>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {CARDS.map(([key, text, to]) => (
              <li key={key}>
                <Link
                  to={to}
                  className="block rounded-xl border border-charcoal/10 bg-white p-4 hover:border-sage-600"
                >
                  <p className="text-3xl font-semibold tabular-nums">{data.counts[key]}</p>
                  <p className="mt-1 text-sm text-muted">{text}</p>
                </Link>
              </li>
            ))}
          </ul>
          <div className="mt-8 grid gap-6 lg:grid-cols-3">
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Upcoming daily content</h2>
              {data.upcoming_daily.length ? (
                <ul className="mt-3 space-y-2 text-sm">
                  {data.upcoming_daily.map((d) => (
                    <li key={`${d.kind}-${d.day}`}>
                      <span className="font-medium">{d.day}</span> ·{" "}
                      {d.kind === "affirmation" ? "Affirmation" : "Quote"}: “{d.text}”{" "}
                      {d.status !== "published" && <StatusBadge status={d.status} />}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-muted">
                  Nothing scheduled in the next two weeks ({data.counts.daily_eligible} quotes are
                  eligible for the automatic fallback).
                </p>
              )}
              <Link
                to="/admin/quotes-studio/daily"
                className="mt-3 inline-block text-sm font-semibold text-sage-700 hover:underline"
              >
                Plan daily content
              </Link>
            </section>
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Latest imports</h2>
              <ul className="mt-3 space-y-2 text-sm">
                {data.imports.map((j) => (
                  <li key={j.id} className="flex items-center justify-between gap-2">
                    <span className="truncate">{j.source_name}</span>{" "}
                    <StatusBadge status={j.status} />
                  </li>
                ))}
                {!data.imports.length && <li className="text-muted">No quote imports yet.</li>}
              </ul>
              <Link
                to="/admin/studio/import-history"
                className="mt-3 inline-block text-sm font-semibold text-sage-700 hover:underline"
              >
                Import history
              </Link>
            </section>
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Latest image jobs</h2>
              <ul className="mt-3 space-y-2 text-sm">
                {data.image_jobs.map((j) => (
                  <li key={j.id} className="flex items-center justify-between gap-2">
                    <Link
                      to={`/admin/quotes-studio/jobs?job=${j.id}`}
                      className="truncate hover:underline"
                    >
                      {j.template} · {j.done}/{j.total}
                    </Link>
                    <StatusBadge status={j.status} />
                  </li>
                ))}
                {!data.image_jobs.length && (
                  <li className="text-muted">No graphics generated yet.</li>
                )}
              </ul>
              <p className="mt-3 text-xs text-muted">
                {data.image_jobs[0] && `Last: ${formatDateTime(data.image_jobs[0].created_at)}`}
              </p>
            </section>
          </div>
          <section className="mt-8">
            <h2 className="font-semibold">Quick actions</h2>
            <div className="mt-3 flex flex-wrap gap-2">
              <ButtonLink variant="secondary" to="/admin/quotes-studio/quotes/new?type=affirmation">
                New affirmation
              </ButtonLink>
              <ButtonLink variant="secondary" to="/admin/quotes/new">
                New collection
              </ButtonLink>
              <ButtonLink variant="secondary" to="/admin/quotes-studio/images">
                Design a graphic
              </ButtonLink>
              <ButtonLink variant="secondary" to="/admin/studio/calendar">
                Publishing calendar
              </ButtonLink>
              <ButtonLink variant="secondary" to="/admin/media">
                Media Library
              </ButtonLink>
            </div>
          </section>
        </>
      )}
    </QuotesStudioShell>
  );
}
