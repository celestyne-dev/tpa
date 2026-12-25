import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { useAdminApi } from "../../adminApiContext";
import { SelectField, TextAreaField, TextField } from "../../components/Fields";
import { Modal } from "../../components/Modal";
import { useNotify } from "../../components/notifyContext";

/**
 * Save the structure of an existing item as a reusable template. Prices, paid files,
 * samples, images, learners and sending settings are never copied (stripped on the server).
 */
export function SaveAsTemplateButton({ sourceType, sourceId, defaultName = "" }) {
  const api = useAdminApi();
  const notify = useNotify();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: defaultName, description: "", visibility: "private" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.templates.saveFrom({
        source_type: sourceType,
        source_id: sourceId,
        ...form,
      });
      setSaved(res.data);
      notify("Saved as a template.");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        Save as template
      </Button>
      <Modal
        open={open}
        title="Save as template"
        description="The structure and text are saved. Prices, paid files, images, learners and sending settings are not."
        onClose={() => {
          setOpen(false);
          setSaved(null);
        }}
        footer={
          saved ? (
            <Link className="underline" to="/admin/studio/templates">
              Open the template library
            </Link>
          ) : (
            <Button onClick={save} disabled={busy || !form.name.trim()}>
              Save template
            </Button>
          )
        }
      >
        {saved ? (
          <p role="status">“{saved.name}” is in your template library.</p>
        ) : (
          <div className="space-y-3">
            <TextField
              label="Template name"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
            <TextAreaField
              label="Description"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
            />
            <SelectField
              label="Who can use it"
              value={form.visibility}
              onChange={(e) => setForm({ ...form, visibility: e.target.value })}
              options={[
                { value: "private", label: "Only me" },
                { value: "shared", label: "Editorial team (everyone who can create this content)" },
              ]}
            />
            {error && (
              <p role="alert" className="text-sm text-red-800">
                {error.message}{" "}
                {Object.values(error.details ?? {})
                  .flat()
                  .filter((m) => typeof m === "string")
                  .join(" ")}
              </p>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
