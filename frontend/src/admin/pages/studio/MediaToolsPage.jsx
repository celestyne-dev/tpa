import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatBytes } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { SelectField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";

const FILTERS = [
  { value: "missing_alt", label: "Missing alt text" },
  { value: "unused", label: "Not used anywhere" },
  { value: "used", label: "In use" },
  { value: "", label: "All images" },
];
const FIELDS = [
  ["alt_text", "Alt text"],
  ["caption", "Caption"],
  ["credit", "Credit"],
];

/** Bulk media metadata, an unused-media report and a duplicate report. Nothing is deleted here. */
export function MediaToolsPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const [filter, setFilter] = useState("missing_alt");
  const list = useAdminQuery(
    () => api.media.list({ usage: filter || undefined, status: "active", page_size: 100 }),
    [filter],
  );
  const stats = useAdminQuery(() => api.media.stats(), []);
  const duplicates = useAdminQuery(() => api.imports.mediaDuplicates(), []);
  const [selected, setSelected] = useState({});
  const [changes, setChanges] = useState({ alt_text: "", caption: "", credit: "", category: "" });
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const rows = list.data ?? [];
  const ids = rows.filter((r) => selected[r.id]).map((r) => r.id);
  const filled = Object.fromEntries(Object.entries(changes).filter(([, v]) => v.trim() !== ""));
  const categories = stats.data?.categories ?? [];

  const apply = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.imports.bulkMedia(ids, filled);
      setResults(res.data);
      notify(`${res.data.updated} image(s) updated.`);
      list.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-8">
      <AdminPageHeader
        title="Media tools"
        description="Edit details for several images at once and review unused or duplicate files. Nothing is deleted or merged from this page."
      />

      <section className="space-y-4 rounded-2xl border border-charcoal/10 bg-white p-5">
        <h2 className="font-semibold">Bulk details</h2>
        <SelectField
          label="Show"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            setSelected({});
          }}
          options={FILTERS}
        />
        {list.error ? (
          <ErrorState error={list.error} />
        ) : (
          <ul className="grid max-h-96 gap-2 overflow-y-auto sm:grid-cols-2" aria-label="Images">
            {rows.map((r) => (
              <li key={r.id}>
                <label className="flex items-center gap-3 rounded-xl border border-charcoal/10 p-2">
                  <input
                    type="checkbox"
                    checked={!!selected[r.id]}
                    onChange={(e) => setSelected((s) => ({ ...s, [r.id]: e.target.checked }))}
                    aria-label={`Select ${r.title || r.filename}`}
                  />
                  {r.thumbnail_url && (
                    <img src={r.thumbnail_url} alt="" className="h-10 w-10 rounded object-cover" />
                  )}
                  <span className="truncate text-sm">{r.title || r.filename}</span>
                </label>
              </li>
            ))}
            {!list.loading && rows.length === 0 && (
              <li className="text-sm text-charcoal/60">No images match.</li>
            )}
          </ul>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.map(([field, label]) => (
            <TextField
              key={field}
              label={label}
              value={changes[field]}
              onChange={(e) => setChanges((c) => ({ ...c, [field]: e.target.value }))}
              hint="Leave empty to keep each image's current value."
            />
          ))}
          {categories.length > 0 && (
            <SelectField
              label="Category"
              value={changes.category}
              onChange={(e) => setChanges((c) => ({ ...c, category: e.target.value }))}
              options={[
                { value: "", label: "Keep current" },
                ...categories.map((c) => ({ value: c.key, label: c.label })),
              ]}
            />
          )}
        </div>
        {error && <ErrorState error={error} />}
        <Button
          onClick={apply}
          disabled={busy || ids.length === 0 || Object.keys(filled).length === 0}
        >
          Apply to {ids.length} image(s)
        </Button>
        {results && (
          <ul aria-label="Results" className="space-y-1 text-sm">
            {results.items.map((r) => (
              <li key={r.id} className={r.ok ? "text-emerald-700" : "text-red-700"}>
                {r.ok ? `Updated: ${r.title}` : `#${r.id}: ${r.message}`}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3 rounded-2xl border border-charcoal/10 bg-white p-5">
        <h2 className="font-semibold">Possible duplicates</h2>
        {duplicates.error && <ErrorState error={duplicates.error} />}
        {duplicates.data && (
          <>
            <p className="text-sm text-charcoal/70">
              {duplicates.data.unused_active} active image(s) are not used anywhere.{" "}
              <Link className="underline" to="/admin/media?usage=unused">
                Review unused images
              </Link>
            </p>
            {duplicates.data.groups.length === 0 ? (
              <p className="text-sm">No duplicates found.</p>
            ) : (
              <ul className="space-y-3" aria-label="Duplicate groups">
                {duplicates.data.groups.map((g) => (
                  <li key={g.items.map((i) => i.id).join("-")} className="text-sm">
                    <p className="font-medium">{g.reason}</p>
                    <ul className="ml-4 list-disc">
                      {g.items.map((i) => (
                        <li key={i.id}>
                          {i.title} · {i.status} · used {i.usage_count}×
                          {i.size_bytes ? ` · ${formatBytes(i.size_bytes)}` : ""}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>
    </div>
  );
}
