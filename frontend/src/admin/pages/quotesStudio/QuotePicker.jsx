import { useEffect, useState } from "react";
import { useAdminApi } from "../../adminApiContext";

/** Search the quote library and pick one (used by collections, daily content, newsletters). */
export function QuotePicker({ onPick, kind, status, label = "Find a quote", exclude = [] }) {
  const api = useAdminApi();
  const [q, setQ] = useState("");
  const [items, setItems] = useState([]);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      api.quotesStudio
        .list({ q: q || undefined, kind, status, page_size: 12 })
        .then((res) => live && setItems(res.data))
        .catch(() => live && setItems([]));
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [api, q, kind, status]);
  return (
    <div>
      <label className="text-sm font-medium">
        {label}
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Words, author or title"
          className="mt-1 block min-h-10 w-full rounded-lg border border-charcoal/20 bg-white px-3"
        />
      </label>
      <ul className="mt-2 max-h-72 divide-y divide-charcoal/10 overflow-y-auto rounded-lg border border-charcoal/10 bg-white">
        {items
          .filter((i) => !exclude.includes(i.id))
          .map((i) => (
            <li key={i.id}>
              <button
                type="button"
                className="w-full px-3 py-2 text-left text-sm hover:bg-sage-50"
                onClick={() => onPick(i)}
              >
                <span className="line-clamp-2">“{i.text}”</span>
                <span className="text-xs text-muted">
                  {i.attribution_line} · {i.status.replace("_", " ")}
                </span>
              </button>
            </li>
          ))}
        {items.length === 0 && <li className="px-3 py-2 text-sm text-muted">No quotes found.</li>}
      </ul>
    </div>
  );
}
