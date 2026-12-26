import { AlertTriangle, CheckCircle2, Download, FileUp, Undo2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { CheckboxField, SelectField, TextAreaField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";

const KIND_HELP = {
  article:
    "One article as Markdown with YAML front matter (or JSON), or a ZIP of several articles and their images.",
  programme:
    "programme.yaml (everything in one file) or a ZIP with module folders, lesson files, assessments and images.",
  product:
    "A ZIP with product.yaml, its description, cover and mockup images and the private files.",
  newsletter:
    "One edition as Markdown with front matter (subject, preview text, featured articles, products, quotes, buttons). Saved as a draft; it is never approved, scheduled or sent by an import.",
  page: "One page as Markdown with front matter (title, slug, SEO, FAQ). Created as a new draft page; built-in, legal and existing pages are never replaced.",
  learning_path:
    "One path as Markdown with front matter (or JSON, or a ZIP with its images). Programmes are referenced by slug and must already exist; the path is a draft and nobody is enrolled.",
  quotes:
    "A CSV or JSON of quotes or affirmations (or a ZIP with images). Each collection is a draft with indexing off; unverified attributions are flagged.",
  quote_library:
    "tpa.quote-library/1: quote records (CSV, JSON or Markdown, or a ZIP with images), optionally grouped into new collections. Everything is a draft awaiting review; duplicates reuse the existing record; existing records are never changed.",
  daily_schedule:
    "tpa.daily-schedule/1: dates with a Quote / Affirmation of the Day (CSV or JSON). Existing dates are kept unless the file says replace: true.",
};
const RECORD_LINKS = {
  article: (r) => `/admin/articles/${r.id}/edit`,
  course: (r) => `/admin/courses/${r.id}/content`,
  product: (r) => `/admin/products/${r.id}`,
  newsletter: (r) => `/admin/newsletters/${r.id}`,
  page: (r) => `/admin/pages/${r.id}`,
  learning_path: (r) => `/admin/learning-paths/${r.id}`,
  quote: (r) => `/admin/quotes-studio/quotes/${r.id}`,
  image_job: (r) => `/admin/quotes-studio/jobs?job=${r.id}`,
};
const RECORD_LABELS = {
  article: "Article",
  course: "Programme",
  product: "Product",
  newsletter: "Newsletter",
  page: "Page",
  learning_path: "Learning path",
  media: "Image",
  quote: "Quote",
  daily: "Daily entry",
  daily_replaced: "Daily entry (replaced)",
  collection_link: "Collection link",
  image_job: "Image job",
};

/** Problems returned by the API for one field or the whole request, as plain lines. */
function errorLines(error) {
  if (!error) return [];
  const lines = [error.message].filter(Boolean);
  const details = error.details ?? {};
  for (const [key, value] of Object.entries(details)) {
    const list = Array.isArray(value)
      ? value
      : typeof value === "object"
        ? Object.values(value).flat()
        : [value];
    for (const item of list) {
      if (typeof item === "string") lines.push(key === "package" ? item : item);
      else if (item && typeof item === "object" && item.problem)
        lines.push(`${item.title ?? item.slug ?? item.type}: ${item.problem}`);
    }
  }
  return [...new Set(lines)];
}

function ProblemList({ tone, items, title }) {
  if (!items?.length) return null;
  const Icon = tone === "error" ? X : AlertTriangle;
  return (
    <div
      className={
        tone === "error"
          ? "rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900"
          : "rounded-xl border border-gold-300 bg-gold-100/60 p-3 text-sm text-ink"
      }
    >
      {title && <p className="mb-1 font-medium">{title}</p>}
      <ul className="space-y-1">
        {items.map((line, i) => (
          <li key={`${i}-${line}`} className="flex gap-2">
            <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>{line}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ItemSummary({ item }) {
  const s = item.summary ?? {};
  if (item.type === "article") {
    return (
      <div className="text-sm text-muted">
        <p>
          {s.content_type === "quotes" ? "Quote collection" : "Article"} · {s.blocks ?? 0} blocks ·{" "}
          {s.images ?? 0} images · draft
        </p>
        {s.excerpt && <p className="mt-1 text-ink">{s.excerpt}</p>}
        {s.outline?.length > 0 && (
          <details className="mt-2">
            <summary className="cursor-pointer text-sage-800">Content outline</summary>
            <ol className="mt-2 list-decimal space-y-0.5 pl-5">
              {s.outline.map((b, i) => (
                <li key={i}>
                  <span className="font-medium">{b.type}</span>
                  {b.text && <span> — {b.text}</span>}
                </li>
              ))}
            </ol>
          </details>
        )}
      </div>
    );
  }
  if (item.type === "programme") {
    return (
      <div className="text-sm text-muted">
        <p>
          {s.format} · {s.modules?.length ?? 0} modules · {s.lesson_count ?? 0} lessons ·{" "}
          {s.assessments?.length ?? 0} assessments · {s.access_type} · draft
        </p>
        {s.modules?.length > 0 && (
          <details className="mt-2" open>
            <summary className="cursor-pointer text-sage-800">Curriculum</summary>
            <ol className="mt-2 space-y-2">
              {s.modules.map((m, i) => (
                <li key={i}>
                  <p className="font-medium text-ink">{m.title || `Module ${i + 1}`}</p>
                  <ol className="list-decimal pl-5">
                    {m.lessons.map((l, j) => (
                      <li key={j}>{l}</li>
                    ))}
                  </ol>
                </li>
              ))}
            </ol>
            {s.assessments?.length > 0 && (
              <ul className="mt-2 list-disc pl-5">
                {s.assessments.map((a, i) => (
                  <li key={i}>
                    {a.title} ({a.kind}, {a.questions} questions)
                  </li>
                ))}
              </ul>
            )}
          </details>
        )}
      </div>
    );
  }
  if (item.type === "page") {
    return (
      <p className="text-sm text-muted">
        Sections: {(s.sections ?? []).join(", ") || "none"} · {s.blocks ?? 0} blocks · draft
      </p>
    );
  }
  if (item.type === "newsletter") {
    return (
      <div className="text-sm text-muted">
        <p>
          Subject: <span className="text-ink">{s.subject || "(none yet)"}</span>
        </p>
        {s.preheader && <p>Preview text: {s.preheader}</p>}
        <p>
          {s.blocks ?? 0} blocks · {s.featured_articles ?? 0} featured articles · {s.products ?? 0}{" "}
          products · draft, never sent by an import
        </p>
      </div>
    );
  }
  if (item.type === "product") {
    return (
      <div className="text-sm text-muted">
        <p>
          {s.product_type} {s.edition && `· ${s.edition}`} · {s.files?.length ?? 0} private files ·{" "}
          {s.images ?? 0} images · draft, not on sale
        </p>
        {s.files?.length > 0 && (
          <ul className="mt-1 list-disc pl-5">
            {s.files.map((f) => (
              <li key={f.name}>
                {f.title} ({f.name})
              </li>
            ))}
          </ul>
        )}
        {s.prices?.length > 0 && (
          <p className="mt-1">
            Draft prices:{" "}
            {s.prices.map((p) => `${p.currency} ${(p.amount_minor / 100).toFixed(2)}`).join(", ")}
          </p>
        )}
      </div>
    );
  }
  return null;
}

/** The shared import flow: choose a type, paste or upload, preview, then save as drafts. */
export function ImportPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const kinds = useAdminQuery(() => api.imports.kinds(), []);
  const jobId = params.get("id");
  const [chosenKind, setKind] = useState(params.get("kind") || "article");
  const [mode, setMode] = useState(params.get("mode") === "file" ? "file" : "text");
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(null);
  const [job, setJob] = useState(null);
  const [overrides, setOverrides] = useState({});
  const [allowDuplicate, setAllowDuplicate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [confirmUndo, setConfirmUndo] = useState(false);
  const fileInput = useRef(null);

  useEffect(() => {
    if (!jobId) return;
    let live = true;
    api.imports
      .get(jobId)
      .then((res) => live && (setJob(res.data), setKind(res.data.kind)))
      .catch((err) => live && setError(err));
    return () => {
      live = false;
    };
  }, [api, jobId]);

  const available = kinds.data ?? [];
  // Fall back to the first type this person may import (e.g. a product manager).
  const current = available.find((k) => k.kind === chosenKind) ?? available[0];
  const kind = current?.kind ?? chosenKind;
  const preview = job?.preview;
  const items = preview?.items ?? [];
  const isPreview = job?.status === "previewed" && !job?.expired;

  const reset = () => {
    setJob(null);
    setOverrides({});
    setAllowDuplicate(false);
    setError(null);
    setProgress(null);
    if (jobId) setParams({ kind });
  };

  const runPreview = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        mode === "file"
          ? await api.imports.previewFile(kind, file, setProgress)
          : await api.imports.previewText(
              kind,
              text,
              kind === "programme" ? "programme.yaml" : "pasted.md",
            );
      setJob(res.data);
      setOverrides({});
      setParams({ kind, id: String(res.data.id) });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
      setProgress(null);
    }
  };

  const commit = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = {
        items: Object.entries(overrides).map(([index, o]) => ({ index: Number(index), ...o })),
        allow_duplicate: allowDuplicate,
      };
      const res = await api.imports.commit(job.id, body);
      setJob(res.data);
      notify("Saved as drafts. Nothing was published.");
    } catch (err) {
      setError(err);
      try {
        setJob((await api.imports.get(job.id)).data);
      } catch {
        /* keep the current preview */
      }
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setBusy(true);
    try {
      await api.imports.cancel(job.id);
      notify("Import cancelled. Nothing was saved.");
      reset();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    setConfirmUndo(false);
    setBusy(true);
    setError(null);
    try {
      const res = await api.imports.undo(job.id);
      setJob(res.data);
      notify("Import undone. The imported drafts were removed.");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const setOverride = (index, patch) =>
    setOverrides((o) => ({ ...o, [index]: { ...o[index], ...patch } }));
  const chosen = items.filter((i) => !overrides[i.index]?.skip);
  // Large files: items without problems beyond the first 200 aren't listed, but are saved.
  const hidden = preview?.hidden ?? 0;
  const saveCount = chosen.length + hidden;
  const blocking = chosen.filter(
    (i) =>
      i.errors.length && !(overrides[i.index]?.slug && i.errors.every((e) => e.startsWith("Slug"))),
  );
  const canCommit =
    isPreview &&
    chosen.length > 0 &&
    !blocking.length &&
    !preview?.errors?.length &&
    (!preview?.duplicate_of || allowDuplicate);

  const onDrop = (event) => {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (dropped) {
      setFile(dropped);
      setMode("file");
    }
  };

  if (kinds.error)
    return <ErrorState title="We couldn't load the import types" onRetry={kinds.reload} />;

  return (
    <>
      <AdminPageHeader
        title="Import content"
        description="Preview first, then save as drafts. Imports never publish, send or put anything on sale."
        breadcrumbs={[{ label: "Publishing Studio", to: "/admin/studio" }, { label: "Import" }]}
        actions={
          <Link to="/admin/studio/imports" className="text-sm text-sage-800 underline">
            Import history
          </Link>
        }
      />

      {!job && (
        <form onSubmit={runPreview} className="max-w-3xl space-y-5">
          <SelectField
            label="What are you importing?"
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            options={available.map((k) => ({ value: k.kind, label: k.label }))}
            hint={KIND_HELP[kind]}
          />
          {current?.templates?.length > 0 && (
            <div className="rounded-xl border border-charcoal/10 bg-white p-4 text-sm">
              <p className="mb-2 font-medium">Templates and examples</p>
              <ul className="flex flex-wrap gap-2">
                {current.templates.map((t) => (
                  <li key={t.name}>
                    <a
                      href={api.imports.templateUrl(t.name)}
                      download={t.name}
                      className="inline-flex items-center gap-1 rounded-full border border-charcoal/15 px-3 py-1 hover:border-sage-500"
                    >
                      <Download aria-hidden className="size-4" /> {t.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <fieldset className="flex gap-4 text-sm">
            <legend className="sr-only">How do you want to provide the content?</legend>
            {[
              ["text", "Paste text"],
              ["file", "Upload a file"],
            ].map(([value, label]) => (
              <label key={value} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="mode"
                  value={value}
                  checked={mode === value}
                  onChange={() => setMode(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>
          {mode === "text" ? (
            <TextAreaField
              label={kind === "programme" ? "Programme YAML or JSON" : "Markdown or JSON"}
              rows={16}
              value={text}
              onChange={(e) => setText(e.target.value)}
              hint="Start with --- front matter --- for the title, slug, excerpt and SEO fields."
              className="font-mono"
            />
          ) : (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={`rounded-2xl border-2 border-dashed p-8 text-center ${dragging ? "border-sage-500 bg-sage-50" : "border-charcoal/20 bg-white"}`}
            >
              <FileUp aria-hidden className="mx-auto mb-2 size-8 text-sage-700" />
              <p className="text-sm">
                Drag a file here, or{" "}
                <button
                  type="button"
                  className="text-sage-800 underline"
                  onClick={() => fileInput.current?.click()}
                >
                  choose a file
                </button>
                .
              </p>
              <p className="mt-1 text-xs text-muted">.md, .json, .yaml or .zip, up to 25 MB.</p>
              <input
                ref={fileInput}
                type="file"
                accept=".md,.markdown,.txt,.json,.yaml,.yml,.zip"
                className="sr-only"
                aria-label="Package file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
              {file && <p className="mt-3 text-sm font-medium">{file.name}</p>}
            </div>
          )}
          {progress != null && (
            <progress className="w-full" max={100} value={progress} aria-label="Upload progress" />
          )}
          <ProblemList tone="error" items={errorLines(error)} />
          <div className="flex gap-2">
            <Button type="submit" disabled={busy || (mode === "text" ? !text.trim() : !file)}>
              {busy ? "Checking…" : "Preview import"}
            </Button>
            <Button variant="outline" onClick={() => navigate("/admin/studio")}>
              Back to the Studio
            </Button>
          </div>
        </form>
      )}

      {job && (
        <div className="max-w-4xl space-y-5">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <StatusBadge status={job.expired ? "expired" : job.status} />
            <span>
              Import #{job.id} · {job.source_name}
            </span>
            {preview?.counts && (
              <span className="text-muted">
                {preview.counts.ready} ready · {preview.counts.with_errors} with problems
              </span>
            )}
          </div>
          <ProblemList tone="error" items={preview?.errors} title="The package can't be imported" />
          <ProblemList tone="warning" items={preview?.warnings} />
          <ProblemList tone="error" items={errorLines(error)} />

          {job.status === "committed" && (
            <div className="rounded-2xl border border-sage-300 bg-sage-50 p-4">
              <p className="flex items-center gap-2 font-medium">
                <CheckCircle2 aria-hidden className="size-5 text-sage-700" /> Saved as drafts
              </p>
              <ul className="mt-2 space-y-1 text-sm">
                {job.records
                  .filter((r) => RECORD_LINKS[r.type])
                  .map((r) => (
                    <li key={`${r.type}-${r.id}`}>
                      {RECORD_LABELS[r.type]}:{" "}
                      <Link to={RECORD_LINKS[r.type](r)} className="text-sage-800 underline">
                        {r.title || r.slug}
                      </Link>
                    </li>
                  ))}
              </ul>
              {job.undo_problems?.length > 0 ? (
                <ProblemList
                  tone="warning"
                  title="Undo is not available"
                  items={job.undo_problems.map((p) => `${p.slug ?? p.type}: ${p.problem}`)}
                />
              ) : (
                <Button
                  variant="outline"
                  className="mt-3"
                  onClick={() => setConfirmUndo(true)}
                  disabled={busy}
                >
                  <Undo2 aria-hidden className="size-4" /> Undo this import
                </Button>
              )}
            </div>
          )}

          {hidden > 0 && (
            <p className="bg-sage/10 rounded-2xl p-4 text-sm" role="note">
              Showing {items.length} of {items.length + hidden} items: the first 200 and every item
              with a warning or a problem. The other {hidden} have none and will be saved as listed
              in the counts.
            </p>
          )}
          <ol className="space-y-4">
            {items.map((item) => {
              const override = overrides[item.index] ?? {};
              return (
                <li key={item.index} className="rounded-2xl border border-charcoal/10 bg-white p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="font-medium">{item.title || "(untitled)"}</p>
                      <p className="text-xs text-muted">{item.source}</p>
                    </div>
                    {isPreview && items.length > 1 && (
                      <CheckboxField
                        label="Skip"
                        checked={!!override.skip}
                        onChange={(e) => setOverride(item.index, { skip: e.target.checked })}
                      />
                    )}
                  </div>
                  {isPreview ? (
                    <label className="mt-3 block text-sm">
                      <span className="mb-1 block font-medium">Slug (web address)</span>
                      <input
                        className="w-full rounded-lg border border-charcoal/20 px-3 py-2 font-mono text-sm"
                        value={override.slug ?? item.slug}
                        onChange={(e) => setOverride(item.index, { slug: e.target.value })}
                      />
                    </label>
                  ) : (
                    <p className="mt-2 font-mono text-sm">{item.slug}</p>
                  )}
                  <div className="mt-3 space-y-3">
                    <ItemSummary item={item} />
                    <ProblemList tone="error" items={item.errors} />
                    <ProblemList tone="warning" items={item.warnings} />
                  </div>
                </li>
              );
            })}
          </ol>

          {isPreview && (
            <div className="sticky bottom-0 flex flex-wrap items-center gap-3 rounded-2xl border border-charcoal/10 bg-white/95 p-4 backdrop-blur">
              {preview?.duplicate_of && (
                <CheckboxField
                  label={`Import again anyway (already imported as #${preview.duplicate_of})`}
                  checked={allowDuplicate}
                  onChange={(e) => setAllowDuplicate(e.target.checked)}
                />
              )}
              <Button onClick={commit} disabled={!canCommit || busy}>
                {busy ? "Saving…" : `Save ${saveCount} as draft${saveCount === 1 ? "" : "s"}`}
              </Button>
              <Button variant="outline" onClick={cancel} disabled={busy}>
                Cancel import
              </Button>
              {!canCommit && blocking.length > 0 && (
                <span className="text-sm text-muted">
                  Fix the problems above, change the slug, or skip those items.
                </span>
              )}
            </div>
          )}
          {!isPreview && (
            <Button variant="outline" onClick={reset}>
              Start another import
            </Button>
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmUndo}
        title="Undo this import?"
        message="The drafts this import created (and images nobody else uses) will be deleted. Drafts that were edited or published are never removed."
        confirmLabel="Undo import"
        onConfirm={undo}
        onCancel={() => setConfirmUndo(false)}
      />
    </>
  );
}
