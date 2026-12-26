import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { useAdminApi } from "../../adminApiContext";
import { SelectField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";

const TYPES = [
  { value: "article", label: "Article" },
  { value: "product", label: "Resource (shop)" },
  { value: "course", label: "Programme" },
  { value: "learning_path", label: "Learning path" },
  { value: "collection", label: "Quote collection" },
];

/** In the collection editor: recommended resources, complete exports, analysis link. */
export function CollectionStudioPanel({ collectionId }) {
  const api = useAdminApi();
  const notify = useNotify();
  const links = useAdminQuery(() => api.quotesStudio.collectionLinks(collectionId), [collectionId]);
  const [type, setType] = useState("product");
  const [q, setQ] = useState("");
  const found = useAdminQuery(() => api.quotesStudio.linkTargets(type, q), [type, q]);
  const save = async (next) => {
    try {
      const res = await api.quotesStudio.saveCollectionLinks(
        collectionId,
        next.map(({ target_type, target_id, label }) => ({
          target_type,
          target_id,
          label: label ?? "",
        })),
      );
      links.setData(res.data);
    } catch (err) {
      notify(err.message);
    }
  };
  const current = links.data ?? [];
  return (
    <section className="mt-6 grid gap-3 rounded-xl border border-charcoal/10 bg-white p-4 text-sm">
      <h2 className="font-semibold">Quotes Studio</h2>
      <p className="text-muted">
        Add library quotes with the “Quotes from the library” block. Export the complete collection:
      </p>
      <p className="flex flex-wrap gap-3">
        {["md", "json", "zip"].map((fmt) => (
          <a
            key={fmt}
            className="font-semibold text-sage-700 hover:underline"
            href={api.quotesStudio.collectionExportUrl(collectionId, fmt)}
          >
            {fmt === "zip" ? "Package with images (ZIP)" : fmt.toUpperCase()}
          </a>
        ))}
        <Link
          className="font-semibold text-sage-700 hover:underline"
          to="/admin/quotes-studio/import-export"
        >
          Analyse for extraction
        </Link>
      </p>
      <h3 className="mt-2 font-medium">Helpful next steps (shown after the quotes)</h3>
      <ul className="space-y-1">
        {current.map((l, i) => (
          <li
            key={`${l.target_type}-${l.target_id}`}
            className="flex items-center justify-between gap-2"
          >
            <span>
              {l.title} {l.status !== "published" && <StatusBadge status={l.status} />}
            </span>
            <button
              type="button"
              className="text-red-700 hover:underline"
              onClick={() => save(current.filter((_, j) => j !== i))}
            >
              Remove
            </button>
          </li>
        ))}
        {!current.length && (
          <li className="text-muted">
            None yet. Only published pages are shown; nothing grants access.
          </li>
        )}
      </ul>
      <div className="grid gap-2 sm:grid-cols-2">
        <SelectField
          label="Type"
          value={type}
          onChange={(e) => setType(e.target.value)}
          options={TYPES}
        />
        <TextField label="Find" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <ul className="max-h-40 overflow-y-auto">
        {(found.data ?? []).map((f) => (
          <li key={f.id}>
            <Button
              size="sm"
              variant="secondary"
              className="my-0.5"
              onClick={() => save([...current, { target_type: type, target_id: f.id, label: "" }])}
              disabled={current.length >= 12}
            >
              Add {f.title} ({f.status})
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
