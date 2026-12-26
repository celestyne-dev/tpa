import { Link } from "react-router";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { DataTable } from "../../components/DataTable";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

/** Who is quoted, how often, how much is verified, and spelling variants to tidy up. */
export function QuoteAuthorsPage() {
  const api = useAdminApi();
  const list = useAdminQuery(() => api.quotesStudio.authors(), []);
  if (list.error) return <ErrorState title="We couldn't load authors" onRetry={list.reload} />;
  return (
    <QuotesStudioShell
      title="Authors & sources"
      description="Attributions as recorded on quotes. Names are never invented: quotes without an author show “Author unknown”."
    >
      <DataTable
        caption="Authors"
        loading={list.loading}
        rows={list.data}
        rowKey={(r) => r.name}
        empty={{ title: "No named authors yet" }}
        columns={[
          {
            key: "name",
            header: "Author",
            render: (r) => (
              <Link
                className="hover:underline"
                to={`/admin/quotes-studio/quotes?q=${encodeURIComponent(r.name)}&status=all`}
              >
                {r.name}
                {r.inconsistent_spelling && (
                  <span className="ml-2 text-xs text-gold-700">
                    Spelling varies: {r.variants.join(" / ")}
                  </span>
                )}
              </Link>
            ),
          },
          { key: "total", header: "Quotes", render: (r) => r.total },
          { key: "verified", header: "Verified", render: (r) => r.verified },
          {
            key: "unverified",
            header: "Unverified",
            render: (r) =>
              r.unverified ? <span className="font-medium text-gold-700">{r.unverified}</span> : 0,
          },
          {
            key: "designations",
            header: "Recorded as",
            render: (r) => <span className="text-xs">{r.designations.join(", ")}</span>,
          },
          { key: "sources", header: "Sources", render: (r) => r.sources },
        ]}
      />
    </QuotesStudioShell>
  );
}
