import { ArrowDown, ArrowUp, GripVertical, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { FORMAT_LABELS } from "@/components/courses/courseFormat";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../../components/Fields";
import { fieldError } from "../../components/fieldError";
import { ImageChooser } from "../../components/media/ImageChooser";
import { Modal } from "../../components/Modal";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { useUnsavedChanges } from "../../hooks/useUnsavedChanges";
import { SaveAsTemplateButton } from "../templates/SaveAsTemplateButton";

const LEVELS = [
  { value: "all_levels", label: "All levels" },
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
];
const ORDER = [
  { value: "recommended", label: "Recommended order (learners may skip ahead)" },
  {
    value: "sequential",
    label: "Sequential (later programmes show as locked until earlier required ones are done)",
  },
];
const TEXT = [
  "title",
  "slug",
  "subtitle",
  "summary",
  "introduction",
  "completion_guidance",
  "seo_title",
  "meta_description",
];
const LISTS = ["objectives", "skills", "audience"];

function toForm(p) {
  const form = {};
  for (const k of TEXT) form[k] = p[k] ?? "";
  for (const k of LISTS) form[k] = (p[k] ?? []).join("\n");
  return {
    ...form,
    level: p.level,
    order_mode: p.order_mode,
    estimated_minutes: p.estimated_minutes ?? "",
    is_featured: p.is_featured,
    noindex: p.noindex,
    cover_media_id: p.cover_media_id ?? null,
    thumbnail_media_id: p.thumbnail_media_id ?? null,
    social_image_id: p.social_image_id ?? null,
    stages: p.stages ?? [],
    items: (p.items ?? []).map((i) => ({
      course_id: i.course_id,
      course: i.course,
      warnings: i.warnings,
      stage_key: i.stage_key ?? "",
      required: i.required,
      note: i.note ?? "",
    })),
  };
}

function toBody(form) {
  const body = {};
  for (const k of TEXT)
    body[k] = ["seo_title", "meta_description"].includes(k) ? form[k] || null : form[k];
  for (const k of LISTS)
    body[k] = form[k]
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  return {
    ...body,
    level: form.level,
    order_mode: form.order_mode,
    estimated_minutes: form.estimated_minutes === "" ? null : Number(form.estimated_minutes),
    is_featured: form.is_featured,
    noindex: form.noindex,
    cover_media_id: form.cover_media_id,
    thumbnail_media_id: form.thumbnail_media_id,
    social_image_id: form.social_image_id,
    stages: form.stages.filter((s) => s.title.trim()),
    items: form.items.map((i) => ({
      course_id: i.course_id,
      stage_key: i.stage_key || null,
      required: i.required,
      note: i.note,
    })),
  };
}

/** Search existing programmes and add them to the path. */
function ProgrammeSearch({ onAdd, taken }) {
  const api = useAdminApi();
  const [q, setQ] = useState("");
  const results = useAdminQuery(() => api.learningPaths.courses(q), [q]);
  return (
    <div className="space-y-2">
      <TextField label="Find a programme" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul aria-label="Programme search results" className="max-h-64 space-y-1 overflow-y-auto">
        {(results.data ?? []).map((c) => (
          <li
            key={c.id}
            className="flex items-center gap-2 rounded-lg border border-charcoal/10 p-2 text-sm"
          >
            <span className="flex-1">
              {c.title} · {FORMAT_LABELS[c.format] ?? "Course"} · <StatusBadge status={c.status} />
            </span>
            <Button
              size="sm"
              variant="secondary"
              disabled={taken.has(c.id)}
              onClick={() => onAdd(c)}
              aria-label={`Add ${c.title}`}
            >
              {taken.has(c.id) ? "Added" : "Add"}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function LearningPathEditorPage() {
  const { id } = useParams();
  const api = useAdminApi();
  const query = useAdminQuery(() => api.learningPaths.get(id), [id]);
  if (query.error)
    return <ErrorState title="We couldn't load this learning path" onRetry={query.reload} />;
  if (!query.data) return <p className="text-sm text-muted">Loading…</p>;
  return <PathEditor key={query.data.id} initial={query.data} />;
}

function PathEditor({ initial }) {
  const api = useAdminApi();
  const notify = useNotify();
  const navigate = useNavigate();
  const [path, setPath] = useState(initial);
  const [form, setForm] = useState(() => toForm(initial));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [preview, setPreview] = useState(null);
  const [publishAt, setPublishAt] = useState("");
  const [dragged, setDragged] = useState(null);

  const dirty = JSON.stringify(toBody(form)) !== JSON.stringify(toBody(toForm(path)));
  useUnsavedChanges(dirty);
  const can = path.can ?? {};
  const editable = can.edit && path.status !== "archived";
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setItem = (n, patch) =>
    set({ items: form.items.map((it, i) => (i === n ? { ...it, ...patch } : it)) });
  const move = (from, to) => {
    if (to < 0 || to >= form.items.length) return;
    const items = [...form.items];
    const [it] = items.splice(from, 1);
    items.splice(to, 0, it);
    set({ items });
  };

  const save = async (confirmRemove) => {
    setBusy(true);
    setError(null);
    try {
      const body = { ...toBody(form), lock_version: path.lock_version };
      if (confirmRemove) body.confirm_remove = confirmRemove;
      const res = await api.learningPaths.update(path.id, body);
      setPath(res.data);
      setForm(toForm(res.data));
      setConfirm(null);
      notify("Learning path saved.");
    } catch (err) {
      if (err.details?.code === "progress_in_removed") setConfirm(err.details.programmes);
      else setError(err);
    } finally {
      setBusy(false);
    }
  };
  const act = async (action, body = {}) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.learningPaths.action(path.id, action, body);
      if (action === "duplicate") {
        notify("Draft copy created.");
        navigate(`/admin/learning-paths/${res.data.id}`);
        return;
      }
      setPath(res.data);
      setForm(toForm(res.data));
      notify("Done.");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const openPreview = async () => setPreview((await api.learningPaths.preview(path.id)).data);
  const taken = new Set(form.items.map((i) => i.course_id));
  const readiness = path.readiness ?? { issues: [], warnings: [] };

  return (
    <>
      <AdminPageHeader
        title={path.title}
        description={`/learning-paths/${path.slug} · ${path.learners} learner(s) started`}
        breadcrumbs={[
          { label: "Learning paths", to: "/admin/learning-paths" },
          { label: path.title },
        ]}
        actions={
          <>
            <StatusBadge status={path.status} />
            <Button variant="secondary" onClick={openPreview}>
              Preview
            </Button>
            {can.create && (
              <Button variant="secondary" onClick={() => act("duplicate")} disabled={busy}>
                Duplicate
              </Button>
            )}
            <a className="text-sm underline" href={api.learningPaths.exportUrl(path.id)}>
              Export
            </a>
            <SaveAsTemplateButton
              sourceType="learning_path"
              sourceId={path.id}
              defaultName={path.title}
            />
          </>
        }
      />
      {error && (
        <div role="alert" className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-900">
          <p>{error.message}</p>
          {Object.values(error.details ?? {})
            .flat()
            .filter((m) => typeof m === "string")
            .map((m) => (
              <p key={m}>{m}</p>
            ))}
        </div>
      )}
      <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
        <fieldset disabled={!editable} className="space-y-6">
          <section className="space-y-3 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Details</h2>
            <TextField
              label="Title"
              value={form.title}
              onChange={(e) => set({ title: e.target.value })}
              error={fieldError(error, "title")}
            />
            <TextField
              label="Address (slug)"
              value={form.slug}
              onChange={(e) => set({ slug: e.target.value })}
              error={fieldError(error, "slug")}
            />
            <TextField
              label="Subtitle"
              value={form.subtitle}
              onChange={(e) => set({ subtitle: e.target.value })}
            />
            <TextAreaField
              label="Short description"
              value={form.summary}
              onChange={(e) => set({ summary: e.target.value })}
              error={fieldError(error, "summary")}
            />
            <TextAreaField
              label="Introduction"
              rows={4}
              value={form.introduction}
              onChange={(e) => set({ introduction: e.target.value })}
            />
            <TextAreaField
              label="Completion guidance"
              rows={3}
              value={form.completion_guidance}
              onChange={(e) => set({ completion_guidance: e.target.value })}
            />
            <div className="grid gap-3 sm:grid-cols-3">
              <TextAreaField
                label="Learning objectives (one per line)"
                rows={4}
                value={form.objectives}
                onChange={(e) => set({ objectives: e.target.value })}
              />
              <TextAreaField
                label="Skills (one per line)"
                rows={4}
                value={form.skills}
                onChange={(e) => set({ skills: e.target.value })}
              />
              <TextAreaField
                label="Who it is for (one per line)"
                rows={4}
                value={form.audience}
                onChange={(e) => set({ audience: e.target.value })}
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <SelectField
                label="Difficulty"
                value={form.level}
                options={LEVELS}
                onChange={(e) => set({ level: e.target.value })}
              />
              <SelectField
                label="Order"
                value={form.order_mode}
                options={ORDER}
                onChange={(e) => set({ order_mode: e.target.value })}
              />
              <TextField
                label="Estimated minutes (optional)"
                type="number"
                min={1}
                value={form.estimated_minutes}
                onChange={(e) => set({ estimated_minutes: e.target.value })}
              />
            </div>
          </section>

          <section className="space-y-3 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Stages (optional)</h2>
            {form.stages.map((stage, n) => (
              <div key={stage.key || n} className="flex items-end gap-2">
                <TextField
                  className="flex-1"
                  label={`Stage ${n + 1}`}
                  value={stage.title}
                  onChange={(e) =>
                    set({
                      stages: form.stages.map((s, i) =>
                        i === n ? { ...s, title: e.target.value } : s,
                      ),
                    })
                  }
                />
                <Button
                  variant="secondary"
                  aria-label={`Remove stage ${n + 1}`}
                  onClick={() => set({ stages: form.stages.filter((_s, i) => i !== n) })}
                >
                  <Trash2 aria-hidden className="size-4" />
                </Button>
              </div>
            ))}
            <Button
              variant="secondary"
              size="sm"
              onClick={() =>
                set({
                  stages: [
                    ...form.stages,
                    { key: `stage-${Date.now()}`, title: "", description: "" },
                  ],
                })
              }
            >
              Add stage
            </Button>
          </section>

          <section className="space-y-3 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Curriculum</h2>
            <p className="text-sm text-muted">
              Drag, or use the arrows, to reorder. Removing a programme never deletes it or its
              learners&apos; records.
            </p>
            <ol aria-label="Programmes in this path" className="space-y-2">
              {form.items.map((item, n) => (
                <li
                  key={item.course_id}
                  draggable={editable}
                  onDragStart={() => setDragged(n)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (dragged !== null) move(dragged, n);
                    setDragged(null);
                  }}
                  className="rounded-xl border border-charcoal/10 p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <GripVertical aria-hidden className="size-4 text-muted" />
                    <span className="font-medium">
                      {n + 1}. {item.course.title}
                    </span>
                    <span className="text-xs text-muted">
                      {FORMAT_LABELS[item.course.format] ?? "Course"}
                    </span>
                    <StatusBadge status={item.course.status} />
                    <span className="flex-1" />
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Move ${item.course.title} up`}
                      onClick={() => move(n, n - 1)}
                    >
                      <ArrowUp aria-hidden className="size-4" />
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Move ${item.course.title} down`}
                      onClick={() => move(n, n + 1)}
                    >
                      <ArrowDown aria-hidden className="size-4" />
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Remove ${item.course.title}`}
                      onClick={() => set({ items: form.items.filter((_it, i) => i !== n) })}
                    >
                      <Trash2 aria-hidden className="size-4" />
                    </Button>
                  </div>
                  {(item.warnings ?? []).length > 0 && (
                    <ul className="mt-1 text-xs text-amber-800">
                      {item.warnings.map((w) => (
                        <li key={w}>⚠ {w}</li>
                      ))}
                    </ul>
                  )}
                  <div className="mt-2 grid gap-2 sm:grid-cols-3">
                    <CheckboxField
                      label="Required"
                      checked={item.required}
                      onChange={(e) => setItem(n, { required: e.target.checked })}
                    />
                    <SelectField
                      label="Stage"
                      value={item.stage_key}
                      onChange={(e) => setItem(n, { stage_key: e.target.value })}
                      options={[
                        { value: "", label: "No stage" },
                        ...form.stages
                          .filter((s) => s.title.trim())
                          .map((s) => ({ value: s.key, label: s.title })),
                      ]}
                    />
                    <TextField
                      label="Note for learners"
                      value={item.note}
                      onChange={(e) => setItem(n, { note: e.target.value })}
                    />
                  </div>
                </li>
              ))}
              {form.items.length === 0 && (
                <li className="text-sm text-muted">No programmes yet. Add some below.</li>
              )}
            </ol>
            <ProgrammeSearch
              taken={taken}
              onAdd={(c) =>
                set({
                  items: [
                    ...form.items,
                    {
                      course_id: c.id,
                      course: c,
                      warnings: c.warnings,
                      stage_key: "",
                      required: true,
                      note: "",
                    },
                  ],
                })
              }
            />
          </section>

          <section className="space-y-3 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Images and SEO</h2>
            <ImageChooser
              label="Featured image"
              mediaId={form.cover_media_id}
              onChange={(v) => set({ cover_media_id: v })}
            />
            <ImageChooser
              label="Thumbnail"
              mediaId={form.thumbnail_media_id}
              onChange={(v) => set({ thumbnail_media_id: v })}
            />
            <ImageChooser
              label="Social sharing image"
              mediaId={form.social_image_id}
              onChange={(v) => set({ social_image_id: v })}
            />
            <TextField
              label="SEO title"
              value={form.seo_title}
              onChange={(e) => set({ seo_title: e.target.value })}
            />
            <TextAreaField
              label="Meta description"
              value={form.meta_description}
              onChange={(e) => set({ meta_description: e.target.value })}
            />
            <CheckboxField
              label="Featured"
              checked={form.is_featured}
              onChange={(e) => set({ is_featured: e.target.checked })}
            />
            <CheckboxField
              label="Hide from search engines (noindex)"
              checked={form.noindex}
              onChange={(e) => set({ noindex: e.target.checked })}
            />
          </section>
          {editable && (
            <Button onClick={() => save()} disabled={busy || !dirty}>
              Save changes
            </Button>
          )}
        </fieldset>

        <aside className="space-y-4">
          <section className="space-y-2 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Publishing</h2>
            {readiness.issues.length > 0 && (
              <ul aria-label="Before publishing" className="text-sm text-red-800">
                {readiness.issues.map((i) => (
                  <li key={i}>• {i}</li>
                ))}
              </ul>
            )}
            {readiness.warnings.length > 0 && (
              <ul aria-label="Warnings" className="text-sm text-amber-800">
                {readiness.warnings.map((w) => (
                  <li key={w}>• {w}</li>
                ))}
              </ul>
            )}
            {can.publish && path.status !== "archived" && path.status !== "published" && (
              <>
                <TextField
                  label="Schedule for (optional)"
                  type="datetime-local"
                  value={publishAt}
                  onChange={(e) => setPublishAt(e.target.value)}
                />
                <Button
                  disabled={busy || dirty || !readiness.publishable}
                  onClick={() =>
                    act(
                      "publish",
                      publishAt ? { publish_at: new Date(publishAt).toISOString() } : {},
                    )
                  }
                >
                  {publishAt ? "Schedule" : "Publish"}
                </Button>
                {dirty && <p className="text-xs text-muted">Save your changes first.</p>}
              </>
            )}
            {can.publish && ["published", "scheduled"].includes(path.status) && (
              <Button variant="secondary" disabled={busy} onClick={() => act("unpublish")}>
                Unpublish
              </Button>
            )}
            {can.archive && path.status !== "archived" && (
              <Button variant="secondary" disabled={busy} onClick={() => act("archive")}>
                Archive
              </Button>
            )}
            {can.archive && path.status === "archived" && (
              <Button variant="secondary" disabled={busy} onClick={() => act("restore")}>
                Restore
              </Button>
            )}
          </section>
          <section className="rounded-2xl bg-white p-5 text-sm shadow-sm">
            <h2 className="font-semibold">How progress works</h2>
            <p className="mt-1 text-muted">
              Progress comes from each programme&apos;s own enrolment. The path is complete when
              every required programme is complete; optional ones never block it. Starting a path
              does not enrol learners or give access to paid programmes, and no path certificate is
              issued.
            </p>
          </section>
        </aside>
      </div>
      <ConfirmDialog
        open={Boolean(confirm)}
        title="Remove programmes with learner progress?"
        message={`Learners of this path have progress in: ${(confirm ?? [])
          .map((c) => `${c.title} (${c.learners})`)
          .join(", ")}. Their course records stay; the programme just leaves this path.`}
        confirmLabel="Remove from path"
        tone="danger"
        busy={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={() => save((confirm ?? []).map((c) => c.course_id))}
      />
      <Modal open={Boolean(preview)} title="Preview" size="lg" onClose={() => setPreview(null)}>
        {preview && (
          <div className="space-y-3 text-sm">
            <h3 className="text-lg font-semibold">{preview.title}</h3>
            <p>{preview.summary}</p>
            <ol className="list-decimal space-y-1 pl-5" aria-label="Preview curriculum">
              {preview.curriculum.map((c) => (
                <li key={c.course.slug}>
                  {c.course.title} {c.required ? "" : "(optional)"}
                </li>
              ))}
            </ol>
            {preview.unavailable_count > 0 && (
              <p className="text-amber-800">
                {preview.unavailable_count} programme(s) are hidden until published.
              </p>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
