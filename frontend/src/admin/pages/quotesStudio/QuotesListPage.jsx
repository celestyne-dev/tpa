import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Button, ButtonLink } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { DataTable } from "../../components/DataTable";
import { SelectField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { Pagination } from "../../components/Pagination";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import {
  label,
  RIGHTS_OPTIONS,
  STATUS_OPTIONS,
  TYPE_OPTIONS,
  VERIFICATION_OPTIONS,
} from "./labels";
import { QuotesStudioShell } from "./QuotesStudioShell";

const BULK = [
  ["submit", "Submit for review"],
  ["approve", "Approve"],
  ["publish", "Publish"],
  ["unpublish", "Unpublish"],
  ["feature", "Mark featured"],
  ["unfeature", "Remove featured"],
  ["daily_on", "Eligible for daily content"],
  ["daily_off", "Not eligible for daily content"],
  ["archive", "Archive"],
  ["restore", "Restore"],
];

/** All quotes (or affirmations): filters, search, bulk actions and pagination. */
export function QuotesListPage({ kind = "quotes" }) {
  const api = useAdminApi();
  const notify = useNotify();
  const [params, setParams] = useSearchParams();
  const filters = Object.fromEntries(
    [
      "q",
      "status",
      "content_type",
      "verification_status",
      "rights_status",
      "approval_status",
      "term_id",
      "page",
    ].map((k) => [k, params.get(k) || undefined]),
  );
  const list = useAdminQuery(
    () =>
      api.quotesStudio.list({
        ...filters,
        kind: kind === "affirmations" ? "affirmations" : undefined,
        page_size: 50,
      }),
    [params.toString(), kind],
  );
  const terms = useAdminQuery(() => api.quotesStudio.terms(), []);
  const [selected, setSelected] = useState([]);
  const [action, setAction] = useState("");
  const [result, setResult] = useState(null);
  const set = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next);
    setSelected([]);
  };
  const rows = list.data ?? [];
  const allSelected = rows.length > 0 && rows.every((r) => selected.includes(r.id));
  const runBulk = async () => {
    if (!action || !selected.length) return;
    try {
      const res = await api.quotesStudio.bulk({ action, ids: selected });
      setResult(res.data);
      notify(`${res.data.ok} updated${res.data.failed ? `, ${res.data.failed} not changed` : ""}.`);
      list.reload();
    } catch (err) {
      notify(err.message || "The bulk action failed.");
    }
  };
  const title = kind === "affirmations" ? "Affirmations" : "All quotes";
  if (list.error) return <ErrorState title="We couldn't load the quotes" onRetry={list.reload} />;
  const pagination = list.meta?.pagination;
  return (
    <QuotesStudioShell
      title={title}
      description={
        kind === "affirmations"
          ? "Affirmations are quote records of the type “Affirmation”: the same editor, review and publishing."
          : "Every quote record. Published quotes appear on the site; drafts stay private."
      }
      actions={
        <ButtonLink
          to={`/admin/quotes-studio/quotes/new${kind === "affirmations" ? "?type=affirmation" : ""}`}
        >
          {kind === "affirmations" ? "New affirmation" : "New quote"}
        </ButtonLink>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <TextField
          label="Search"
          type="search"
          defaultValue={filters.q ?? ""}
          onKeyDown={(e) => e.key === "Enter" && set("q", e.currentTarget.value.trim())}
          hint="Press Enter"
          className="lg:col-span-2"
        />
        <SelectField
          label="Status"
          value={filters.status ?? ""}
          onChange={(e) => set("status", e.target.value)}
          options={STATUS_OPTIONS}
        />
        {kind !== "affirmations" && (
          <SelectField
            label="Type"
            value={filters.content_type ?? ""}
            onChange={(e) => set("content_type", e.target.value)}
            options={[{ value: "", label: "All types" }, ...TYPE_OPTIONS]}
          />
        )}
        <SelectField
          label="Attribution"
          value={filters.verification_status ?? ""}
          onChange={(e) => set("verification_status", e.target.value)}
          options={[{ value: "", label: "Any" }, ...VERIFICATION_OPTIONS]}
        />
        <SelectField
          label="Rights"
          value={filters.rights_status ?? ""}
          onChange={(e) => set("rights_status", e.target.value)}
          options={[{ value: "", label: "Any" }, ...RIGHTS_OPTIONS]}
        />
        <SelectField
          label="Category or theme"
          value={filters.term_id ?? ""}
          onChange={(e) => set("term_id", e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...(terms.data ?? []).map((t) => ({
              value: String(t.id),
              label: `${t.name} (${t.kind_label})`,
            })),
          ]}
        />
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-2">
        <SelectField
          label={`With ${selected.length} selected`}
          value={action}
          onChange={(e) => setAction(e.target.value)}
          options={[
            { value: "", label: "Choose an action" },
            ...BULK.map(([value, text]) => ({ value, label: text })),
          ]}
        />
        <Button onClick={runBulk} disabled={!action || !selected.length}>
          Apply
        </Button>
        {selected.length > 0 && (
          <ButtonLink
            variant="secondary"
            to={`/admin/quotes-studio/images?quotes=${selected.join(",")}`}
          >
            Generate graphics
          </ButtonLink>
        )}
        {selected.length > 0 && (
          <a
            className="text-sm font-semibold text-sage-700 hover:underline"
            href={api.quotesStudio.exportUrl("quotes.csv", { ids: selected.join(",") })}
          >
            Export selected (CSV)
          </a>
        )}
      </div>
      {result?.failed > 0 && (
        <ul className="mt-3 rounded-lg bg-gold-100/60 p-3 text-sm">
          {result.results
            .filter((r) => !r.ok)
            .slice(0, 10)
            .map((r) => (
              <li key={r.id}>
                Quote {r.id}: {r.error}
              </li>
            ))}
        </ul>
      )}
      <div className="mt-4">
        <DataTable
          caption={title}
          loading={list.loading}
          rows={rows}
          empty={{
            title: "No quotes match",
            description: "Create one, or import a CSV / JSON file.",
            action: (
              <ButtonLink to="/admin/studio/import?kind=quote_library">Bulk import</ButtonLink>
            ),
          }}
          columns={[
            {
              key: "select",
              header: (
                <input
                  type="checkbox"
                  aria-label="Select all"
                  checked={allSelected}
                  onChange={() => setSelected(allSelected ? [] : rows.map((r) => r.id))}
                />
              ),
              render: (r) => (
                <input
                  type="checkbox"
                  aria-label={`Select “${r.text.slice(0, 40)}”`}
                  checked={selected.includes(r.id)}
                  onChange={() =>
                    setSelected((s) =>
                      s.includes(r.id) ? s.filter((x) => x !== r.id) : [...s, r.id],
                    )
                  }
                />
              ),
            },
            {
              key: "text",
              header: "Quote",
              render: (r) => (
                <Link
                  to={`/admin/quotes-studio/quotes/${r.id}`}
                  className="block max-w-xl hover:underline"
                >
                  <span className="line-clamp-2">“{r.text}”</span>
                  <span className="text-xs text-muted">
                    {r.attribution_line} · {r.type_label}
                  </span>
                </Link>
              ),
            },
            {
              key: "status",
              header: "Status",
              render: (r) => <StatusBadge status={r.status} label={r.status.replace("_", " ")} />,
            },
            {
              key: "review",
              header: "Review",
              render: (r) => (
                <span className="text-xs">
                  {r.approval_status.replace("_", " ")} ·{" "}
                  {label(VERIFICATION_OPTIONS, r.verification_status).split(" (")[0]}
                </span>
              ),
            },
            {
              key: "rights",
              header: "Rights",
              render: (r) => (
                <span className="text-xs">{label(RIGHTS_OPTIONS, r.rights_status)}</span>
              ),
            },
            {
              key: "updated",
              header: "Updated",
              render: (r) => (
                <span className="text-xs text-muted">{formatDateTime(r.updated_at)}</span>
              ),
            },
          ]}
        />
      </div>
      {pagination && pagination.total_pages > 1 && (
        <Pagination pagination={pagination} onPage={(n) => set("page", String(n))} />
      )}
    </QuotesStudioShell>
  );
}

export function AffirmationsListPage() {
  return <QuotesListPage kind="affirmations" />;
}
