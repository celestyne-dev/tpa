import { ArrowDown, ArrowUp, Star, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/Button";
import { useAdminApi } from "../adminApiContext";
import { QuotePicker } from "../pages/quotesStudio/QuotePicker";
import { TextAreaField, TextField } from "./Fields";

/**
 * A group of library quotes inside a quote collection. The collection stores only the
 * quote ids (one record can be in many collections); numbering continues across groups
 * on the page. Unpublished quotes are hidden publicly and block publishing the collection.
 */
export function QuoteListFields({ block, onChange, error }) {
  const api = useAdminApi();
  const [info, setInfo] = useState({});
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState({ text: "", author_name: "" });
  const [problem, setProblem] = useState("");
  const ids = block.items.map((i) => i.quote_id);
  const missing = ids.filter((id) => !info[id]).join(",");
  useEffect(() => {
    if (!missing) return;
    api.quotesStudio
      .list({ ids: missing, status: "all", page_size: 100 })
      .then((res) =>
        setInfo((m) => ({ ...m, ...Object.fromEntries(res.data.map((q) => [q.id, q])) })),
      )
      .catch(() => {});
  }, [api, missing]);
  const setItems = (items) => onChange({ ...block, items });
  const move = (i, d) => {
    const items = [...block.items];
    const [x] = items.splice(i, 1);
    items.splice(i + d, 0, x);
    setItems(items);
  };
  const add = (q) => {
    setInfo((m) => ({ ...m, [q.id]: q }));
    if (!ids.includes(q.id)) setItems([...block.items, { quote_id: q.id, highlight: false }]);
  };
  const createNew = async () => {
    setProblem("");
    try {
      const res = await api.quotesStudio.create({
        text: draft.text,
        content_type: draft.author_name ? "attributed" : "tpa_original",
        author_name: draft.author_name || null,
      });
      add(res.data);
      setDraft({ text: "", author_name: "" });
    } catch (err) {
      setProblem(err.message);
    }
  };
  return (
    <div className="grid gap-3">
      <ol className="space-y-2">
        {block.items.map((item, i) => {
          const q = info[item.quote_id];
          return (
            <li
              key={item.quote_id}
              className={`flex items-start gap-2 rounded-lg border p-2 text-sm ${item.highlight ? "border-gold-300 bg-gold-100/40" : "border-charcoal/10"}`}
            >
              <span className="mt-0.5 w-6 shrink-0 text-xs text-muted tabular-nums">{i + 1}.</span>
              <span className="min-w-0 flex-1">
                {q ? (
                  <>
                    <span className="line-clamp-2">“{q.text}”</span>
                    <span className="text-xs text-muted">
                      {q.attribution_line} ·{" "}
                      <span
                        className={q.status === "published" ? "" : "font-semibold text-gold-700"}
                      >
                        {q.status.replace("_", " ")}
                      </span>{" "}
                      ·{" "}
                      <Link
                        className="underline"
                        to={`/admin/quotes-studio/quotes/${q.id}`}
                        target="_blank"
                      >
                        edit
                      </Link>
                    </span>
                  </>
                ) : (
                  `Quote ${item.quote_id}`
                )}
              </span>
              <button
                type="button"
                aria-pressed={item.highlight}
                aria-label={`Highlight quote ${i + 1}`}
                className="rounded p-1 hover:bg-sage-50"
                onClick={() =>
                  setItems(
                    block.items.map((x, j) => (j === i ? { ...x, highlight: !x.highlight } : x)),
                  )
                }
              >
                <Star
                  aria-hidden
                  className={`size-4 ${item.highlight ? "fill-gold-400 text-gold-700" : ""}`}
                />
              </button>
              <button
                type="button"
                aria-label={`Move quote ${i + 1} up`}
                disabled={i === 0}
                className="rounded p-1 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, -1)}
              >
                <ArrowUp aria-hidden className="size-4" />
              </button>
              <button
                type="button"
                aria-label={`Move quote ${i + 1} down`}
                disabled={i === block.items.length - 1}
                className="rounded p-1 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, 1)}
              >
                <ArrowDown aria-hidden className="size-4" />
              </button>
              <button
                type="button"
                aria-label={`Remove quote ${i + 1}`}
                className="rounded p-1 hover:bg-red-50"
                onClick={() => setItems(block.items.filter((_, j) => j !== i))}
              >
                <X aria-hidden className="size-4" />
              </button>
            </li>
          );
        })}
        {!block.items.length && (
          <li className="text-sm text-muted">
            No quotes yet: add existing ones or write a new one.
          </li>
        )}
      </ol>
      {error && <p className="text-sm text-red-700">{error}</p>}
      {adding ? (
        <div className="grid gap-3 rounded-lg bg-cream/60 p-3">
          <QuotePicker label="Add an existing quote" exclude={ids} onPick={add} />
          <div className="grid gap-2 border-t border-charcoal/10 pt-3">
            <p className="text-sm font-medium">
              Or write a new one (saved as a draft in the library)
            </p>
            <TextAreaField
              label="Quote text"
              rows={2}
              value={draft.text}
              onChange={(e) => setDraft((d) => ({ ...d, text: e.target.value }))}
            />
            <TextField
              label="Author (leave empty for Think Positive Always)"
              value={draft.author_name}
              onChange={(e) => setDraft((d) => ({ ...d, author_name: e.target.value }))}
            />
            {problem && <p className="text-sm text-red-700">{problem}</p>}
            <Button size="sm" variant="secondary" onClick={createNew} disabled={!draft.text.trim()}>
              Create and add
            </Button>
          </div>
          <Button size="sm" variant="secondary" onClick={() => setAdding(false)}>
            Done
          </Button>
        </div>
      ) : (
        <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>
          Add quotes
        </Button>
      )}
    </div>
  );
}
