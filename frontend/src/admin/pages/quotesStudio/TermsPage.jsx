import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, TextAreaField, TextField } from "../../components/Fields";
import { fieldError } from "../../components/fieldError";
import { ImageChooser } from "../../components/media/ImageChooser";
import { Modal } from "../../components/Modal";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { TERM_KINDS } from "./labels";
import { QuotesStudioShell } from "./QuotesStudioShell";

function TermForm({ term, kind, onClose, onSaved }) {
  const api = useAdminApi();
  const [form, setForm] = useState({
    name: term?.name ?? "",
    slug: term?.slug ?? "",
    description: term?.description ?? "",
    introduction: term?.introduction ?? "",
    image_id: term?.image_id ?? null,
    is_featured: term?.is_featured ?? false,
    seo_title: term?.seo_title ?? "",
    seo_description: term?.seo_description ?? "",
    noindex: term?.noindex ?? false,
    index_approved: term?.index_approved ?? false,
  });
  const [error, setError] = useState(null);
  const set = (k) => (e) =>
    setForm((f) => ({
      ...f,
      [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value,
    }));
  const save = async () => {
    setError(null);
    try {
      const body = {
        ...form,
        seo_title: form.seo_title || null,
        seo_description: form.seo_description || null,
      };
      const res = term
        ? await api.quotesStudio.updateTerm(term.id, body)
        : await api.quotesStudio.createTerm({ ...body, kind });
      onSaved(res.data);
    } catch (err) {
      setError(err);
    }
  };
  return (
    <Modal
      open
      title={term ? `Edit ${term.name}` : "New"}
      onClose={onClose}
      size="lg"
      footer={<Button onClick={save}>Save</Button>}
    >
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700">
          {error.message}
        </p>
      )}
      <div className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            label="Name"
            required
            value={form.name}
            onChange={set("name")}
            error={fieldError(error, "name")}
          />
          <TextField
            label="Slug"
            value={form.slug}
            onChange={set("slug")}
            error={fieldError(error, "slug")}
            hint={term ? `Page: ${term.path}` : "Leave empty to use the name."}
          />
        </div>
        <TextAreaField
          label="Short description"
          rows={2}
          value={form.description}
          onChange={set("description")}
        />
        <TextAreaField
          label="Editorial introduction (landing page)"
          rows={6}
          value={form.introduction}
          onChange={set("introduction")}
          hint="Original words: why these quotes matter. Paragraphs separated by a blank line."
        />
        <ImageChooser
          label="Image"
          mediaId={form.image_id}
          onChange={(id) => setForm((f) => ({ ...f, image_id: id ?? null }))}
        />
        <CheckboxField label="Featured" checked={form.is_featured} onChange={set("is_featured")} />
        <fieldset className="grid gap-3 rounded-lg border border-charcoal/10 p-3">
          <legend className="px-1 text-sm font-medium">Search engines (SEO permission)</legend>
          <TextField label="SEO title" value={form.seo_title} onChange={set("seo_title")} />
          <TextAreaField
            label="Meta description"
            rows={2}
            value={form.seo_description}
            onChange={set("seo_description")}
          />
          <CheckboxField
            label="Approved for indexing"
            hint="Listed in the sitemap only when approved and it has published quotes."
            checked={form.index_approved}
            onChange={set("index_approved")}
          />
          <CheckboxField
            label="Never index (noindex)"
            checked={form.noindex}
            onChange={set("noindex")}
          />
        </fieldset>
      </div>
    </Modal>
  );
}

export function QuoteTermsPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const [kind, setKind] = useState("category");
  const list = useAdminQuery(() => api.quotesStudio.terms(kind), [kind]);
  const [editing, setEditing] = useState(null);
  if (list.error)
    return <ErrorState title="We couldn't load the categories" onRetry={list.reload} />;
  const rows = list.data ?? [];
  const move = async (index, delta) => {
    const ids = rows.map((r) => r.id);
    const [item] = ids.splice(index, 1);
    ids.splice(index + delta, 0, item);
    await api.quotesStudio.reorderTerms(kind, ids);
    list.reload();
  };
  return (
    <QuotesStudioShell
      title="Categories & themes"
      description="Independent of article topics (optionally linked). Empty categories never show publicly and are never indexed."
      actions={<Button onClick={() => setEditing("new")}>New</Button>}
    >
      <div role="tablist" className="mb-4 flex gap-2">
        {TERM_KINDS.map((k) => (
          <button
            key={k.value}
            role="tab"
            aria-selected={kind === k.value}
            type="button"
            className={`rounded-full px-3 py-1.5 text-sm ${kind === k.value ? "bg-charcoal text-white" : "bg-white hover:bg-sage-50"}`}
            onClick={() => setKind(k.value)}
          >
            {k.label}
          </button>
        ))}
      </div>
      {kind === "emotion" && (
        <p className="mb-4 max-w-3xl text-sm text-muted">
          Emotional themes are for general inspiration and reflection. They aren't a diagnosis, and
          no personal or health information is collected about visitors.
        </p>
      )}
      <ol className="divide-y divide-charcoal/10 rounded-xl border border-charcoal/10 bg-white">
        {rows.map((t, i) => (
          <li key={t.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <span className="w-6 text-xs text-muted tabular-nums">{i + 1}</span>
            <button
              type="button"
              className="min-w-0 flex-1 text-left font-medium hover:underline"
              onClick={() => setEditing(t)}
            >
              {t.name} <span className="font-normal text-muted">{t.path}</span>
            </button>
            <span className="text-xs text-muted">
              {t.published_quotes} published · {t.all_quotes} total · {t.collections} collections
            </span>
            {t.indexable ? (
              <StatusBadge status="published" label="indexed" />
            ) : (
              <StatusBadge status="draft" label="not indexed" />
            )}
            {t.status === "archived" && <StatusBadge status="archived" />}
            <span className="flex gap-1">
              <button
                type="button"
                aria-label={`Move ${t.name} up`}
                disabled={i === 0}
                className="rounded px-2 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, -1)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`Move ${t.name} down`}
                disabled={i === rows.length - 1}
                className="rounded px-2 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, 1)}
              >
                ↓
              </button>
              <button
                type="button"
                className="rounded px-2 text-xs hover:bg-sage-50"
                onClick={async () => {
                  await api.quotesStudio.termAction(
                    t.id,
                    t.status === "archived" ? "restore" : "archive",
                  );
                  list.reload();
                }}
              >
                {t.status === "archived" ? "Restore" : "Archive"}
              </button>
            </span>
          </li>
        ))}
      </ol>
      {editing && (
        <TermForm
          term={editing === "new" ? null : editing}
          kind={kind}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            notify("Saved.");
            list.reload();
          }}
        />
      )}
    </QuotesStudioShell>
  );
}
