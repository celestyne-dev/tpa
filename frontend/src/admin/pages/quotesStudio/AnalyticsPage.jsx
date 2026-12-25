import { useState } from "react";
import { Link } from "react-router";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { SelectField } from "../../components/Fields";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const LABELS = {
  copy: "Quote copies",
  share: "Share menu opened",
  share_whatsapp: "WhatsApp share clicks",
  share_pinterest: "Pinterest share clicks",
  share_native: "Device share clicks",
  share_link: "Link copies",
  download: "Image downloads",
  save: "Saves",
  daily_view: "Daily item shown",
  resource_click: "Resource clicks",
  permalink_view: "Quote page views",
};

export function QuoteAnalyticsPage() {
  const api = useAdminApi();
  const [days, setDays] = useState(30);
  const report = useAdminQuery(() => api.quotesStudio.analytics(days), [days]);
  if (report.error)
    return <ErrorState title="We couldn't load quote analytics" onRetry={report.reload} />;
  const r = report.data;
  return (
    <QuotesStudioShell
      title="Quote analytics"
      description="Anonymous daily totals from the site's own privacy-friendly analytics. No individual visitor is tracked."
    >
      <SelectField
        label="Period"
        value={String(days)}
        onChange={(e) => setDays(Number(e.target.value))}
        options={[7, 30, 90, 365].map((d) => ({ value: String(d), label: `Last ${d} days` }))}
        className="max-w-xs"
      />
      {!r ? (
        <p role="status" className="mt-4 text-muted">
          Loading…
        </p>
      ) : (
        <>
          <ul className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {Object.entries(r.totals).map(([k, v]) => (
              <li key={k} className="rounded-xl border border-charcoal/10 bg-white p-3">
                <p className="text-2xl font-semibold tabular-nums">{v}</p>
                <p className="text-xs text-muted">{LABELS[k] ?? k}</p>
              </li>
            ))}
            <li className="rounded-xl border border-charcoal/10 bg-white p-3">
              <p className="text-2xl font-semibold tabular-nums">{r.landing_views}</p>
              <p className="text-xs text-muted">/quotes page views</p>
            </li>
            <li className="rounded-xl border border-charcoal/10 bg-white p-3">
              <p className="text-2xl font-semibold tabular-nums">{r.saved_quotes_total}</p>
              <p className="text-xs text-muted">Quotes saved in accounts (all time)</p>
            </li>
            <li className="rounded-xl border border-charcoal/10 bg-white p-3">
              <p className="text-2xl font-semibold tabular-nums">{r.affirmation_interactions}</p>
              <p className="text-xs text-muted">Affirmation interactions</p>
            </li>
            <li className="rounded-xl border border-charcoal/10 bg-white p-3">
              <p className="text-2xl font-semibold tabular-nums">{r.image_generation.images}</p>
              <p className="text-xs text-muted">
                Graphics generated ({r.image_generation.jobs} jobs)
              </p>
            </li>
          </ul>
          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Most interacted-with quotes</h2>
              <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
                {r.top_quotes.map((q) => (
                  <li key={q.id}>
                    <Link className="hover:underline" to={`/admin/quotes-studio/quotes/${q.id}`}>
                      “{q.text}”
                    </Link>{" "}
                    <span className="text-muted">· {q.total}</span>
                  </li>
                ))}
                {!r.top_quotes.length && (
                  <li className="list-none text-muted">No interactions recorded yet.</li>
                )}
              </ol>
            </section>
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Collection page views</h2>
              <ol className="mt-3 space-y-1 text-sm">
                {r.collection_views.map((c) => (
                  <li key={c.path} className="flex justify-between gap-2">
                    <span className="truncate">{c.path}</span>
                    <span className="tabular-nums">{c.views}</span>
                  </li>
                ))}
                {!r.collection_views.length && (
                  <li className="text-muted">No views recorded yet.</li>
                )}
              </ol>
            </section>
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Popular categories</h2>
              <ol className="mt-3 space-y-1 text-sm">
                {r.categories.map((c) => (
                  <li key={c.name} className="flex justify-between">
                    <span>{c.name}</span>
                    <span className="tabular-nums">{c.interactions}</span>
                  </li>
                ))}
                {!r.categories.length && <li className="text-muted">No data yet.</li>}
              </ol>
            </section>
            <section className="rounded-xl border border-charcoal/10 bg-white p-4">
              <h2 className="font-semibold">Imports</h2>
              <ul className="mt-3 space-y-1 text-sm">
                {r.imports.map((i) => (
                  <li key={`${i.kind}-${i.status}`}>
                    {i.kind} · {i.status}: {i.count}
                  </li>
                ))}
                {!r.imports.length && <li className="text-muted">No imports in this period.</li>}
              </ul>
            </section>
          </div>
          <ul className="mt-6 list-disc pl-5 text-xs text-muted">
            {r.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </QuotesStudioShell>
  );
}
