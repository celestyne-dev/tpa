import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { SelectField, TextAreaField, TextField } from "../../components/Fields";
import { Modal } from "../../components/Modal";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import {
  CREATED_LINKS,
  PLACEHOLDER_LABELS,
  STARTERS,
  TEMPLATE_TYPE_LABELS,
} from "./templateLabels";

const SCOPES = [
  { value: "", label: "All templates" },
  { value: "system", label: "Starter templates" },
  { value: "private", label: "My private templates" },
  { value: "shared", label: "Shared with the team" },
];
const SCOPE_LABEL = { system: "Starter", private: "Private", shared: "Shared" };

function errorText(error) {
  if (!error) return "";
  const details = Object.values(error.details ?? {})
    .flat()
    .flatMap((m) => (typeof m === "string" ? [m] : Object.values(m ?? {}).flat()))
    .filter((m) => typeof m === "string");
  return [error.message, ...details].join(" ");
}

/** Use a template: fill the placeholders, choose an address, create a draft. */
function UseDialog({ template, onClose }) {
  const api = useAdminApi();
  const [values, setValues] = useState({});
  const [slug, setSlug] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const filled = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim()));
      const res = await api.templates.use(template.id, {
        values: filled,
        ...(slug ? { slug } : {}),
      });
      setResult(res.data);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      open
      title={`Use “${template.name}”`}
      description="A new, independent draft is created. The template itself is not changed, and nothing is published or sent."
      onClose={onClose}
      footer={
        !result && (
          <Button onClick={create} disabled={busy}>
            {busy ? "Creating…" : "Create draft"}
          </Button>
        )
      }
    >
      {result ? (
        <div role="status" className="space-y-2 text-sm">
          <p>Draft created.</p>
          <ul>
            {result.created.map((r) => (
              <li key={`${r.type}-${r.id}`}>
                <Link
                  className="underline"
                  to={(CREATED_LINKS[r.type] ?? (() => "/admin/studio/history"))(r)}
                >
                  Open {r.title || "the draft"}
                </Link>
              </li>
            ))}
          </ul>
          {result.unresolved.length > 0 && (
            <p className="text-amber-800">
              Still to fill in before publishing:{" "}
              {result.unresolved.map((p) => PLACEHOLDER_LABELS[p] ?? p).join(", ")}.
            </p>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {template.placeholders.map((name) => (
            <TextField
              key={name}
              label={PLACEHOLDER_LABELS[name] ?? name}
              value={values[name] ?? ""}
              onChange={(e) => setValues({ ...values, [name]: e.target.value })}
              hint="Leave empty to fill in later in the editor."
            />
          ))}
          {template.content_type !== "newsletter" && (
            <TextField
              label="Address (slug, optional)"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              hint="Generated from the title if empty."
            />
          )}
          {error && (
            <p role="alert" className="text-sm text-red-800">
              {errorText(error)}
            </p>
          )}
        </div>
      )}
    </Modal>
  );
}

/** Create or edit a template's structure (the Publishing Studio package files). */
function EditDialog({ template, types, onClose, onSaved }) {
  const api = useAdminApi();
  const editing = Boolean(template?.id);
  const firstType = types.includes("article") ? "article" : types[0];
  const [form, setForm] = useState(() => ({
    name: template?.name ?? "",
    description: template?.description ?? "",
    folder: template?.folder ?? "",
    content_type: template?.content_type ?? firstType,
    visibility: template?.visibility ?? "private",
    files: template?.package?.files ?? STARTERS[firstType] ?? { "content.md": "" },
  }));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = {
        name: form.name,
        description: form.description,
        folder: form.folder,
        visibility: form.visibility,
        package: { files: form.files },
      };
      const res = editing
        ? await api.templates.update(template.id, { ...body, version: template.version })
        : await api.templates.create({ ...body, content_type: form.content_type });
      onSaved(res.data);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      open
      size="lg"
      title={editing ? `Edit “${template.name}”` : "New template"}
      description="Templates are Publishing Studio packages. Use placeholders such as {{ title }} or {{ topic }}; code and expressions are never run."
      onClose={onClose}
      footer={
        <Button onClick={save} disabled={busy || !form.name.trim()}>
          Save template
        </Button>
      }
    >
      <div className="space-y-3">
        <TextField
          label="Name"
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <TextAreaField
          label="Description"
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <SelectField
            label="Content type"
            value={form.content_type}
            disabled={editing}
            onChange={(e) =>
              setForm({
                ...form,
                content_type: e.target.value,
                files: STARTERS[e.target.value] ?? form.files,
              })
            }
            options={types.map((t) => ({ value: t, label: TEMPLATE_TYPE_LABELS[t] ?? t }))}
          />
          <TextField
            label="Folder"
            value={form.folder}
            onChange={(e) => setForm({ ...form, folder: e.target.value })}
          />
          <SelectField
            label="Who can use it"
            value={form.visibility}
            onChange={(e) => setForm({ ...form, visibility: e.target.value })}
            options={[
              { value: "private", label: "Only me" },
              { value: "shared", label: "Editorial team" },
            ]}
          />
        </div>
        {Object.entries(form.files).map(([name, text]) => (
          <TextAreaField
            key={name}
            label={`File: ${name}`}
            rows={8}
            className="font-mono"
            value={text}
            onChange={(e) => setForm({ ...form, files: { ...form.files, [name]: e.target.value } })}
          />
        ))}
        {error && (
          <p role="alert" className="text-sm text-red-800">
            {errorText(error)}
          </p>
        )}
      </div>
    </Modal>
  );
}

/** Saved content templates: starters, private and team templates. */
export function TemplatesPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const [params] = useSearchParams();
  const [type, setType] = useState(params.get("type") ?? "");
  const [scope, setScope] = useState(params.get("scope") ?? "");
  const [q, setQ] = useState("");
  const list = useAdminQuery(
    () =>
      api.templates.list({
        content_type: type || undefined,
        scope: scope || undefined,
        q: q || undefined,
      }),
    [type, scope, q],
  );
  const [using, setUsing] = useState(null);
  const [editing, setEditing] = useState(params.get("new") ? {} : null);
  const [previewing, setPreviewing] = useState(null);
  const [importing, setImporting] = useState(false);
  const [importText, setImportText] = useState("");
  const [error, setError] = useState(null);
  const data = list.data ?? { items: [], types: [] };

  const run = async (fn, message) => {
    setError(null);
    try {
      await fn();
      notify(message);
      list.reload();
    } catch (err) {
      setError(err);
    }
  };
  const open = async (t, mode) => {
    const full = (await api.templates.get(t.id)).data;
    if (mode === "edit") setEditing(full);
    else setPreviewing(full);
  };

  if (list.error)
    return <ErrorState title="We couldn't load the templates" onRetry={list.reload} />;
  return (
    <>
      <AdminPageHeader
        title="Content templates"
        description="Reusable structures for new drafts. Using a template never changes it, never publishes and never sends."
        breadcrumbs={[{ label: "Publishing Studio", to: "/admin/studio" }, { label: "Templates" }]}
        actions={
          <>
            <Button onClick={() => setEditing({})}>New template</Button>
            <Button variant="secondary" onClick={() => setImporting(true)}>
              Import template
            </Button>
          </>
        }
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <TextField label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        <SelectField
          label="Content type"
          value={type}
          onChange={(e) => setType(e.target.value)}
          options={[
            { value: "", label: "All types" },
            ...data.types.map((t) => ({ value: t, label: TEMPLATE_TYPE_LABELS[t] ?? t })),
          ]}
        />
        <SelectField
          label="Library"
          value={scope}
          onChange={(e) => setScope(e.target.value)}
          options={SCOPES}
        />
      </div>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-800">
          {errorText(error)}
        </p>
      )}
      {list.loading && <p className="text-sm text-muted">Loading…</p>}
      {!list.loading && data.items.length === 0 && (
        <p className="text-sm text-muted">
          No templates match. Create one, or save an existing item as a template.
        </p>
      )}
      <ul aria-label="Templates" className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data.items.map((t) => (
          <li key={t.id} className="flex flex-col gap-2 rounded-2xl bg-white p-4 shadow-sm">
            <div className="flex items-start justify-between gap-2">
              <h2 className="font-semibold">{t.name}</h2>
              <span className="rounded-full bg-sage-50 px-2 py-0.5 text-xs">
                {SCOPE_LABEL[t.scope]}
              </span>
            </div>
            <p className="text-xs text-muted">
              {TEMPLATE_TYPE_LABELS[t.content_type] ?? t.content_type}
              {t.folder ? ` · ${t.folder}` : ""}
              {t.version > 1 ? ` · version ${t.version}` : ""}
              {t.status === "archived" ? " · archived" : ""}
            </p>
            <p className="flex-1 text-sm">{t.description}</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => setUsing(t)} disabled={t.status === "archived"}>
                Use template
              </Button>
              <Button size="sm" variant="secondary" onClick={() => open(t, "preview")}>
                Preview
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  run(() => api.templates.action(t.id, "duplicate"), "Copied to your templates.")
                }
              >
                Duplicate
              </Button>
              {t.can_edit && (
                <>
                  <Button size="sm" variant="secondary" onClick={() => open(t, "edit")}>
                    Edit
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      run(
                        () =>
                          api.templates.action(
                            t.id,
                            t.status === "archived" ? "restore" : "archive",
                          ),
                        t.status === "archived" ? "Template restored." : "Template archived.",
                      )
                    }
                  >
                    {t.status === "archived" ? "Restore" : "Archive"}
                  </Button>
                </>
              )}
              <a className="self-center text-sm underline" href={api.templates.exportUrl(t.id)}>
                Export
              </a>
            </div>
          </li>
        ))}
      </ul>
      {using && <UseDialog template={using} onClose={() => setUsing(null)} />}
      {editing && data.types.length > 0 && (
        <EditDialog
          template={editing.id ? editing : null}
          types={data.types}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            notify("Template saved.");
            list.reload();
          }}
        />
      )}
      <Modal
        open={Boolean(previewing)}
        size="lg"
        title={previewing?.name ?? ""}
        onClose={() => setPreviewing(null)}
      >
        {previewing && (
          <div className="space-y-3">
            <p className="text-sm">{previewing.description}</p>
            {Object.entries(previewing.package.files).map(([name, text]) => (
              <section key={name}>
                <h3 className="text-sm font-semibold">{name}</h3>
                <pre className="bg-cream-50 max-h-64 overflow-auto rounded-lg p-3 text-xs whitespace-pre-wrap">
                  {text}
                </pre>
              </section>
            ))}
          </div>
        )}
      </Modal>
      <Modal
        open={importing}
        title="Import a template"
        description="Paste a template file exported from this site (tpa.template/1). It becomes one of your private templates."
        onClose={() => setImporting(false)}
        footer={
          <Button
            disabled={!importText.trim()}
            onClick={() =>
              run(async () => {
                await api.templates.importText(importText);
                setImporting(false);
                setImportText("");
              }, "Template imported.")
            }
          >
            Import
          </Button>
        }
      >
        <TextAreaField
          label="Template file (JSON)"
          rows={10}
          value={importText}
          onChange={(e) => setImportText(e.target.value)}
        />
      </Modal>
    </>
  );
}
