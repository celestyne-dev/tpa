import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { Button, ButtonLink } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { DataTable } from "../../components/DataTable";
import { SelectField, TextField } from "../../components/Fields";
import { Modal } from "../../components/Modal";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { fieldError } from "../../components/fieldError";

const STATUS = [
  { value: "", label: "All but archived" },
  { value: "draft", label: "Drafts" },
  { value: "scheduled", label: "Scheduled" },
  { value: "published", label: "Published" },
  { value: "archived", label: "Archived" },
];

/** Learning paths: ordered selections of existing programmes. */
export function LearningPathsPage() {
  const api = useAdminApi();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const list = useAdminQuery(
    () => api.learningPaths.list({ q: q || undefined, status: status || undefined }),
    [q, status],
  );
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [error, setError] = useState(null);
  const can = list.meta?.can ?? {};

  const create = async () => {
    setError(null);
    try {
      const res = await api.learningPaths.create({ title });
      navigate(`/admin/learning-paths/${res.data.id}`);
    } catch (err) {
      setError(err);
    }
  };

  if (list.error)
    return <ErrorState title="We couldn't load the learning paths" onRetry={list.reload} />;
  return (
    <>
      <AdminPageHeader
        title="Learning paths"
        description="Combine existing programmes into ordered journeys. Paths never copy lessons or give access to paid programmes."
        breadcrumbs={[{ label: "Courses", to: "/admin/courses" }, { label: "Learning paths" }]}
        actions={
          can.create && (
            <>
              <Button onClick={() => setCreating(true)}>New learning path</Button>
              <ButtonLink variant="secondary" to="/admin/studio/templates?type=learning_path">
                Use a template
              </ButtonLink>
              <ButtonLink variant="secondary" to="/admin/studio/import?kind=learning_path">
                Import from file
              </ButtonLink>
            </>
          )
        }
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <TextField label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        <SelectField
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={STATUS}
        />
      </div>
      <DataTable
        caption="Learning paths"
        loading={list.loading}
        rows={list.data ?? []}
        empty={{
          title: "No learning paths yet",
          description: "Create one, start from a template or import a package.",
        }}
        columns={[
          {
            key: "title",
            header: "Path",
            render: (p) => (
              <Link
                to={`/admin/learning-paths/${p.id}`}
                className="font-medium text-sage-800 underline"
              >
                {p.title}
              </Link>
            ),
          },
          { key: "status", header: "Status", render: (p) => <StatusBadge status={p.status} /> },
          {
            key: "programmes",
            header: "Programmes",
            render: (p) => `${p.programme_count} (${p.required_count} required)`,
          },
          { key: "learners", header: "Learners", render: (p) => p.learners },
          { key: "updated", header: "Updated", render: (p) => formatDateTime(p.updated_at) },
        ]}
      />
      <Modal
        open={creating}
        title="New learning path"
        onClose={() => setCreating(false)}
        footer={
          <Button onClick={create} disabled={!title.trim()}>
            Create draft
          </Button>
        }
      >
        <TextField
          label="Title"
          required
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          error={fieldError(error, "title")}
        />
        {error && !fieldError(error, "title") && (
          <p role="alert" className="mt-2 text-sm text-red-800">
            {error.message}
          </p>
        )}
      </Modal>
    </>
  );
}
