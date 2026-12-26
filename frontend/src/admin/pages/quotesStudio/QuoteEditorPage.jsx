import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../../components/Fields";
import { fieldError } from "../../components/fieldError";
import { ImageChooser } from "../../components/media/ImageChooser";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { DESIGNATION_OPTIONS, RIGHTS_OPTIONS, TYPE_OPTIONS, VERIFICATION_OPTIONS } from "./labels";
import { QuotesStudioShell } from "./QuotesStudioShell";

const EMPTY = {
  text: "",
  title: "",
  content_type: "tpa_original",
  author_name: "",
  author_designation: "tpa",
  attribution: "",
  source_title: "",
  source_url: "",
  source_date: "",
  language: "en",
  editorial_notes: "",
  verification_status: "not_applicable",
  verification_notes: "",
  rights_status: "tpa_original",
  is_featured: false,
  daily_eligible: false,
  allow_social: false,
  allow_downloads: false,
  reflection: "",
  journal_prompt: "",
  image_id: null,
  image_alt: "",
  audio_url: "",
  audio_transcript: "",
  social_caption: "",
  hashtags: [],
  term_ids: [],
  links: [],
};
const FIELDS = Object.keys(EMPTY);
const LINK_TYPES = [
  { value: "article", label: "Article" },
  { value: "collection", label: "Quote collection" },
  { value: "product", label: "Resource (shop)" },
  { value: "course", label: "Programme" },
  { value: "learning_path", label: "Learning path" },
];

function Section({ title, children, description }) {
  return (
    <section className="rounded-xl border border-charcoal/10 bg-white p-5">
      <h2 className="font-semibold">{title}</h2>
      {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      <div className="mt-4 grid gap-4">{children}</div>
    </section>
  );
}

function TermSelect({ terms, value, onChange }) {
  const groups = [
    ["category", "Categories"],
    ["emotion", "Emotional themes"],
    ["affirmation", "Affirmation categories"],
  ];
  return (
    <div className="grid gap-4 md:grid-cols-3">
      {groups.map(([kind, title]) => (
        <fieldset
          key={kind}
          className="max-h-56 overflow-y-auto rounded-lg border border-charcoal/10 p-3"
        >
          <legend className="px-1 text-sm font-medium">{title}</legend>
          {terms
            .filter((t) => t.kind === kind && t.status === "active")
            .map((t) => (
              <CheckboxField
                key={t.id}
                label={t.name}
                className="py-0.5"
                checked={value.includes(t.id)}
                onChange={() =>
                  onChange(
                    value.includes(t.id) ? value.filter((v) => v !== t.id) : [...value, t.id],
                  )
                }
              />
            ))}
        </fieldset>
      ))}
    </div>
  );
}

function LinksEditor({ links, onChange }) {
  const api = useAdminApi();
  const [type, setType] = useState("article");
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      api.quotesStudio
        .linkTargets(type, q)
        .then((res) => live && setFound(res.data))
        .catch(() => {});
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [api, type, q]);
  return (
    <div>
      <ul className="space-y-1 text-sm">
        {links.map((l, i) => (
          <li
            key={`${l.target_type}-${l.target_id}`}
            className="flex items-center justify-between gap-2 rounded-lg bg-cream/60 px-3 py-2"
          >
            <span>
              {LINK_TYPES.find((t) => t.value === l.target_type)?.label}:{" "}
              {l.title ?? `#${l.target_id}`}{" "}
              {l.status && l.status !== "published" && <StatusBadge status={l.status} />}
            </span>
            <button
              type="button"
              className="text-red-700 hover:underline"
              onClick={() => onChange(links.filter((_, j) => j !== i))}
            >
              Remove
            </button>
          </li>
        ))}
        {!links.length && (
          <li className="text-muted">No recommendations. Only published pages are ever shown.</li>
        )}
      </ul>
      <div className="mt-3 grid gap-2 sm:grid-cols-[12rem_1fr]">
        <SelectField
          label="Type"
          value={type}
          onChange={(e) => setType(e.target.value)}
          options={LINK_TYPES}
        />
        <TextField label="Find" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <ul className="mt-2 max-h-40 overflow-y-auto text-sm">
        {found.map((f) => (
          <li key={f.id}>
            <button
              type="button"
              className="w-full rounded px-2 py-1 text-left hover:bg-sage-50"
              onClick={() =>
                onChange([
                  ...links.filter((l) => !(l.target_type === type && l.target_id === f.id)),
                  {
                    target_type: type,
                    target_id: f.id,
                    title: f.title,
                    status: f.status,
                    label: "",
                  },
                ])
              }
            >
              {f.title} <span className="text-xs text-muted">({f.status})</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function SocialDrafts({ quote }) {
  const api = useAdminApi();
  const notify = useNotify();
  const drafts = useAdminQuery(
    () => api.quotesStudio.socialDrafts({ quote_id: quote.id }),
    [quote.id],
  );
  const create = async (platform) => {
    try {
      await api.quotesStudio.createSocialDraft({ quote_id: quote.id, platform });
      drafts.reload();
    } catch (err) {
      notify(err.message);
    }
  };
  const queue = async (d) => {
    const board =
      d.platform === "pinterest"
        ? window.prompt("Pinterest board id (Admin › Social Publishing lists them)")
        : null;
    try {
      await api.quotesStudio.socialDraftAction(d.id, "queue", board ? { board_id: board } : {});
      notify("Queued in Social Publishing. It posts at the planned time.");
      drafts.reload();
    } catch (err) {
      notify(err.message);
    }
  };
  return (
    <Section
      title="Social drafts"
      description="Drafts never post by themselves: queueing one creates a normal Social Publishing post that you approve here."
    >
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" size="sm" onClick={() => create("instagram")}>
          Instagram draft
        </Button>
        <Button variant="secondary" size="sm" onClick={() => create("pinterest")}>
          Pinterest draft
        </Button>
      </div>
      <ul className="space-y-3 text-sm">
        {(drafts.data ?? []).map((d) => (
          <li key={d.id} className="rounded-lg border border-charcoal/10 p-3">
            <p className="font-medium capitalize">
              {d.platform} ·{" "}
              <StatusBadge
                status={d.status === "queued" ? "scheduled" : d.status}
                label={d.status}
              />
            </p>
            <p className="mt-1 whitespace-pre-line text-muted">{d.caption}</p>
            <p className="mt-1 text-xs">{d.hashtags.join(" ")}</p>
            {d.status === "draft" && (
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => queue(d)} disabled={!d.media_asset_id}>
                  Approve and queue
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={async () => {
                    await api.quotesStudio.socialDraftAction(d.id, "discard");
                    drafts.reload();
                  }}
                >
                  Discard
                </Button>
                {!d.media_asset_id && (
                  <span className="text-xs text-muted">Generate a graphic first.</span>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </Section>
  );
}

const FIELD_LABELS = {
  text: "Text",
  title: "Title",
  author_name: "Author",
  author_designation: "Attribution type",
  attribution: "Attribution note",
  source_title: "Source",
  source_url: "Source link",
  source_date: "Source date",
  rights_status: "Usage rights",
  verification_status: "Verification",
  allow_social: "Social sharing",
  allow_downloads: "Image downloads",
  term_ids: "Categories and themes",
  tag_ids: "Tags",
  links: "Recommended next steps",
};

function show(value) {
  if (value === true) return "yes";
  if (value === false) return "no";
  if (value === null || value === undefined || value === "") return "(empty)";
  if (Array.isArray(value)) return `${value.length} item(s)`;
  return String(value);
}

/** Proposed changes to a live quote: what would change, and who can apply them. */
function PendingChanges({ quote, pending, canApprove, onApply, onDiscard }) {
  return (
    <section
      className="mb-6 rounded-xl border border-gold-300 bg-gold-100/60 p-4 text-sm"
      aria-labelledby="pending-title"
    >
      <h2 id="pending-title" className="font-semibold">
        Proposed changes waiting for approval
      </h2>
      <p className="mt-1 text-muted">
        {quote.pending_by ? `By ${quote.pending_by}` : "Proposed"}
        {quote.pending_at ? `, ${formatDateTime(quote.pending_at)}` : ""}. The site shows the
        approved version until an approver applies them.
      </p>
      <dl className="mt-3 grid gap-2">
        {Object.entries(pending).map(([field, value]) => (
          <div key={field} className="grid gap-1 sm:grid-cols-[10rem_minmax(0,1fr)]">
            <dt className="font-medium">{FIELD_LABELS[field] ?? field.replaceAll("_", " ")}</dt>
            <dd className="break-words">
              <span className="text-muted line-through">{show(quote[field])}</span>{" "}
              <span aria-hidden>→</span> <span className="sr-only">changes to</span>
              <strong>{show(value)}</strong>
            </dd>
          </div>
        ))}
      </dl>
      <div className="mt-3 flex flex-wrap gap-2">
        {canApprove && (
          <Button size="sm" onClick={onApply}>
            Approve and apply
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={onDiscard}>
          Discard proposal
        </Button>
      </div>
    </section>
  );
}

export function QuoteEditorPage() {
  const { id } = useParams();
  const [search] = useSearchParams();
  const isNew = id === "new";
  const api = useAdminApi();
  const loaded = useAdminQuery(
    () => (isNew ? Promise.resolve({ data: null }) : api.quotesStudio.get(id)),
    [id],
  );
  if (loaded.error)
    return <ErrorState title="We couldn't load this quote" onRetry={loaded.reload} />;
  if (!isNew && !loaded.data)
    return (
      <p role="status" className="text-muted">
        Loading…
      </p>
    );
  const type = search.get("type");
  const initial = isNew
    ? { ...EMPTY, ...(type === "affirmation" ? { content_type: "affirmation" } : {}) }
    : Object.fromEntries(
        FIELDS.map((f) => {
          // Continue editing a proposal: start from the proposed values where there are any.
          const pending = loaded.data.pending_changes ?? {};
          return [f, (f in pending ? pending[f] : loaded.data[f]) ?? EMPTY[f]];
        }),
      );
  return (
    <QuoteEditor
      key={isNew ? `new-${type}` : `${loaded.data.id}-${loaded.data.lock_version}`}
      isNew={isNew}
      initial={initial}
      loaded={loaded}
    />
  );
}

function QuoteEditor({ isNew, initial, loaded }) {
  const api = useAdminApi();
  const notify = useNotify();
  const navigate = useNavigate();
  const terms = useAdminQuery(() => api.quotesStudio.terms(), []);
  const [form, setForm] = useState(initial);
  const [error, setError] = useState(null);
  const [dups, setDups] = useState({ exact: [], near: [] });
  const [revisions, setRevisions] = useState(null);
  const quote = loaded.data;

  useEffect(() => {
    if (!form?.text?.trim()) return undefined;
    const t = setTimeout(() => {
      api.quotesStudio
        .check(form.text, quote?.id)
        .then((res) => setDups(res.data))
        .catch(() => {});
    }, 400);
    return () => clearTimeout(t);
  }, [api, form?.text, quote?.id]);

  const can = quote?.can ?? {};
  const set = (key) => (e) =>
    setForm((f) => ({
      ...f,
      [key]: e?.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e,
    }));
  const house = form && (form.author_designation === "tpa" || form.content_type === "tpa_original");
  const payload = useMemo(() => {
    if (!form) return null;
    const out = {
      ...form,
      links: form.links.map(({ target_type, target_id, label }) => ({
        target_type,
        target_id,
        label: label ?? "",
      })),
    };
    out.hashtags =
      typeof form.hashtags === "string"
        ? form.hashtags.split(/[\s,]+/).filter(Boolean)
        : form.hashtags;
    for (const k of ["source_url", "audio_url", "author_name"]) if (!out[k]) out[k] = null;
    return out;
  }, [form]);

  const save = async () => {
    setError(null);
    try {
      if (isNew) {
        const res = await api.quotesStudio.create(payload);
        notify("Quote created as a draft.");
        navigate(`/admin/quotes-studio/quotes/${res.data.id}`, { replace: true });
      } else {
        const res = await api.quotesStudio.update(quote.id, {
          ...payload,
          lock_version: quote.lock_version,
        });
        loaded.setData(res.data);
        notify("Saved.");
      }
    } catch (err) {
      setError(err);
    }
  };
  const act = async (action, body) => {
    setError(null);
    try {
      const res = await api.quotesStudio.action(quote.id, action, body);
      if (action === "duplicate") navigate(`/admin/quotes-studio/quotes/${res.data.id}`);
      else loaded.setData(res.data);
      notify("Done.");
    } catch (err) {
      setError(err);
    }
  };

  const problems = quote?.publish_problems ?? [];
  const details = error?.details?.quote;
  const pending = quote?.pending_changes ?? null;
  const live = quote && ["published", "scheduled"].includes(quote.status);
  return (
    <QuotesStudioShell
      title={isNew ? "New quote" : `Quote ${quote.id}`}
      description={
        isNew
          ? "Saved as a draft. Publishing needs editorial approval (and, for third-party quotes, a reviewed attribution and rights)."
          : `${quote.type_label} · ${quote.attribution_line}`
      }
      actions={
        !isNew && (
          <>
            <StatusBadge status={quote.status} label={quote.status.replace("_", " ")} />
            {quote.status === "published" && (
              <a
                className="text-sm font-semibold text-sage-700 hover:underline"
                href={quote.permalink}
                target="_blank"
                rel="noreferrer"
              >
                View page
              </a>
            )}
          </>
        )
      }
    >
      {error && (
        <div role="alert" className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
          <p className="font-medium">{error.message}</p>
          {Array.isArray(details) && (
            <ul className="mt-1 list-disc pl-5">
              {details.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {pending && (
        <PendingChanges
          quote={quote}
          pending={pending}
          canApprove={can.approve}
          onApply={() => act("apply-changes")}
          onDiscard={() => act("discard-changes")}
        />
      )}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="grid gap-6">
          <Section title="The quote">
            <TextAreaField
              label="Text"
              rows={4}
              required
              value={form.text}
              onChange={set("text")}
              error={fieldError(error, "text")}
              hint="Exactly as written. Quotation marks are added on the site."
            />
            {(dups.exact.length > 0 || dups.near.length > 0) && (
              <div className="rounded-lg bg-gold-100/60 p-3 text-sm">
                {dups.exact.length > 0 && <p className="font-medium">Already in the library:</p>}
                {dups.exact.map((d) => (
                  <p key={d.id}>
                    <Link className="underline" to={`/admin/quotes-studio/quotes/${d.id}`}>
                      “{d.text}”
                    </Link>{" "}
                    — {d.attribution_line} ({d.status}
                    {d.verified ? ", verified" : ""})
                  </p>
                ))}
                {dups.near.length > 0 && (
                  <p className="mt-2 font-medium">Similar quotes (check, nothing is merged):</p>
                )}
                {dups.near.map((d) => (
                  <p key={d.id}>
                    <Link className="underline" to={`/admin/quotes-studio/quotes/${d.id}`}>
                      “{d.text}”
                    </Link>{" "}
                    — {d.attribution_line}
                  </p>
                ))}
              </div>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <SelectField
                label="Type"
                value={form.content_type}
                onChange={set("content_type")}
                options={TYPE_OPTIONS}
              />
              <TextField
                label="Short title (optional)"
                value={form.title}
                onChange={set("title")}
                maxLength={160}
              />
            </div>
            <TextAreaField
              label="Reflection (optional)"
              rows={3}
              value={form.reflection}
              onChange={set("reflection")}
              hint="Your own words: shown on the quote's page and in newsletters."
            />
            <TextAreaField
              label="Journal prompt (optional)"
              rows={2}
              value={form.journal_prompt}
              onChange={set("journal_prompt")}
            />
          </Section>

          <Section
            title="Attribution and source"
            description="Never guess an author or a source. Unknown stays unknown."
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <SelectField
                label="Author"
                value={house ? "tpa" : form.author_designation}
                onChange={set("author_designation")}
                options={DESIGNATION_OPTIONS}
                disabled={form.content_type === "tpa_original"}
              />
              {!house && form.author_designation !== "unknown" && (
                <TextField
                  label="Author name"
                  value={form.author_name ?? ""}
                  onChange={set("author_name")}
                  error={fieldError(error, "author_name")}
                />
              )}
            </div>
            {!house && (
              <>
                <TextField
                  label="Attribution detail"
                  value={form.attribution}
                  onChange={set("attribution")}
                  hint="e.g. “from a 1963 speech” or “translated by …”"
                />
                <div className="grid gap-4 sm:grid-cols-3">
                  <TextField
                    label="Source"
                    value={form.source_title}
                    onChange={set("source_title")}
                    className="sm:col-span-2"
                  />
                  <TextField
                    label="Date (if known)"
                    value={form.source_date}
                    onChange={set("source_date")}
                    placeholder="1963 or 1963-08-28"
                    error={fieldError(error, "source_date")}
                  />
                </div>
                <TextField
                  label="Source link"
                  type="url"
                  value={form.source_url ?? ""}
                  onChange={set("source_url")}
                  error={fieldError(error, "source_url")}
                />
              </>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <SelectField
                label="Attribution check"
                value={form.verification_status}
                onChange={set("verification_status")}
                options={VERIFICATION_OPTIONS}
              />
              <SelectField
                label="Usage rights"
                value={form.rights_status}
                onChange={set("rights_status")}
                options={RIGHTS_OPTIONS}
                error={fieldError(error, "rights_status")}
              />
            </div>
            <TextAreaField
              label="Verification notes"
              rows={2}
              value={form.verification_notes}
              onChange={set("verification_notes")}
              hint="Where you checked the attribution; review notes are added here."
            />
            <TextAreaField
              label="Editorial notes (private)"
              rows={2}
              value={form.editorial_notes}
              onChange={set("editorial_notes")}
            />
          </Section>

          <Section title="Categories and themes">
            {terms.data ? (
              <TermSelect
                terms={terms.data}
                value={form.term_ids}
                onChange={(v) => setForm((f) => ({ ...f, term_ids: v }))}
              />
            ) : (
              <p className="text-muted">Loading…</p>
            )}
          </Section>

          <Section
            title="Image and audio"
            description="Designed graphics come from Image Studio. The alt text describes the design only: the quote is already in the page text."
          >
            <ImageChooser
              label="Quote image"
              mediaId={form.image_id}
              onChange={(mid) => setForm((f) => ({ ...f, image_id: mid ?? null }))}
            />
            <TextField
              label="Image alt text"
              value={form.image_alt}
              onChange={set("image_alt")}
              maxLength={300}
              hint="e.g. “Cream paper card with a sage sprig”"
            />
            {form.content_type === "affirmation" && (
              <>
                <TextField
                  label="Audio (optional)"
                  value={form.audio_url ?? ""}
                  onChange={set("audio_url")}
                  hint="A site path or https address. Never autoplays."
                  error={fieldError(error, "audio_url")}
                />
                <TextAreaField
                  label="Transcript"
                  rows={3}
                  value={form.audio_transcript}
                  onChange={set("audio_transcript")}
                  error={fieldError(error, "audio_transcript")}
                />
              </>
            )}
            {!isNew && quote.images?.length > 0 && (
              <ul className="grid grid-cols-3 gap-2">
                {quote.images.slice(0, 9).map((img) => (
                  <li key={img.media_id} className="text-xs">
                    {img.url && (
                      <img
                        src={img.url}
                        alt=""
                        className="aspect-[4/5] w-full rounded object-cover"
                        loading="lazy"
                      />
                    )}
                    <span>
                      {img.size_key} · {img.template}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <Section
            title="Recommended next steps"
            description="Shown on the quote's page. Keep it helpful, never pushy."
          >
            <LinksEditor
              links={form.links}
              onChange={(links) => setForm((f) => ({ ...f, links }))}
            />
          </Section>

          <Section title="Social caption">
            <TextAreaField
              label="Caption"
              rows={3}
              value={form.social_caption}
              onChange={set("social_caption")}
            />
            <TextField
              label="Hashtags"
              value={Array.isArray(form.hashtags) ? form.hashtags.join(" ") : form.hashtags}
              onChange={(e) => setForm((f) => ({ ...f, hashtags: e.target.value }))}
              hint="Separated by spaces, e.g. #gratitude #mindset"
            />
          </Section>
          {!isNew && quote.status === "published" && <SocialDrafts quote={quote} />}
        </div>

        <aside className="grid content-start gap-4">
          <Section title="Publishing">
            <CheckboxField
              label="Featured"
              checked={form.is_featured}
              onChange={set("is_featured")}
            />
            <CheckboxField
              label="Eligible for Quote / Affirmation of the Day"
              checked={form.daily_eligible}
              onChange={set("daily_eligible")}
            />
            <CheckboxField
              label="Eligible for social sharing"
              checked={form.allow_social}
              onChange={set("allow_social")}
              hint="Only when the rights allow it."
            />
            <CheckboxField
              label="Allow image downloads"
              checked={form.allow_downloads}
              onChange={set("allow_downloads")}
              hint="Only when the rights allow it."
            />
            {live && !can.approve && (
              <p className="text-xs text-muted">
                This quote is live. Your changes are saved as a proposal; the site keeps the
                approved version until an approver applies them.
              </p>
            )}
            <Button onClick={save}>
              {isNew ? "Create draft" : live && !can.approve ? "Propose changes" : "Save"}
            </Button>
            {!isNew && (
              <div className="grid gap-2 border-t border-charcoal/10 pt-3 text-sm">
                <p>
                  Review: <strong>{quote.approval_status.replace("_", " ")}</strong>
                  {quote.reviewer && ` by ${quote.reviewer}, ${formatDateTime(quote.reviewed_at)}`}
                </p>
                {problems.length > 0 && (
                  <ul className="list-disc pl-5 text-xs text-muted">
                    {problems.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                )}
                {quote.status === "draft" && can.submit && (
                  <Button variant="secondary" size="sm" onClick={() => act("submit")}>
                    Submit for review
                  </Button>
                )}
                {can.approve && quote.approval_status !== "approved" && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      act("approve", { note: window.prompt("Review note (optional)") ?? "" })
                    }
                  >
                    Approve
                  </Button>
                )}
                {can.approve && live && !pending && quote.approval_status === "approved" && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      window.confirm(
                        "Withdraw approval? The quote leaves the site straight away and its graphics stop being public.",
                      ) && act("request-changes", { note: window.prompt("Why?") ?? "" })
                    }
                  >
                    Withdraw approval
                  </Button>
                )}
                {can.approve && quote.status === "in_review" && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      act("request-changes", { note: window.prompt("What needs changing?") ?? "" })
                    }
                  >
                    Request changes
                  </Button>
                )}
                {can.publish && ["draft", "in_review"].includes(quote.status) && (
                  <>
                    <Button size="sm" onClick={() => act("publish")} disabled={problems.length > 0}>
                      Publish now
                    </Button>
                    <label className="text-xs">
                      Or schedule
                      <input
                        type="datetime-local"
                        className="mt-1 block w-full rounded border border-charcoal/20 px-2 py-1"
                        onChange={(e) =>
                          e.target.value &&
                          act("publish", { publish_at: new Date(e.target.value).toISOString() })
                        }
                        disabled={problems.length > 0}
                      />
                    </label>
                  </>
                )}
                {can.unpublish && ["published", "scheduled"].includes(quote.status) && (
                  <Button variant="secondary" size="sm" onClick={() => act("unpublish")}>
                    Unpublish
                  </Button>
                )}
                {can.archive && quote.status !== "archived" && (
                  <Button variant="secondary" size="sm" onClick={() => act("archive")}>
                    Archive
                  </Button>
                )}
                {can.archive && quote.status === "archived" && (
                  <Button variant="secondary" size="sm" onClick={() => act("restore")}>
                    Restore
                  </Button>
                )}
                <Button variant="secondary" size="sm" onClick={() => act("duplicate")}>
                  Duplicate
                </Button>
                {can.seo && (
                  <CheckboxField
                    label="Index this quote's page in search engines"
                    hint="Off by default: only for quotes with real editorial value (reflection, context)."
                    checked={quote.indexable}
                    onChange={async (e) => {
                      try {
                        const res = await api.quotesStudio.update(quote.id, {
                          indexable: e.target.checked,
                          lock_version: quote.lock_version,
                        });
                        loaded.setData(res.data);
                      } catch (err) {
                        setError(err);
                      }
                    }}
                  />
                )}
                {can.delete && !quote.first_published_at && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={async () => {
                      if (!window.confirm("Delete this draft quote?")) return;
                      try {
                        await api.quotesStudio.remove(quote.id);
                        navigate("/admin/quotes-studio/quotes");
                      } catch (err) {
                        setError(err);
                      }
                    }}
                  >
                    Delete draft
                  </Button>
                )}
              </div>
            )}
          </Section>
          {!isNew && (
            <Section title="Used in">
              {quote.collections.length ? (
                <ul className="text-sm">
                  {quote.collections.map((c) => (
                    <li key={c.id}>
                      <Link className="hover:underline" to={`/admin/quotes/${c.id}/edit`}>
                        {c.title}
                      </Link>{" "}
                      <span className="text-xs text-muted">
                        ({c.status}
                        {c.source === "extracted" ? ", extracted" : ""})
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">Not in a collection yet.</p>
              )}
              {quote.daily.length > 0 && (
                <p className="text-sm">
                  Daily: {quote.daily.map((d) => `${d.day} (${d.kind})`).join(", ")}
                </p>
              )}
              <Link
                className="text-sm font-semibold text-sage-700 hover:underline"
                to={`/admin/quotes-studio/images?quotes=${quote.id}`}
              >
                Create graphics
              </Link>
            </Section>
          )}
          {!isNew && can.revisions && (
            <Section title="Revisions">
              {revisions === null ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={async () =>
                    setRevisions((await api.quotesStudio.revisions(quote.id)).data)
                  }
                >
                  Show history
                </Button>
              ) : (
                <ul className="max-h-64 space-y-2 overflow-y-auto text-xs">
                  {revisions.map((r) => (
                    <li key={r.version} className="flex items-start justify-between gap-2">
                      <span>
                        v{r.version} · {formatDateTime(r.created_at)} · {r.created_by ?? "system"}
                        <br />
                        <span className="text-muted">{r.note}</span>
                      </span>
                      {can.restore && (
                        <button
                          type="button"
                          className="text-sage-700 hover:underline"
                          onClick={async () => {
                            const res = await api.quotesStudio.restoreRevision(quote.id, r.version);
                            loaded.setData(res.data);
                            setRevisions(null);
                            notify("Revision restored.");
                          }}
                        >
                          Restore
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          )}
        </aside>
      </div>
    </QuotesStudioShell>
  );
}
