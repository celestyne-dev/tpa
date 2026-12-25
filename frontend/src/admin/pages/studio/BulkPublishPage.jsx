import { CheckCircle2, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { CheckboxField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { usePermissions } from "../../hooks/usePermissions";

const LINKS = {
  article: (r) => `/admin/articles/${r.id}/edit`,
  quotes: (r) => `/admin/quotes/${r.id}/edit`,
  course: (r) => `/admin/courses/${r.id}`,
};
const KIND_LABEL = { article: "Article", quotes: "Quote collection", course: "Course" };
const key = (item) => `${item.type}:${item.id}`;

/** Bulk publishing: choose drafts, check them, then confirm to publish or schedule. */
export function BulkPublishPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const { can } = usePermissions();
  const canArticles = can("articles.publish");
  const canCourses = can("courses.publish");
  const drafts = useAdminQuery(async () => {
    const [articles, quotes, courses] = await Promise.all([
      canArticles
        ? api.articles.list({ status: "draft", page_size: 100 })
        : Promise.resolve({ data: [] }),
      canArticles
        ? api.articles.list({ status: "draft", content_type: "quotes", page_size: 100 })
        : Promise.resolve({ data: [] }),
      canCourses ? api.courses.list({ status: "draft" }) : Promise.resolve({ data: [] }),
    ]);
    return {
      data: [
        ...(articles.data ?? []).map((a) => ({
          type: "article",
          kind: "article",
          id: a.id,
          title: a.title,
        })),
        ...(quotes.data ?? []).map((a) => ({
          type: "article",
          kind: "quotes",
          id: a.id,
          title: a.title,
        })),
        ...(courses.data ?? []).map((c) => ({
          type: "course",
          kind: "course",
          id: c.id,
          title: c.title,
        })),
      ],
    };
  }, [canArticles, canCourses]);
  const [selected, setSelected] = useState({});
  const [checked, setChecked] = useState(null);
  const [results, setResults] = useState(null);
  const [publishAt, setPublishAt] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const items = (drafts.data ?? []).filter((d) => selected[key(d)]);
  const ready = (checked?.items ?? []).filter((i) => i.ready);

  const runCheck = async () => {
    setBusy(true);
    setError(null);
    setResults(null);
    try {
      const res = await api.imports.bulkCheck(items.map(({ type, id }) => ({ type, id })));
      setChecked(res.data);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const runPublish = async () => {
    setConfirm(false);
    setBusy(true);
    setError(null);
    try {
      const when = publishAt ? new Date(publishAt).toISOString() : null;
      const res = await api.imports.bulkPublish(
        ready.map(({ type, id }) => ({ type, id })),
        when,
      );
      setResults(res.data);
      setChecked(null);
      setSelected({});
      notify(`${res.data.published} published or scheduled, ${res.data.failed} not.`);
      drafts.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (drafts.error)
    return <ErrorState title="We couldn't load the drafts" onRetry={drafts.reload} />;

  return (
    <>
      <AdminPageHeader
        title="Bulk publishing"
        description="Choose drafts, check that they are ready, then confirm. Each item is published (or scheduled) on its own and reported separately."
        breadcrumbs={[
          { label: "Publishing Studio", to: "/admin/studio" },
          { label: "Bulk publishing" },
        ]}
      />
      <div className="max-w-4xl space-y-5">
        {drafts.loading && <p className="text-muted">Loading drafts…</p>}
        {!drafts.loading && !(drafts.data ?? []).length && (
          <p className="text-muted">There are no drafts you can publish.</p>
        )}
        <ul className="divide-y divide-charcoal/10 rounded-2xl border border-charcoal/10 bg-white">
          {(drafts.data ?? []).map((d) => (
            <li key={key(d)} className="flex items-center justify-between gap-3 px-4 py-2">
              <CheckboxField
                label={`${d.title || "(untitled)"} · ${KIND_LABEL[d.kind]}`}
                checked={!!selected[key(d)]}
                onChange={(e) => {
                  setSelected((s) => ({ ...s, [key(d)]: e.target.checked }));
                  setChecked(null);
                }}
              />
              <Link to={LINKS[d.kind](d)} className="text-sm text-sage-800 underline">
                Open
              </Link>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-3">
          <Button onClick={runCheck} disabled={!items.length || busy}>
            Check {items.length} selected
          </Button>
          <TextField
            label="Schedule for (optional)"
            type="datetime-local"
            value={publishAt}
            onChange={(e) => setPublishAt(e.target.value)}
            hint="Leave empty to publish now."
          />
        </div>
        {error && (
          <p role="alert" className="text-sm text-red-800">
            {error.message}
          </p>
        )}
        {checked && (
          <section aria-label="Check results" className="space-y-2">
            <p className="text-sm">
              {checked.ready} ready · {checked.not_ready} not ready (they will be left as drafts)
            </p>
            <ul className="space-y-2">
              {checked.items.map((i) => (
                <li
                  key={key(i)}
                  className="rounded-xl border border-charcoal/10 bg-white p-3 text-sm"
                >
                  <span className="flex items-center gap-2 font-medium">
                    {i.ready ? (
                      <CheckCircle2 aria-hidden className="size-4 text-sage-700" />
                    ) : (
                      <X aria-hidden className="size-4 text-red-700" />
                    )}
                    {i.title} <StatusBadge status={i.status} />
                  </span>
                  {i.problems?.length > 0 && (
                    <ul className="mt-1 list-disc pl-6 text-muted">
                      {i.problems.map((p) => (
                        <li key={p}>{p}</li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
            <Button onClick={() => setConfirm(true)} disabled={!ready.length || busy}>
              {publishAt ? `Schedule ${ready.length}` : `Publish ${ready.length}`}
            </Button>
          </section>
        )}
        {results && (
          <section aria-label="Publishing results" className="space-y-2">
            <p className="font-medium">
              {results.published} done · {results.failed} not published
            </p>
            <ul className="space-y-1 text-sm">
              {results.items.map((r) => (
                <li key={key(r)}>
                  {r.ok ? "✓" : "✗"} {r.title} {r.ok ? `— ${r.status}` : `— ${r.message}`}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <ConfirmDialog
        open={confirm}
        title={publishAt ? "Schedule these items?" : "Publish these items now?"}
        message={`${ready.length} item(s) will go live${publishAt ? " at the chosen time" : " now"} and the website will be rebuilt. Items that are not ready stay drafts.`}
        confirmLabel={publishAt ? "Schedule" : "Publish"}
        onConfirm={runPublish}
        onCancel={() => setConfirm(false)}
      />
    </>
  );
}
