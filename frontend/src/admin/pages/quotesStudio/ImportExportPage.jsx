import { useState } from "react";
import { Link } from "react-router";
import { Button, ButtonLink } from "@/components/ui/Button";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const TEMPLATES = [
  ["quote-library-quotes.csv", "Individual quotes (CSV)"],
  ["quote-library-quotes.json", "Individual quotes (JSON)"],
  ["quote-library-collection.md", "Quote collection (Markdown)"],
  ["quote-library-collection.zip", "Complete collection package (ZIP)"],
  ["quote-library-affirmations.csv", "Affirmations (CSV)"],
  ["quote-library-affirmations.json", "Affirmations (JSON)"],
  ["daily-quote-schedule-2027-01.csv", "Monthly Quote of the Day (CSV)"],
  ["daily-affirmation-schedule-2027-01.json", "Monthly Affirmation of the Day (JSON)"],
  ["quote-images-bulk.csv", "Quote image bulk-generation package (CSV)"],
  ["quote-image-template.json", "Reusable image template (JSON)"],
  ["quote-library-emotion-collection.json", "Emotion-based collection (JSON)"],
  ["quote-library-tpa-originals.json", "Original TPA quote package (JSON)"],
];

function Extraction() {
  const api = useAdminApi();
  const notify = useNotify();
  const collections = useAdminQuery(
    () => api.articles.list({ content_type: "quotes", page_size: 100 }),
    [],
  );
  const [open, setOpen] = useState(null);
  const [report, setReport] = useState(null);
  const [chosen, setChosen] = useState([]);
  const [ambiguous, setAmbiguous] = useState(false);
  const analyse = async (id) => {
    setOpen(id);
    setReport((await api.quotesStudio.analyseCollection(id)).data);
  };
  const download = async () => {
    try {
      const res = await api.quotesStudio.extraction({
        collection_ids: chosen,
        include_ambiguous: ambiguous,
      });
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "extracted-quotes.json";
      a.click();
      URL.revokeObjectURL(a.href);
      notify(`${res.data.items.length} quote(s) proposed. Review the file, then import it.`);
    } catch (err) {
      notify(err.message);
    }
  };
  return (
    <section className="rounded-xl border border-charcoal/10 bg-white p-5">
      <h2 className="font-semibold">Extract quotes from existing collections</h2>
      <p className="mt-1 max-w-3xl text-sm text-muted">
        A read-only analysis: numbered-list lines that end with “— Author” are proposed as quotes;
        instructions, key points and exercises are skipped; lines without an attribution are flagged
        for review. Nothing changes until you import the reviewed file (with a preview, duplicate
        checks and undo). Existing collections are never modified, and running it again reuses
        records already created.
      </p>
      <ul className="mt-4 max-h-80 divide-y divide-charcoal/10 overflow-y-auto rounded-lg border border-charcoal/10 text-sm">
        {(collections.data ?? []).map((c) => (
          <li key={c.id} className="flex items-center gap-3 px-3 py-2">
            <input
              type="checkbox"
              aria-label={`Include ${c.title}`}
              checked={chosen.includes(c.id)}
              onChange={() =>
                setChosen((v) => (v.includes(c.id) ? v.filter((x) => x !== c.id) : [...v, c.id]))
              }
            />
            <span className="flex-1">
              {c.title} <span className="text-xs text-muted">({c.status})</span>
            </span>
            <button
              type="button"
              className="text-sage-700 hover:underline"
              onClick={() => analyse(c.id)}
            >
              Analyse
            </button>
          </li>
        ))}
      </ul>
      {report && open && (
        <div className="mt-4 rounded-lg bg-cream/60 p-3 text-sm">
          <p className="font-medium">
            {report.collection.title}: {report.counts.quotes} quotes, {report.counts.ambiguous} to
            review, {report.counts.instructions} instructions skipped,{" "}
            {report.counts.already_in_library} already in the library.
          </p>
          <ol className="mt-2 max-h-64 list-decimal space-y-1 overflow-y-auto pl-6">
            {report.candidates.map((c) => (
              <li
                key={`${c.block}-${c.item}`}
                className={
                  c.verdict === "instruction"
                    ? "text-muted line-through"
                    : c.verdict === "ambiguous"
                      ? "text-gold-700"
                      : ""
                }
              >
                {c.text} {c.author && <em>— {c.author}</em>}{" "}
                <span className="text-xs">
                  ({c.reason}
                  {c.existing_quote_id ? `, already quote ${c.existing_quote_id}` : ""})
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <CheckboxField
          label="Include lines without an attribution (flagged for review)"
          checked={ambiguous}
          onChange={(e) => setAmbiguous(e.target.checked)}
        />
        <Button onClick={download} disabled={!chosen.length}>
          Download reviewable file
        </Button>
        <ButtonLink variant="secondary" to="/admin/studio/import?kind=quote_library">
          Import it
        </ButtonLink>
      </div>
    </section>
  );
}

function DesignTemplates() {
  const api = useAdminApi();
  const notify = useNotify();
  const templates = useAdminQuery(() => api.quotesStudio.imageTemplates({ archived: "true" }), []);
  const importFile = async (file) => {
    try {
      await api.quotesStudio.importImageTemplate(JSON.parse(await file.text()));
      notify("Design template imported.");
      templates.reload();
    } catch (err) {
      notify(err.message || "That isn't a design template file.");
    }
  };
  return (
    <section className="rounded-xl border border-charcoal/10 bg-white p-5">
      <h2 className="font-semibold">Design templates</h2>
      <ul className="mt-3 divide-y divide-charcoal/10 text-sm">
        {(templates.data ?? []).map((t) => (
          <li key={t.id} className="flex flex-wrap items-center gap-3 py-2">
            <span className="flex-1">
              {t.name} {t.system && <span className="text-xs text-muted">(built-in)</span>}{" "}
              {t.status === "archived" && <span className="text-xs text-muted">(archived)</span>}
            </span>
            <a
              className="text-sage-700 hover:underline"
              href={api.quotesStudio.imageTemplateExportUrl(t.id)}
            >
              Export
            </a>
            {!t.system && (
              <>
                <button
                  type="button"
                  className="text-sage-700 hover:underline"
                  onClick={async () => {
                    await api.quotesStudio.imageTemplateAction(t.id, "duplicate");
                    templates.reload();
                  }}
                >
                  Duplicate
                </button>
                <button
                  type="button"
                  className="text-sage-700 hover:underline"
                  onClick={async () => {
                    await api.quotesStudio.imageTemplateAction(
                      t.id,
                      t.status === "archived" ? "restore" : "archive",
                    );
                    templates.reload();
                  }}
                >
                  {t.status === "archived" ? "Restore" : "Archive"}
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
      <label className="mt-3 inline-block text-sm font-semibold text-sage-700">
        Import a template (.json)
        <input
          type="file"
          accept="application/json,.json"
          className="sr-only"
          onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])}
        />
      </label>
    </section>
  );
}

export function QuoteImportExportPage() {
  const api = useAdminApi();
  return (
    <QuotesStudioShell
      title="Import & export"
      description="Bulk imports run through Publishing Studio: preview, validation, duplicate checks, drafts only, history and undo."
    >
      <div className="grid gap-6">
        <section className="rounded-xl border border-charcoal/10 bg-white p-5">
          <h2 className="font-semibold">Import</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            <ButtonLink to="/admin/studio/import?kind=quote_library">
              Quotes, affirmations, collections
            </ButtonLink>
            <ButtonLink variant="secondary" to="/admin/studio/import?kind=daily_schedule">
              Daily schedule
            </ButtonLink>
            <ButtonLink variant="secondary" to="/admin/studio/import?kind=quotes">
              Older format (tpa.quotes/1 → collections)
            </ButtonLink>
          </div>
          <h3 className="mt-5 text-sm font-semibold">Downloadable templates</h3>
          <ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
            {TEMPLATES.map(([file, text]) => (
              <li key={file}>
                <a className="text-sage-700 hover:underline" href={api.imports.templateUrl(file)}>
                  {text}
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-muted">
            All fields and limits: docs/quotes-studio/IMPORT-FORMATS.md (also in the Help section of
            each template).
          </p>
        </section>
        <section className="rounded-xl border border-charcoal/10 bg-white p-5">
          <h2 className="font-semibold">Export</h2>
          <p className="mt-1 text-sm text-muted">
            Simplified quote lists (one row per quote) are different from complete collection
            packages (the whole collection in order). Exports never include customer or account
            data.
          </p>
          <ul className="mt-3 grid gap-1 text-sm sm:grid-cols-2">
            {[
              ["quotes.csv", "All quotes (CSV, simplified)"],
              ["quotes.json", "All quotes (JSON, re-importable)"],
              ["affirmations.csv", "Affirmations (CSV)"],
              ["affirmations.json", "Affirmations (JSON)"],
              ["daily.csv", "Daily schedule (CSV)"],
              ["daily.json", "Daily schedule (JSON)"],
            ].map(([what, text]) => (
              <li key={what}>
                <a
                  className="text-sage-700 hover:underline"
                  href={api.quotesStudio.exportUrl(what)}
                >
                  {text}
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-sm">
            Complete collection packages (Markdown, JSON or ZIP with images): open a collection in{" "}
            <Link className="text-sage-700 hover:underline" to="/admin/quotes">
              Quote collections
            </Link>{" "}
            and use Export, or the links in the editor's Quotes Studio panel. Quote image ZIPs are
            on each{" "}
            <Link className="text-sage-700 hover:underline" to="/admin/quotes-studio/jobs">
              image job
            </Link>
            .
          </p>
        </section>
        <Extraction />
        <DesignTemplates />
      </div>
    </QuotesStudioShell>
  );
}
