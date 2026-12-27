import { useMemo, useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { CheckboxField, TextField } from "../../components/Fields";
import { useNotify } from "../../components/notifyContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { CommerceStudioShell } from "./CommerceStudioShell";

const rowKey = (r) => `${r.kind}:${r.id}`;

/**
 * KES → USD price migration. Nothing is converted automatically: the admin types each USD
 * price (an optional rate only suggests one), previews, and confirms. Orders, receipts and
 * subscription records keep their original amounts and currencies.
 */
/** USD readiness report: counts, and the items a USD-only checkout could not sell yet. */
export function Readiness({ data }) {
  const target = data.target;
  const counts = [
    [data.published_products_missing, data.published_products, "published products"],
    [data.published_plans_missing.length, data.published_plans, "published membership plans"],
    [data.paid_courses_missing.length, data.paid_courses, "paid courses"],
  ];
  const attention = [
    ...data.unavailable_until_priced.map((i) => ({
      key: `p:${i.id}`,
      title: i.title,
      note: `On sale, but cannot be bought in ${target} until it has a ${target} price.`,
    })),
    ...data.published_plans_missing.map((i) => ({
      key: `m:${i.id}`,
      title: i.title,
      note: `Membership plan without an active ${target} price.`,
    })),
    ...data.paid_courses_missing.map((i) => ({
      key: `c:${i.id}`,
      title: i.title,
      note: `Paid course: ${i.problem}.`,
    })),
  ];
  return (
    <section
      aria-labelledby="usd-readiness"
      className="rounded-xl border border-charcoal/10 bg-white p-4"
    >
      <h2 id="usd-readiness" className="text-lg font-medium">
        {target} readiness {data.ready ? "· ready" : "· needs attention"}
      </h2>
      <ul className="mt-3 grid gap-3 sm:grid-cols-3">
        {counts.map(([missing, total, label]) => (
          <li key={label} className="rounded-lg bg-beige/50 p-3">
            <p className="text-xl font-semibold tabular-nums">
              {missing} <span className="text-sm font-normal text-muted">of {total}</span>
            </p>
            <p className="text-sm">
              {label} without a {target} price
            </p>
          </li>
        ))}
      </ul>
      {attention.length > 0 && (
        <>
          <h3 className="mt-4 text-sm font-medium">Needs attention</h3>
          <ul className="mt-2 divide-y divide-charcoal/10 text-sm">
            {attention.map((a) => (
              <li key={a.key} className="py-2">
                <span className="font-medium">{a.title}</span>
                <span className="block text-xs text-muted">{a.note}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export function CurrencyPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const [rate, setRate] = useState("");
  const [appliedRate, setAppliedRate] = useState("");
  const q = useAdminQuery(
    () => api.currencyMigration.overview(appliedRate ? { rate: appliedRate } : {}),
    [appliedRate],
  );
  const [amounts, setAmounts] = useState({});
  const [deactivate, setDeactivate] = useState(false);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = useMemo(() => (q.data ? [...q.data.products, ...q.data.plans] : []), [q.data]);
  if (q.error) return <ErrorState title="We couldn't load prices" onRetry={q.reload} />;

  const chosen = rows
    .filter((r) => (amounts[rowKey(r)] ?? "").trim())
    .map((r) => ({ kind: r.kind, id: r.id, amount: amounts[rowKey(r)].trim() }));
  const body = { source: "KES", target: "USD", rows: chosen, deactivate_source: deactivate };

  const runPreview = async () => {
    setBusy(true);
    try {
      const res = await api.currencyMigration.preview(body);
      setPreview(res.data);
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setBusy(false);
    }
  };
  const apply = async () => {
    setBusy(true);
    try {
      const res = await api.currencyMigration.apply({
        ...body,
        preview_token: preview.preview_token,
        confirm: true,
      });
      notify(`${res.data.applied} USD price(s) saved. Order history is unchanged.`);
      setPreview(null);
      setAmounts({});
      q.reload();
    } catch (error) {
      notify(error.message, "error");
      setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <CommerceStudioShell
      title="Currency"
      description="Set US dollar prices for items that are priced in Kenyan shillings. Nothing is converted for you, and past orders keep their original currency."
    >
      {!q.data ? (
        <p role="status" className="text-muted">
          Loading…
        </p>
      ) : (
        <div className="space-y-6">
          <p className="rounded-xl bg-beige/60 p-4 text-sm">{q.data.notice}</p>
          {q.data.readiness && <Readiness data={q.data.readiness} />}
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              setAppliedRate(rate.trim());
            }}
          >
            <TextField
              label="Suggest prices from a rate (optional)"
              hint="Kenyan shillings per US dollar, e.g. 129.50. Only fills in suggestions."
              value={rate}
              onChange={(e) => setRate(e.target.value)}
              inputMode="decimal"
              className="w-72"
            />
            <Button type="submit" variant="secondary" size="sm">
              Show suggestions
            </Button>
          </form>
          {rows.length === 0 ? (
            <p className="text-sm text-muted">
              Nothing is priced in KES. There is nothing to migrate.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="sr-only">KES prices and their USD prices</caption>
                <thead className="text-xs text-muted uppercase">
                  <tr>
                    <th scope="col" className="py-2 pr-3">
                      Item
                    </th>
                    <th scope="col" className="py-2 pr-3">
                      KES price
                    </th>
                    <th scope="col" className="py-2 pr-3">
                      Current USD price
                    </th>
                    <th scope="col" className="py-2 pr-3">
                      New USD price
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-charcoal/10">
                  {rows.map((r) => (
                    <tr key={rowKey(r)}>
                      <td className="py-2 pr-3">
                        <span className="font-medium">{r.title}</span>
                        <span className="block text-xs text-muted">
                          {r.kind === "product" ? r.type : `Membership · ${r.interval}ly`} ·{" "}
                          {r.status}
                          {r.open_orders ? ` · ${r.open_orders} unpaid checkout(s) keep KES` : ""}
                        </span>
                      </td>
                      <td className="py-2 pr-3 tabular-nums">
                        {r.source ? (
                          r.source.formatted
                        ) : (
                          <span className="text-muted">No KES price</span>
                        )}
                      </td>
                      <td className="py-2 pr-3 tabular-nums">
                        {r.target ? r.target.formatted : <span className="text-red-800">None</span>}
                      </td>
                      <td className="py-2 pr-3">
                        <label className="sr-only" htmlFor={`usd-${rowKey(r)}`}>
                          New USD price for {r.title}
                        </label>
                        <input
                          id={`usd-${rowKey(r)}`}
                          inputMode="decimal"
                          placeholder={r.suggested ? r.suggested.amount : "e.g. 19.99"}
                          value={amounts[rowKey(r)] ?? ""}
                          onChange={(e) => {
                            setPreview(null);
                            setAmounts({ ...amounts, [rowKey(r)]: e.target.value });
                          }}
                          className="min-h-10 w-24 rounded-lg border border-charcoal/20 px-2 sm:w-32"
                        />
                        {r.suggested && (
                          <button
                            type="button"
                            className="ml-2 text-xs text-sage-800 underline"
                            onClick={() =>
                              setAmounts({ ...amounts, [rowKey(r)]: r.suggested.amount })
                            }
                          >
                            Use {r.suggested.formatted}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <CheckboxField
            label="Deactivate the KES price after saving the USD price"
            hint="Leave unticked to keep KES as an optional second currency."
            checked={deactivate}
            onChange={() => {
              setPreview(null);
              setDeactivate(!deactivate);
            }}
          />
          <div className="flex flex-wrap gap-3">
            <Button onClick={runPreview} disabled={busy || chosen.length === 0}>
              Preview {chosen.length || ""} change{chosen.length === 1 ? "" : "s"}
            </Button>
          </div>
          {preview && (
            <section
              aria-labelledby="currency-preview"
              className="rounded-xl border border-gold-300 bg-white p-4"
            >
              <h2 id="currency-preview" className="text-lg font-medium">
                Check before saving
              </h2>
              <ul className="mt-3 divide-y divide-charcoal/10 text-sm">
                {preview.rows.map((r) => (
                  <li key={`${r.kind}:${r.id}`} className="py-2">
                    <span className="font-medium">{r.title}</span>:{" "}
                    {r.before ? r.before.formatted : "no USD price"} →{" "}
                    <strong>{r.after.formatted}</strong>{" "}
                    {r.source ? (
                      <>
                        (KES price {r.source.formatted}
                        {preview.deactivate_source ? ", will be deactivated" : ", kept"})
                      </>
                    ) : (
                      "(no KES price)"
                    )}
                    {r.warning && <span className="block text-xs text-red-800">{r.warning}</span>}
                  </li>
                ))}
              </ul>
              <Button className="mt-4" onClick={apply} disabled={busy}>
                Confirm and save {preview.rows.length} price{preview.rows.length === 1 ? "" : "s"}
              </Button>
            </section>
          )}
        </div>
      )}
    </CommerceStudioShell>
  );
}
