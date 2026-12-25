import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../../components/Fields";
import { ImageChooser } from "../../components/media/ImageChooser";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotePicker } from "./QuotePicker";
import { QuotesStudioShell } from "./QuotesStudioShell";

const clone = (v) => JSON.parse(JSON.stringify(v));

function Color({ label, value, onChange }) {
  return (
    <label className="flex items-center justify-between gap-2 text-sm">
      <span>{label}</span>
      <span className="flex items-center gap-2">
        <input
          type="color"
          value={value ?? "#000000"}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          className="h-8 w-10 rounded border border-charcoal/20"
        />
        <code className="text-xs">{value}</code>
      </span>
    </label>
  );
}

function Range({ label, value, min, max, step = 1, onChange }) {
  return (
    <label className="grid gap-1 text-sm">
      <span className="flex justify-between">
        <span>{label}</span>
        <span className="text-xs text-muted tabular-nums">{value}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}

function Group({ title, children, open = false }) {
  return (
    <details open={open} className="rounded-lg border border-charcoal/10 bg-white p-3">
      <summary className="cursor-pointer text-sm font-semibold">{title}</summary>
      <div className="mt-3 grid gap-3">{children}</div>
    </details>
  );
}

/** Drag the text area on the preview to move it (keyboard: arrow keys). */
function DragBox({ design, onMove }) {
  const ref = useRef(null);
  const q = design.quote;
  const start = (e) => {
    const parent = ref.current.parentElement.getBoundingClientRect();
    const origin = { x: e.clientX, y: e.clientY, qx: q.x, qy: q.y };
    const move = (ev) => {
      const dx = (ev.clientX - origin.x) / parent.width;
      const dy = (ev.clientY - origin.y) / parent.height;
      onMove(
        Math.max(0, Math.min(1 - q.w, origin.qx + dx)),
        Math.max(0, Math.min(1 - q.h, origin.qy + dy)),
      );
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const key = (e) => {
    const step = 0.01;
    const moves = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    };
    if (!moves[e.key]) return;
    e.preventDefault();
    const [dx, dy] = moves[e.key];
    onMove(Math.max(0, Math.min(1 - q.w, q.x + dx)), Math.max(0, Math.min(1 - q.h, q.y + dy)));
  };
  return (
    <button
      ref={ref}
      type="button"
      aria-label="Text area: drag or use the arrow keys to move it"
      onPointerDown={start}
      onKeyDown={key}
      className="absolute cursor-move border-2 border-dashed border-sky-500/70 bg-sky-400/5 focus-visible:outline-2 focus-visible:outline-sky-600"
      style={{
        left: `${q.x * 100}%`,
        top: `${q.y * 100}%`,
        width: `${q.w * 100}%`,
        height: `${q.h * 100}%`,
      }}
    />
  );
}

export function ImageStudioPage() {
  const api = useAdminApi();
  const [params] = useSearchParams();
  const options = useAdminQuery(() => api.quotesStudio.imageOptions(), []);
  const templates = useAdminQuery(() => api.quotesStudio.imageTemplates(), []);
  const [templateRef, setTemplateRef] = useState("preset:classic");
  const [selected, setSelected] = useState(() =>
    (params.get("quotes") || "").split(",").filter(Boolean).map(Number),
  );
  const template = useMemo(
    () => templates.data?.find((t) => String(t.id) === String(templateRef)),
    [templates.data, templateRef],
  );
  if (options.error || templates.error)
    return <ErrorState title="We couldn't load Image Studio" onRetry={options.reload} />;
  if (!options.data || !templates.data || !template)
    return (
      <p role="status" className="text-muted">
        Loading Image Studio…
      </p>
    );
  const preset = options.data.presets.find((p) => p.key === template.base_preset);
  const base = clone(preset.design);
  for (const [g, values] of Object.entries(template.system ? {} : (template.design ?? {})))
    base[g] = { ...base[g], ...values };
  return (
    <Studio
      key={`${templateRef}-${template.version ?? 0}`}
      opt={options.data}
      templates={templates}
      template={template}
      base={base}
      templateRef={templateRef}
      setTemplateRef={setTemplateRef}
      selected={selected}
      setSelected={setSelected}
    />
  );
}

function Studio({
  opt,
  templates,
  template,
  base,
  templateRef,
  setTemplateRef,
  selected,
  setSelected,
}) {
  const api = useAdminApi();
  const notify = useNotify();
  const navigate = useNavigate();
  const [design, setDesign] = useState(() => clone(base));
  const [size, setSize] = useState("portrait");
  const [custom, setCustom] = useState({ w: 1080, h: 1350 });
  const [sample, setSample] = useState("medium");
  const [quote, setQuote] = useState(null);
  const [text, setText] = useState("");
  const [guides, setGuides] = useState(true);
  const [preview, setPreview] = useState(null);
  const [name, setName] = useState(template.system ? `${template.name} (custom)` : template.name);
  const [sizes, setSizes] = useState(["portrait"]);
  const [format, setFormat] = useState("png");
  const [attach, setAttach] = useState("if_empty");

  const sizeKey = size === "custom" ? `custom-${custom.w}x${custom.h}` : size;
  const body = useMemo(
    () =>
      design && {
        template: template.id,
        design,
        size: sizeKey,
        guides,
        ...(quote ? { quote_id: quote.id } : text.trim() ? { text: text.trim() } : { sample }),
      },
    [design, template.id, sizeKey, guides, quote, text, sample],
  );
  useEffect(() => {
    if (!body) return undefined;
    let live = true;
    const t = setTimeout(() => {
      api.quotesStudio
        .imagePreview(body)
        .then((res) => live && setPreview(res.data))
        .catch((err) => live && setPreview({ image: null, warnings: [err.message], fits: false }));
    }, 350);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [api, body]);

  const set = (group, key) => (value) =>
    setDesign((d) => ({ ...d, [group]: { ...d[group], [key]: value } }));
  const ev = (fn) => (e) => fn(e.target.type === "checkbox" ? e.target.checked : e.target.value);
  const diffOf = () => {
    const preset = opt.presets.find((p) => p.key === template.base_preset).design;
    const out = {};
    for (const [g, values] of Object.entries(design)) {
      for (const [k, v] of Object.entries(values)) {
        if (JSON.stringify(preset[g][k]) !== JSON.stringify(v)) (out[g] ??= {})[k] = v;
      }
    }
    return out;
  };
  const saveTemplate = async (asNew) => {
    try {
      const payload = { name, base_preset: template.base_preset, design: diffOf() };
      const res =
        asNew || template.system
          ? await api.quotesStudio.createImageTemplate(payload)
          : await api.quotesStudio.updateImageTemplate(template.id, {
              ...payload,
              version: template.version,
            });
      notify("Design template saved.");
      await templates.reload();
      setTemplateRef(res.data.id);
    } catch (err) {
      notify(err.message);
    }
  };
  const generate = async () => {
    try {
      const res = await api.quotesStudio.createJob({
        quote_ids: selected,
        template: template.system ? template.id : template.id,
        design: diffOf(),
        sizes,
        format,
        save_to_library: true,
        attach,
      });
      navigate(`/admin/quotes-studio/jobs?job=${res.data.id}`);
    } catch (err) {
      notify(err.message);
    }
  };
  const q = design.quote;
  return (
    <QuotesStudioShell
      title="Image Studio"
      description="Branded quote graphics from validated templates and bundled fonts. Text is fitted inside the safe area and is never cut off: if it can't fit legibly you'll see a warning before exporting."
    >
      <div className="grid gap-6 xl:grid-cols-[22rem_minmax(0,1fr)_20rem]">
        <div className="grid content-start gap-3">
          <SelectField
            label="Template"
            value={String(templateRef)}
            onChange={(e) =>
              setTemplateRef(
                e.target.value.startsWith("preset:") ? e.target.value : Number(e.target.value),
              )
            }
            options={templates.data.map((t) => ({
              value: String(t.id),
              label: t.system ? `${t.name} (built-in)` : t.name,
            }))}
          />
          {template.description && <p className="text-xs text-muted">{template.description}</p>}
          <Group title="Text" open>
            <SelectField
              label="Quote font"
              value={q.font}
              onChange={ev(set("quote", "font"))}
              options={opt.fonts.map((f) => ({ value: f.key, label: f.label }))}
            />
            <Range
              label="Weight"
              value={q.weight}
              min={200}
              max={800}
              step={10}
              onChange={set("quote", "weight")}
            />
            <CheckboxField
              label="Italic"
              checked={q.italic}
              onChange={ev(set("quote", "italic"))}
            />
            <Range
              label="Largest size (px at 1080)"
              value={q.size}
              min={24}
              max={160}
              onChange={set("quote", "size")}
            />
            <Range
              label="Smallest allowed size"
              value={q.min_size}
              min={16}
              max={120}
              onChange={set("quote", "min_size")}
            />
            <Range
              label="Line height"
              value={q.line_height}
              min={1}
              max={2}
              step={0.02}
              onChange={set("quote", "line_height")}
            />
            <Range
              label="Letter spacing"
              value={q.letter_spacing}
              min={-2}
              max={12}
              step={0.5}
              onChange={set("quote", "letter_spacing")}
            />
            <SelectField
              label="Alignment"
              value={q.align}
              onChange={ev(set("quote", "align"))}
              options={["left", "center", "right"].map((v) => ({ value: v, label: v }))}
            />
            <SelectField
              label="Vertical position"
              value={q.valign}
              onChange={ev(set("quote", "valign"))}
              options={["top", "center", "bottom"].map((v) => ({ value: v, label: v }))}
            />
            <Color label="Text colour" value={q.color} onChange={set("quote", "color")} />
            <CheckboxField
              label="Add quotation marks"
              checked={q.marks}
              onChange={ev(set("quote", "marks"))}
            />
            <CheckboxField
              label="Capitals"
              checked={q.uppercase}
              onChange={ev(set("quote", "uppercase"))}
            />
            <TextField
              label="Highlighted words"
              value={q.highlight_words.join(", ")}
              onChange={(e) =>
                set(
                  "quote",
                  "highlight_words",
                )(
                  e.target.value
                    .split(",")
                    .map((w) => w.trim())
                    .filter(Boolean)
                    .slice(0, 12),
                )
              }
              hint="Comma-separated"
            />
            <Color
              label="Highlight colour"
              value={q.highlight_color}
              onChange={set("quote", "highlight_color")}
            />
            <Range
              label="Text area width"
              value={q.w}
              min={0.2}
              max={1 - q.x}
              step={0.01}
              onChange={set("quote", "w")}
            />
            <Range
              label="Text area height"
              value={q.h}
              min={0.1}
              max={1 - q.y}
              step={0.01}
              onChange={set("quote", "h")}
            />
          </Group>
          <Group title="Attribution">
            <CheckboxField
              label="Show attribution"
              checked={design.attribution.show}
              onChange={ev(set("attribution", "show"))}
            />
            <SelectField
              label="Font"
              value={design.attribution.font}
              onChange={ev(set("attribution", "font"))}
              options={opt.fonts.map((f) => ({ value: f.key, label: f.label }))}
            />
            <Range
              label="Size"
              value={design.attribution.size}
              min={12}
              max={80}
              onChange={set("attribution", "size")}
            />
            <Color
              label="Colour"
              value={design.attribution.color}
              onChange={set("attribution", "color")}
            />
            <SelectField
              label="Placement"
              value={design.attribution.position}
              onChange={ev(set("attribution", "position"))}
              options={[
                { value: "below", label: "Below the quote" },
                { value: "bottom", label: "At the bottom" },
              ]}
            />
            <CheckboxField
              label="Capitals"
              checked={design.attribution.uppercase}
              onChange={ev(set("attribution", "uppercase"))}
            />
          </Group>
          <Group title="Background">
            <Color
              label="Colour"
              value={design.background.color}
              onChange={set("background", "color")}
            />
            <CheckboxField
              label="Gradient"
              checked={Boolean(design.background.gradient_to)}
              onChange={(e) =>
                set("background", "gradient_to")(e.target.checked ? "#1C2420" : null)
              }
            />
            {design.background.gradient_to && (
              <Color
                label="Gradient to"
                value={design.background.gradient_to}
                onChange={set("background", "gradient_to")}
              />
            )}
            <ImageChooser
              label="Background photograph (licensed)"
              mediaId={design.background.image_id}
              onChange={(id) => set("background", "image_id")(id ?? null)}
            />
            <SelectField
              label="Texture"
              value={design.background.texture}
              onChange={ev(set("background", "texture"))}
              options={opt.textures.map((t) => ({ value: t, label: t }))}
            />
            <Range
              label="Texture strength"
              value={design.background.texture_strength}
              min={0}
              max={1}
              step={0.05}
              onChange={set("background", "texture_strength")}
            />
            <Color
              label="Overlay colour"
              value={design.background.overlay_color}
              onChange={set("background", "overlay_color")}
            />
            <Range
              label="Overlay strength"
              value={design.background.overlay_opacity}
              min={0}
              max={0.9}
              step={0.05}
              onChange={set("background", "overlay_opacity")}
            />
          </Group>
          <Group title="Border, panel and illustration">
            <Range
              label="Border thickness"
              value={design.border.width}
              min={0}
              max={40}
              onChange={set("border", "width")}
            />
            <Color
              label="Border colour"
              value={design.border.color}
              onChange={set("border", "color")}
            />
            <Range
              label="Inner margin"
              value={design.border.inset}
              min={0}
              max={200}
              onChange={set("border", "inset")}
            />
            <CheckboxField
              label="Double border"
              checked={design.border.double}
              onChange={ev(set("border", "double"))}
            />
            <CheckboxField
              label="Panel behind text"
              checked={design.layout.panel}
              onChange={ev(set("layout", "panel"))}
            />
            <Range
              label="Safe area"
              value={design.layout.safe_area}
              min={0.02}
              max={0.2}
              step={0.01}
              onChange={set("layout", "safe_area")}
            />
            <SelectField
              label="Illustration"
              value={design.illustration.kind}
              onChange={ev(set("illustration", "kind"))}
              options={opt.illustrations.map((t) => ({ value: t, label: t.replace("_", " ") }))}
            />
            <ImageChooser
              label="Or your own artwork"
              mediaId={design.illustration.image_id}
              onChange={(id) => set("illustration", "image_id")(id ?? null)}
            />
            <Color
              label="Illustration colour"
              value={design.illustration.color}
              onChange={set("illustration", "color")}
            />
            <Color
              label="Accent"
              value={design.illustration.accent}
              onChange={set("illustration", "accent")}
            />
            <SelectField
              label="Position"
              value={design.illustration.position}
              onChange={ev(set("illustration", "position"))}
              options={opt.positions.map((p) => ({ value: p, label: p }))}
            />
            <Range
              label="Scale"
              value={design.illustration.scale}
              min={0.3}
              max={2.5}
              step={0.05}
              onChange={set("illustration", "scale")}
            />
          </Group>
          <Group title="Heading and branding">
            <TextField
              label="Heading"
              value={design.heading.text}
              maxLength={60}
              onChange={ev(set("heading", "text"))}
              hint="e.g. Today's reminder"
            />
            <CheckboxField
              label="Show today's date"
              checked={design.heading.show_date}
              onChange={ev(set("heading", "show_date"))}
            />
            <CheckboxField
              label="Show branding"
              checked={design.branding.show}
              onChange={ev(set("branding", "show"))}
            />
            <TextField
              label="Wordmark"
              value={design.branding.text}
              maxLength={60}
              onChange={ev(set("branding", "text"))}
            />
            <ImageChooser
              label="Or logo"
              mediaId={design.branding.logo_image_id}
              onChange={(id) => set("branding", "logo_image_id")(id ?? null)}
            />
            <SelectField
              label="Branding position"
              value={design.branding.position}
              onChange={ev(set("branding", "position"))}
              options={opt.positions.map((p) => ({ value: p, label: p }))}
            />
            <CheckboxField
              label="Watermark (faint)"
              checked={design.branding.watermark}
              onChange={ev(set("branding", "watermark"))}
            />
            <Color
              label="Branding colour"
              value={design.branding.color}
              onChange={set("branding", "color")}
            />
          </Group>
        </div>

        <div className="grid content-start gap-3">
          <div className="flex flex-wrap items-end gap-2">
            <SelectField
              label="Size"
              value={size}
              onChange={(e) => setSize(e.target.value)}
              options={[
                ...opt.sizes.map((s) => ({ value: s.key, label: s.label })),
                { value: "custom", label: "Custom…" },
              ]}
            />
            {size === "custom" && (
              <>
                <TextField
                  label="Width"
                  type="number"
                  min={opt.limits.custom_min}
                  max={opt.limits.custom_max}
                  value={custom.w}
                  onChange={(e) => setCustom((c) => ({ ...c, w: Number(e.target.value) }))}
                  className="w-28"
                />
                <TextField
                  label="Height"
                  type="number"
                  min={opt.limits.custom_min}
                  max={opt.limits.custom_max}
                  value={custom.h}
                  onChange={(e) => setCustom((c) => ({ ...c, h: Number(e.target.value) }))}
                  className="w-28"
                />
              </>
            )}
            <SelectField
              label="Preview text"
              value={quote ? "quote" : text ? "own" : sample}
              onChange={(e) => {
                setQuote(null);
                setText("");
                setSample(e.target.value);
              }}
              options={[
                { value: "short", label: "Short sample" },
                { value: "medium", label: "Medium sample" },
                { value: "long", label: "Long sample" },
                ...(quote ? [{ value: "quote", label: "Chosen quote" }] : []),
              ]}
            />
            <CheckboxField
              label="Safe-area guides"
              checked={guides}
              onChange={(e) => setGuides(e.target.checked)}
              className="mb-2"
            />
          </div>
          <TextAreaField
            label="Or type your own text"
            rows={2}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setQuote(null);
            }}
          />
          <div className="relative mx-auto w-full max-w-xl overflow-hidden rounded-lg bg-charcoal/5">
            {preview?.image ? (
              <>
                <img
                  src={preview.image}
                  alt="Preview of the quote graphic"
                  className="block h-auto w-full"
                />
                {guides && (
                  <DragBox
                    design={design}
                    onMove={(x, y) =>
                      setDesign((d) => ({
                        ...d,
                        quote: {
                          ...d.quote,
                          x: Math.round(x * 100) / 100,
                          y: Math.round(y * 100) / 100,
                        },
                      }))
                    }
                  />
                )}
              </>
            ) : (
              <p className="p-8 text-center text-sm text-muted">
                {preview ? "This text doesn't fit legibly in this layout." : "Rendering preview…"}
              </p>
            )}
          </div>
          {preview?.warnings?.length > 0 && (
            <ul role="status" className="rounded-lg bg-gold-100/60 p-3 text-sm">
              {preview.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}
          {preview?.fits && (
            <p className="text-xs text-muted">
              {preview.width} × {preview.height} px · quote set at {preview.quote_size} px
            </p>
          )}
        </div>

        <div className="grid content-start gap-4">
          <section className="rounded-xl border border-charcoal/10 bg-white p-4">
            <h2 className="font-semibold">Save the design</h2>
            <TextField
              label="Template name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-3"
            />
            <div className="mt-3 flex flex-wrap gap-2">
              {!template.system && (
                <Button size="sm" onClick={() => saveTemplate(false)}>
                  Save changes
                </Button>
              )}
              <Button size="sm" variant="secondary" onClick={() => saveTemplate(true)}>
                Save as new template
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setDesign(clone(base))}>
                Reset to template
              </Button>
            </div>
          </section>
          <section className="rounded-xl border border-charcoal/10 bg-white p-4">
            <h2 className="font-semibold">Generate graphics</h2>
            <p className="mt-1 text-xs text-muted">
              {selected.length} quote(s) selected. Images are added to the Media Library (originals
              are never overwritten).
            </p>
            <div className="mt-3">
              <QuotePicker
                label="Add quotes"
                exclude={selected}
                onPick={(item) => {
                  setSelected((s) => (s.includes(item.id) ? s : [...s, item.id]));
                  setQuote(item);
                }}
              />
            </div>
            {selected.length > 0 && (
              <p className="mt-2 text-xs">
                Selected: {selected.join(", ")}{" "}
                <button
                  type="button"
                  className="text-red-700 hover:underline"
                  onClick={() => setSelected([])}
                >
                  Clear
                </button>
              </p>
            )}
            <fieldset className="mt-3 grid gap-1">
              <legend className="text-sm font-medium">Sizes</legend>
              {opt.sizes.map((s) => (
                <CheckboxField
                  key={s.key}
                  label={s.label}
                  checked={sizes.includes(s.key)}
                  onChange={() =>
                    setSizes((v) =>
                      v.includes(s.key) ? v.filter((x) => x !== s.key) : [...v, s.key],
                    )
                  }
                />
              ))}
              {size === "custom" && (
                <CheckboxField
                  label={`Custom ${custom.w} × ${custom.h}`}
                  checked={sizes.includes(sizeKey)}
                  onChange={() =>
                    setSizes((v) =>
                      v.includes(sizeKey) ? v.filter((x) => x !== sizeKey) : [...v, sizeKey],
                    )
                  }
                />
              )}
            </fieldset>
            <SelectField
              label="Format"
              value={format}
              onChange={(e) => setFormat(e.target.value)}
              options={opt.formats.map((f) => ({ value: f, label: f.toUpperCase() }))}
              className="mt-3"
            />
            <SelectField
              label="Attach to the quote"
              value={attach}
              onChange={(e) => setAttach(e.target.value)}
              className="mt-3"
              options={[
                { value: "if_empty", label: "If it has no image yet" },
                { value: "replace", label: "Replace its image" },
                { value: "none", label: "Don't attach" },
              ]}
            />
            <Button
              className="mt-4"
              onClick={generate}
              disabled={!selected.length || !sizes.length}
            >
              Generate {selected.length * sizes.length || ""} image(s)
            </Button>
            <p className="mt-2 text-xs text-muted">
              Up to {opt.limits.quotes} quotes and {opt.limits.items} images per job.
            </p>
          </section>
        </div>
      </div>
    </QuotesStudioShell>
  );
}
