import { useState } from "react";
import { Link } from "react-router";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { DataTable } from "../../components/DataTable";
import { Pagination } from "../../components/Pagination";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";

function toPagination(data, page) {
  const totalPages = Math.max(1, Math.ceil((data.total ?? 0) / (data.page_size || 25)));
  return {
    page,
    total: data.total ?? 0,
    total_pages: totalPages,
    has_prev: page > 1,
    has_next: page < totalPages,
  };
}

const KIND_LABELS = {
  article: "Articles",
  programme: "Programme",
  product: "Product",
  quotes: "Quotes",
  newsletter: "Newsletter",
  page: "Page",
  learning_path: "Learning path",
  quote_library: "Quote library",
  daily_schedule: "Daily schedule",
};

/** Every import: what was previewed, saved, cancelled or undone, and by whom. */
export function ImportHistoryPage() {
  const api = useAdminApi();
  const [page, setPage] = useState(1);
  const list = useAdminQuery(() => api.imports.list({ page }), [page]);
  const data = list.data ?? { items: [], total: 0, page_size: 25 };
  if (list.error)
    return <ErrorState title="We couldn't load the import history" onRetry={list.reload} />;
  return (
    <>
      <AdminPageHeader
        title="Import history"
        description="Open an import to see its preview, the drafts it created, or to undo it."
        breadcrumbs={[
          { label: "Publishing Studio", to: "/admin/studio" },
          { label: "Import history" },
        ]}
      />
      <DataTable
        caption="Imports"
        loading={list.loading}
        rows={data.items}
        empty={{ title: "No imports yet", description: "Imports you preview or save appear here." }}
        columns={[
          {
            key: "file",
            header: "Package",
            render: (job) => (
              <Link
                to={`/admin/studio/import?kind=${job.kind}&id=${job.id}`}
                className="font-medium text-sage-800 underline"
              >
                #{job.id} {job.source_name}
              </Link>
            ),
          },
          { key: "kind", header: "Type", render: (job) => KIND_LABELS[job.kind] ?? job.kind },
          {
            key: "status",
            header: "Status",
            render: (job) => <StatusBadge status={job.expired ? "expired" : job.status} />,
          },
          {
            key: "items",
            header: "Items",
            render: (job) =>
              job.status === "committed"
                ? `${job.records.filter((r) => r.type !== "media").length} created`
                : `${job.counts?.items ?? 0} in package`,
          },
          { key: "by", header: "By", render: (job) => job.created_by ?? "—" },
          { key: "when", header: "When", render: (job) => formatDateTime(job.created_at) },
        ]}
      />
      <Pagination pagination={toPagination(data, page)} onPage={setPage} />
    </>
  );
}
