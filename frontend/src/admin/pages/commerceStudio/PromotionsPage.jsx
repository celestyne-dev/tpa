import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, SelectField, TextAreaField, TextField } from "../../components/Fields";
import { fieldError } from "../../components/fieldError";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { usePermissions } from "../../hooks/usePermissions";
import { CommerceStudioShell } from "./CommerceStudioShell";

const EMPTY = {
  name: "",
  code: "",
  automatic: false,
  kind: "percentage",
  percent: "10",
  amount: "",
  currency: "USD",
  min_subtotal: "",
  scope: "all",
  scope_values: "",
  first_purchase_only: false,
  starts_at: "",
  ends_at: "",
  status: "draft",
  max_redemptions: "",
  max_per_customer: "",
  notes: "",
};

const STATUS = { draft: "Draft", active: "Active", paused: "Paused", archived: "Archived" };

function value(p) {
  return p.kind === "percentage" ? `${p.percent}% off` : `${p.amount?.formatted} off`;
}

function toForm(p) {
  return {
    ...EMPTY,
    ...p,
    percent: p.percent ?? "",
    amount: p.amount?.amount ?? "",
    currency: p.currency ?? "USD",
    min_subtotal: p.min_subtotal?.amount ?? "",
    scope_values: (p.scope_values ?? []).join(", "),
    starts_at: p.starts_at ? p.starts_at.slice(0, 16) : "",
    ends_at: p.ends_at ? p.ends_at.slice(0, 16) : "",
    max_redemptions: p.max_redemptions ?? "",
    max_per_customer: p.max_per_customer ?? "",
  };
}

function toBody(form, current) {
  const num = (v) => (v === "" || v == null ? null : Number(v));
  const when = (v) => (v ? new Date(v).toISOString() : null);
  const body = {
    name: form.name,
    code: form.code,
    automatic: form.automatic,
    kind: form.kind,
    currency: form.kind === "fixed" || form.min_subtotal ? form.currency : null,
    min_subtotal: form.min_subtotal || null,
    scope: form.scope,
    scope_values:
      form.scope === "all"
        ? []
        : form.scope_values
            .split(",")
            .map((v) => v.trim())
            .filter(Boolean),
    first_purchase_only: form.first_purchase_only,
    starts_at: when(form.starts_at),
    ends_at: when(form.ends_at),
    status: form.status,
    max_redemptions: num(form.max_redemptions),
    max_per_customer: num(form.max_per_customer),
    notes: form.notes,
  };
  if (form.kind === "percentage") body.percent = String(form.percent);
  else body.amount = String(form.amount);
  if (current) body.lock_version = current.lock_version;
  return body;
}

function PromotionForm({ current, onDone, onCancel }) {
  const api = useAdminApi();
  const notify = useNotify();
  const [form, setForm] = useState(current ? toForm(current) : EMPTY);
  const [failure, setFailure] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (patch) => setForm({ ...form, ...patch });
  const used = Boolean(current?.redemption_count);
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      const res = current
        ? await api.promotions.update(current.id, toBody(form, current))
        : await api.promotions.create(toBody(form));
      notify(current ? "Promotion saved." : "Promotion created.");
      onDone(res.data);
    } catch (error) {
      setFailure(error);
      notify(error.message, "error");
    } finally {
      setBusy(false);
    }
  };
  const err = (key) => fieldError(failure, key);
  return (
    <form
      onSubmit={submit}
      className="space-y-4 rounded-2xl border border-charcoal/10 bg-white p-5"
    >
      <h2 className="text-lg font-medium">{current ? `Edit ${current.name}` : "New promotion"}</h2>
      {used && (
        <p className="rounded-xl bg-beige/60 p-3 text-sm">
          This promotion has been used {current.redemption_count} time(s), so its code and value are
          fixed. Pause it and duplicate it to offer a different discount.
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label="Name (staff only)"
          required
          value={form.name}
          error={err("name")}
          onChange={(e) => set({ name: e.target.value })}
        />
        <TextField
          label="Code"
          hint="What customers type, e.g. WELCOME10. Leave empty for an automatic discount."
          value={form.code}
          error={err("code")}
          disabled={used}
          onChange={(e) => set({ code: e.target.value.toUpperCase() })}
        />
        <SelectField
          label="Discount"
          value={form.kind}
          disabled={used}
          onChange={(e) => set({ kind: e.target.value })}
          options={[
            { value: "percentage", label: "Percentage off" },
            { value: "fixed", label: "Fixed amount off" },
          ]}
        />
        {form.kind === "percentage" ? (
          <TextField
            label="Percent off"
            inputMode="decimal"
            value={form.percent}
            error={err("percent")}
            disabled={used}
            onChange={(e) => set({ percent: e.target.value })}
          />
        ) : (
          <TextField
            label={`Amount off (${form.currency})`}
            inputMode="decimal"
            value={form.amount}
            error={err("amount")}
            disabled={used}
            onChange={(e) => set({ amount: e.target.value })}
          />
        )}
        <SelectField
          label="Currency for fixed amounts and minimum order"
          hint="Fixed discounts apply only to orders in this currency. Nothing is converted."
          value={form.currency}
          disabled={used}
          onChange={(e) => set({ currency: e.target.value })}
          options={[
            { value: "USD", label: "US dollars (USD)" },
            { value: "KES", label: "Kenyan shillings (KES)" },
          ]}
        />
        <TextField
          label="Minimum order subtotal (optional)"
          inputMode="decimal"
          value={form.min_subtotal}
          error={err("min_subtotal")}
          onChange={(e) => set({ min_subtotal: e.target.value })}
        />
        <SelectField
          label="Applies to"
          value={form.scope}
          onChange={(e) => set({ scope: e.target.value })}
          options={[
            { value: "all", label: "Everything in the cart" },
            { value: "products", label: "Chosen products (product IDs)" },
            { value: "categories", label: "Categories (slugs)" },
            { value: "product_types", label: "Product types (e.g. ebook, workbook, course)" },
          ]}
        />
        {form.scope !== "all" && (
          <TextField
            label="Items (comma-separated)"
            value={form.scope_values}
            error={err("scope_values")}
            onChange={(e) => set({ scope_values: e.target.value })}
          />
        )}
        <TextField
          label="Starts (optional)"
          type="datetime-local"
          value={form.starts_at}
          error={err("starts_at")}
          onChange={(e) => set({ starts_at: e.target.value })}
        />
        <TextField
          label="Ends (optional)"
          type="datetime-local"
          value={form.ends_at}
          error={err("ends_at")}
          onChange={(e) => set({ ends_at: e.target.value })}
        />
        <TextField
          label="Total uses (optional)"
          inputMode="numeric"
          value={form.max_redemptions}
          error={err("max_redemptions")}
          onChange={(e) => set({ max_redemptions: e.target.value })}
        />
        <TextField
          label="Uses per customer (optional)"
          inputMode="numeric"
          value={form.max_per_customer}
          error={err("max_per_customer")}
          onChange={(e) => set({ max_per_customer: e.target.value })}
        />
        <SelectField
          label="Status"
          value={form.status}
          onChange={(e) => set({ status: e.target.value })}
          options={Object.entries(STATUS).map(([v, label]) => ({ value: v, label }))}
        />
      </div>
      <CheckboxField
        label="Apply automatically (no code needed)"
        checked={form.automatic}
        onChange={() => set({ automatic: !form.automatic })}
      />
      <CheckboxField
        label="First purchase only"
        checked={form.first_purchase_only}
        onChange={() => set({ first_purchase_only: !form.first_purchase_only })}
      />
      <TextAreaField
        label="Notes (staff only)"
        value={form.notes}
        onChange={(e) => set({ notes: e.target.value })}
      />
      <p className="text-xs text-muted">
        One promotion per order: a code the customer enters replaces automatic discounts, and the
        largest automatic discount wins. Totals never go below Paystack&apos;s minimum charge.
      </p>
      <div className="flex gap-3">
        <Button type="submit" disabled={busy}>
          {current ? "Save promotion" : "Create promotion"}
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Report() {
  const api = useAdminApi();
  const [mode, setMode] = useState("live");
  const q = useAdminQuery(() => api.promotions.report({ mode }), [mode]);
  return (
    <section aria-labelledby="promo-report" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="promo-report" className="text-lg font-medium">
          Results
        </h2>
        <SelectField
          label="Payments"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
          options={[
            { value: "live", label: "Live" },
            { value: "test", label: "Test (no real money)" },
          ]}
        />
      </div>
      {q.error ? (
        <ErrorState title="We couldn't load results" onRetry={q.reload} />
      ) : !q.data ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : q.data.length === 0 ? (
        <p className="text-sm text-muted">No paid orders have used a promotion yet.</p>
      ) : (
        <ul className="divide-y divide-charcoal/10 text-sm">
          {q.data.map((r) => (
            <li key={`${r.promotion}-${r.currency}`} className="py-2">
              <span className="font-medium">{r.name}</span> {r.code && `(${r.code})`} · {r.orders}{" "}
              paid order(s) · discount {r.discount.formatted} · order revenue{" "}
              {r.order_revenue.formatted}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function PromotionsPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const { can } = usePermissions();
  const canEdit = can("products.manage_prices");
  const q = useAdminQuery(() => api.promotions.list(), []);
  const [editing, setEditing] = useState(null); // null | "new" | promotion
  if (q.error) return <ErrorState title="We couldn't load promotions" onRetry={q.reload} />;
  const duplicate = async (p) => {
    try {
      const res = await api.promotions.duplicate(p.id);
      notify(`Copied as a draft${res.data.code ? ` (${res.data.code})` : ""}.`);
      q.reload();
    } catch (error) {
      notify(error.message, "error");
    }
  };
  return (
    <CommerceStudioShell
      title="Promotions"
      description="Discount codes and automatic discounts. They are checked and applied by the server at checkout."
      actions={
        canEdit && !editing ? (
          <Button onClick={() => setEditing("new")}>New promotion</Button>
        ) : null
      }
    >
      <div className="space-y-8">
        {editing && (
          <PromotionForm
            current={editing === "new" ? null : editing}
            onCancel={() => setEditing(null)}
            onDone={() => {
              setEditing(null);
              q.reload();
            }}
          />
        )}
        {!q.data ? (
          <p role="status" className="text-muted">
            Loading…
          </p>
        ) : q.data.length === 0 ? (
          <p className="text-sm text-muted">No promotions yet.</p>
        ) : (
          <ul className="divide-y divide-charcoal/10 rounded-2xl border border-charcoal/10 bg-white">
            {q.data.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="font-medium">
                    {p.name}{" "}
                    <span className="font-mono text-sm text-muted">{p.code || "automatic"}</span>
                  </p>
                  <p className="text-sm text-muted">
                    {value(p)} · {STATUS[p.status]}
                    {p.status === "active" && !p.live ? " (outside its dates)" : ""} · used{" "}
                    {p.redemption_count}
                    {p.max_redemptions ? ` of ${p.max_redemptions}` : ""}
                    {p.ends_at ? ` · ends ${formatDateTime(p.ends_at)}` : ""}
                  </p>
                </div>
                {canEdit && (
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => duplicate(p)}>
                      Duplicate
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        {can("finance.view") && <Report />}
      </div>
    </CommerceStudioShell>
  );
}
