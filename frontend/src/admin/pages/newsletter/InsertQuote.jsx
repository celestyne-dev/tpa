import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, TextAreaField } from "../../components/Fields";
import { Modal } from "../../components/Modal";
import { QuotePicker } from "../quotesStudio/QuotePicker";

/**
 * Inserts a library quote or affirmation into a newsletter as ordinary email blocks
 * (quote, optional graphic, reflection, journal prompt, link). Nothing is sent and no
 * schedule changes: it only edits this draft.
 */
export function InsertQuote({ onInsert, disabled }) {
  const api = useAdminApi();
  const [open, setOpen] = useState(false);
  const [quote, setQuote] = useState(null);
  const [opts, setOpts] = useState({ image: true, link: true, reflection: "", prompt: "" });
  const choose = async (item) => {
    const res = await api.quotesStudio.get(item.id);
    setQuote(res.data);
    setOpts({
      image: Boolean(res.data.image_id),
      link: true,
      reflection: res.data.reflection ?? "",
      prompt: res.data.journal_prompt ?? "",
    });
  };
  const insert = () => {
    const blocks = [
      {
        type: "quote",
        text: quote.text,
        cite: quote.attribution_line === "Author unknown" ? "" : quote.attribution_line,
      },
    ];
    if (opts.image && quote.image_id)
      blocks.push({
        type: "image",
        media_id: quote.image_id,
        alt: quote.image_alt || "",
        align: "center",
      });
    if (opts.reflection.trim()) blocks.push({ type: "paragraph", text: opts.reflection.trim() });
    if (opts.prompt.trim())
      blocks.push({
        type: "callout",
        tone: "tip",
        title: "Journal prompt",
        text: opts.prompt.trim(),
      });
    if (opts.link) {
      const collection = quote.collections.find((c) => c.status === "published");
      blocks.push({
        type: "button",
        label: collection ? "Read the collection" : "More inspiration",
        href: collection
          ? `/quotes/${collection.slug}`
          : quote.status === "published"
            ? quote.permalink
            : "/quotes",
        style: "secondary",
        align: "center",
      });
    }
    onInsert(blocks);
    setOpen(false);
    setQuote(null);
  };
  return (
    <>
      <Button size="sm" variant="secondary" disabled={disabled} onClick={() => setOpen(true)}>
        Insert a quote or affirmation
      </Button>
      {open && (
        <Modal
          open
          title="Insert from Quotes Studio"
          onClose={() => setOpen(false)}
          size="lg"
          footer={quote && <Button onClick={insert}>Insert into the newsletter</Button>}
        >
          {!quote ? (
            <QuotePicker
              status="published"
              onPick={choose}
              label="Find a published quote or affirmation"
            />
          ) : (
            <div className="grid gap-3 text-sm">
              <blockquote className="rounded-lg bg-cream/60 p-3 font-serif text-lg">
                “{quote.text}”{" "}
                <span className="block text-sm not-italic">— {quote.attribution_line}</span>
              </blockquote>
              <CheckboxField
                label="Include its graphic"
                checked={opts.image}
                disabled={!quote.image_id}
                onChange={(e) => setOpts((o) => ({ ...o, image: e.target.checked }))}
              />
              <CheckboxField
                label="Add a link to its collection (or quote page)"
                checked={opts.link}
                onChange={(e) => setOpts((o) => ({ ...o, link: e.target.checked }))}
              />
              <TextAreaField
                label="Your reflection (optional)"
                rows={3}
                value={opts.reflection}
                onChange={(e) => setOpts((o) => ({ ...o, reflection: e.target.value }))}
              />
              <TextAreaField
                label="Journal prompt (optional)"
                rows={2}
                value={opts.prompt}
                onChange={(e) => setOpts((o) => ({ ...o, prompt: e.target.value }))}
              />
              <button
                type="button"
                className="justify-self-start text-sage-700 hover:underline"
                onClick={() => setQuote(null)}
              >
                Choose another
              </button>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
