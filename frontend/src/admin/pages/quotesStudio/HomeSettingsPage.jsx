import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const LISTS = new Set([
  "featured",
  "latest",
  "popular",
  "affirmations",
  "pictures",
  "morning",
  "evening",
  "random",
]);

/** The /quotes and /affirmations landing pages: order, titles, counts, layouts. */
export function QuoteHomeSettingsPage() {
  const api = useAdminApi();
  const [page, setPage] = useState("quotes");
  const cfg = useAdminQuery(() => api.quotesStudio.home(page), [page]);
  if (cfg.error) return <ErrorState title="We couldn't load the settings" onRetry={cfg.reload} />;
  return (
    <QuotesStudioShell
      title="Quotes pages"
      description="Sections with nothing to show are hidden automatically. A CMS page published at /quotes or /affirmations still replaces the built-in page."
    >
      <div className="mb-4 flex gap-2">
        {[
          ["quotes", "/quotes"],
          ["affirmations", "/affirmations"],
        ].map(([k, t]) => (
          <button
            key={k}
            type="button"
            aria-pressed={page === k}
            className={`rounded-full px-3 py-1.5 text-sm ${page === k ? "bg-charcoal text-white" : "bg-white hover:bg-sage-50"}`}
            onClick={() => setPage(k)}
          >
            {t}
          </button>
        ))}
      </div>
      {cfg.data && !cfg.loading ? (
        <HomeForm key={page} page={page} initial={cfg.data} />
      ) : (
        <p role="status" className="text-muted">
          Loading…
        </p>
      )}
    </QuotesStudioShell>
  );
}

function HomeForm({ page, initial }) {
  const api = useAdminApi();
  const notify = useNotify();
  const [form, setForm] = useState(initial);
  const update = (i, patch) =>
    setForm((f) => ({
      ...f,
      sections: f.sections.map((s, j) => (j === i ? { ...s, ...patch } : s)),
    }));
  const move = (i, d) =>
    setForm((f) => {
      const s = [...f.sections];
      const [x] = s.splice(i, 1);
      s.splice(i + d, 0, x);
      return { ...f, sections: s };
    });
  const save = async () => {
    try {
      const res = await api.quotesStudio.saveHome(page, form);
      setForm(res.data);
      notify("Saved. The pages update after the next site rebuild (queued now).");
    } catch (err) {
      notify(err.message);
    }
  };
  return (
    <>
      <section className="mb-6 grid gap-3 rounded-xl border border-charcoal/10 bg-white p-4">
        <h2 className="font-semibold">Introduction</h2>
        <TextField
          label="Small label"
          value={form.hero.eyebrow}
          onChange={(e) => setForm((f) => ({ ...f, hero: { ...f.hero, eyebrow: e.target.value } }))}
        />
        <TextField
          label="Title"
          value={form.hero.title}
          onChange={(e) => setForm((f) => ({ ...f, hero: { ...f.hero, title: e.target.value } }))}
        />
        <TextAreaField
          label="Text"
          rows={2}
          value={form.hero.text}
          onChange={(e) => setForm((f) => ({ ...f, hero: { ...f.hero, text: e.target.value } }))}
        />
      </section>
      <ol className="grid gap-2">
        {form.sections.map((s, i) => (
          <li
            key={s.key}
            className="grid items-end gap-3 rounded-xl border border-charcoal/10 bg-white p-3 sm:grid-cols-[auto_minmax(0,1fr)_7rem_9rem_auto]"
          >
            <CheckboxField
              label={`Show (${s.key})`}
              checked={s.enabled}
              onChange={(e) => update(i, { enabled: e.target.checked })}
            />
            <TextField
              label="Title"
              value={s.title}
              onChange={(e) => update(i, { title: e.target.value })}
            />
            <TextField
              label="Items"
              type="number"
              min={1}
              max={48}
              value={s.count}
              onChange={(e) => update(i, { count: Number(e.target.value) })}
            />
            <SelectField
              label="Layout"
              value={s.layout}
              onChange={(e) => update(i, { layout: e.target.value })}
              options={[
                { value: "grid", label: "Grid" },
                { value: "carousel", label: "Carousel" },
              ]}
              disabled={!LISTS.has(s.key)}
            />
            <span className="flex gap-1">
              <button
                type="button"
                aria-label={`Move ${s.title} up`}
                disabled={i === 0}
                className="rounded px-2 py-2 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, -1)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`Move ${s.title} down`}
                disabled={i === form.sections.length - 1}
                className="rounded px-2 py-2 hover:bg-sage-50 disabled:opacity-30"
                onClick={() => move(i, 1)}
              >
                ↓
              </button>
            </span>
            {LISTS.has(s.key) && (
              <TextField
                className="sm:col-span-5"
                label="Hand-picked quote ids (optional, comma-separated; otherwise automatic)"
                value={s.ids.join(", ")}
                onChange={(e) => {
                  const ids = e.target.value
                    .split(",")
                    .map((v) => Number(v.trim()))
                    .filter(Boolean);
                  update(i, { ids, mode: ids.length ? "manual" : "auto" });
                }}
              />
            )}
          </li>
        ))}
      </ol>
      <Button className="mt-4" onClick={save}>
        Save
      </Button>
    </>
  );
}
