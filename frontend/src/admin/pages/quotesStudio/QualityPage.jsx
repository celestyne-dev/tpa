import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const ORDER = [
  "unverified",
  "missing_rights",
  "missing_attribution",
  "missing_source",
  "duplicates",
  "near_duplicates",
  "duplicate_images",
  "invalid_source_links",
  "missing_alt",
  "missing_categories",
  "awaiting_review",
  "unpublished",
];
const tone = {
  blocking: "border-red-200 bg-red-50/60",
  warning: "border-gold-300 bg-gold-100/40",
  info: "border-charcoal/10 bg-white",
};

const QuoteLine = ({ q }) => (
  <li>
    <Link className="hover:underline" to={`/admin/quotes-studio/quotes/${q.id}`}>
      “{q.text}”
    </Link>{" "}
    <span className="text-muted">
      — {q.attribution_line} ({q.status})
    </span>
  </li>
);

export function QuoteQualityPage() {
  const api = useAdminApi();
  const report = useAdminQuery(() => api.quotesStudio.quality(), []);
  const [links, setLinks] = useState(null);
  if (report.error)
    return <ErrorState title="We couldn't build the report" onRetry={report.reload} />;
  const checks = report.data?.checks;
  return (
    <QuotesStudioShell
      title="Editorial quality"
      description="Everything that needs an editor's attention before or after publishing. Near-duplicates are suggestions only: nothing is merged or deleted."
    >
      {!checks ? (
        <p role="status" className="text-muted">
          Building the report…
        </p>
      ) : (
        <div className="grid gap-4">
          <section className="rounded-xl border border-charcoal/10 bg-white p-4">
            <h2 className="font-semibold">Source links</h2>
            <p className="mt-1 text-sm text-muted">
              Checks up to 25 source addresses now (public web addresses only; nothing is stored).
            </p>
            <Button
              className="mt-3"
              size="sm"
              variant="secondary"
              onClick={async () => setLinks((await api.quotesStudio.checkLinks()).data)}
            >
              Check source links
            </Button>
            {links && (
              <ul className="mt-3 text-sm">
                {links.map((l) => (
                  <li key={l.id} className={l.ok ? "" : "text-red-700"}>
                    <Link className="hover:underline" to={`/admin/quotes-studio/quotes/${l.id}`}>
                      Quote {l.id}
                    </Link>
                    : {l.url} · {l.ok ? "OK" : `problem (${l.status})`}
                  </li>
                ))}
                {!links.length && <li className="text-muted">No source links to check.</li>}
              </ul>
            )}
          </section>
          {ORDER.filter((k) => checks[k]).map((key) => {
            const c = checks[key];
            return (
              <details
                key={key}
                className={`rounded-xl border p-4 ${tone[c.severity]}`}
                open={c.count > 0 && c.severity === "blocking"}
              >
                <summary className="cursor-pointer font-semibold">
                  {c.label}: <span className="tabular-nums">{c.count}</span>
                  {c.scope && (
                    <span className="ml-2 text-xs font-normal text-muted">({c.scope})</span>
                  )}
                </summary>
                <ul className="mt-3 space-y-1 text-sm">
                  {c.items?.map((q) => (
                    <QuoteLine key={q.id} q={q} />
                  ))}
                  {c.groups?.map((g, i) => (
                    <li key={i} className="rounded bg-white/70 p-2">
                      {g.count} copies:
                      <ul className="mt-1 pl-4">
                        {g.quotes.map((q) => (
                          <QuoteLine key={q.id} q={q} />
                        ))}
                      </ul>
                    </li>
                  ))}
                  {c.pairs?.map((p, i) => (
                    <li key={i} className="rounded bg-white/70 p-2">
                      <ul className="pl-4">
                        {p.quotes.map((q) => (
                          <QuoteLine key={q.id} q={q} />
                        ))}
                      </ul>
                    </li>
                  ))}
                  {c.count === 0 && <li className="text-muted">Nothing to do.</li>}
                </ul>
              </details>
            );
          })}
        </div>
      )}
    </QuotesStudioShell>
  );
}
