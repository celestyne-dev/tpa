import { useState } from "react";
import { Link } from "react-router";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { usePermissions } from "../../hooks/usePermissions";
import { CommerceStudioShell } from "./CommerceStudioShell";

function Card({ to, value, label, note }) {
  return (
    <Link
      to={to}
      className="block rounded-xl border border-charcoal/10 bg-white p-4 hover:border-sage-600"
    >
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
      <p className="mt-1 text-sm font-medium">{label}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </Link>
  );
}

/** Revenue per currency (live payments only; currencies are never added together). */
function Revenue() {
  const api = useAdminApi();
  const q = useAdminQuery(() => api.reports.revenue({ mode: "live" }), []);
  if (q.error) return <ErrorState title="We couldn't load revenue" onRetry={q.reload} />;
  if (!q.data) return <p className="text-sm text-muted">Loading revenue…</p>;
  const rows = Object.values(q.data.currencies ?? {});
  if (!rows.length)
    return (
      <p className="text-sm text-muted">
        No live payments yet. Test payments are reported separately under Reports.
      </p>
    );
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {rows.map((r) => (
        <li key={r.currency}>
          <Card
            to="/admin/reports/revenue"
            value={r.net.formatted}
            label={`Net revenue in ${r.currency}`}
            note={`${r.paid_orders} paid orders · gross ${r.gross.formatted} · refunds ${r.refunds.formatted}`}
          />
        </li>
      ))}
    </ul>
  );
}

const pct = (v) => (v === null || v === undefined ? "—" : `${v}%`);

/** Checkout funnel and sales per currency, from verified records (never estimated). */
function Funnel() {
  const api = useAdminApi();
  const [mode, setMode] = useState("live");
  const q = useAdminQuery(() => api.commerceStudio.funnel({ mode }), [mode]);
  const toggle = (
    <div role="group" aria-label="Payment mode" className="mb-3 inline-flex rounded-full border">
      {["live", "test"].map((m) => (
        <button
          key={m}
          type="button"
          aria-pressed={mode === m}
          onClick={() => setMode(m)}
          className={`rounded-full px-3 py-1 text-sm ${mode === m ? "bg-sage-700 text-white" : ""}`}
        >
          {m === "live" ? "Live" : "Test"}
        </button>
      ))}
    </div>
  );
  if (q.error) return <ErrorState title="We couldn't load the funnel" onRetry={q.reload} />;
  if (!q.data)
    return (
      <>
        {toggle}
        <p className="text-sm text-muted">Loading the funnel…</p>
      </>
    );
  const f = q.data.funnel;
  const steps = [
    ["Checkouts started", f.checkouts_started],
    ["Payment attempts", f.payment_attempts],
    ["Successful purchases", f.successful_purchases],
    ["Failed payments", f.payments_failed],
    ["Abandoned checkouts", f.abandoned_checkouts],
    ["Conversion", pct(f.conversion_percent)],
    ["New customers", q.data.customers.new],
    ["Returning customers", q.data.customers.returning],
  ];
  return (
    <>
      {toggle}
      {mode === "test" && (
        <p className="mb-3 rounded-lg bg-gold-100 p-2 text-sm">
          Test payments: never counted as revenue.
        </p>
      )}
      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {steps.map(([label, value]) => (
          <div key={label} className="rounded-xl border border-charcoal/10 bg-white p-4">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {q.data.currencies.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Sales per currency ({mode})</caption>
            <thead className="text-xs text-muted uppercase">
              <tr>
                {[
                  "Currency",
                  "Gross",
                  "Discounts",
                  "Refunds",
                  "Net",
                  "Average order",
                  "Memberships",
                  "Courses",
                ].map((h) => (
                  <th key={h} scope="col" className="py-2 pr-3">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-charcoal/10 tabular-nums">
              {q.data.currencies.map((c) => (
                <tr key={c.currency}>
                  <th scope="row" className="py-2 pr-3 font-medium">
                    {c.currency}
                  </th>
                  <td className="py-2 pr-3">{c.gross.formatted}</td>
                  <td className="py-2 pr-3">{c.discounts.formatted}</td>
                  <td className="py-2 pr-3">{c.refunds.formatted}</td>
                  <td className="py-2 pr-3">{c.net.formatted}</td>
                  <td className="py-2 pr-3">{c.average_order_value.formatted}</td>
                  <td className="py-2 pr-3">{c.membership_revenue.formatted}</td>
                  <td className="py-2 pr-3">
                    {c.course_revenue.formatted} ({c.courses_sold})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-muted">
        Carts live in shoppers' browsers and are not tracked. Abandoned checkouts are counted only;
        nobody is emailed about them. Product, category and time-series figures are in{" "}
        <Link to="/admin/analytics" className="underline">
          Analytics (Commerce tab)
        </Link>
        .
      </p>
    </>
  );
}

function Catalogue() {
  const api = useAdminApi();
  const currency = useAdminQuery(() => api.currencyMigration.overview(), []);
  const promos = useAdminQuery(() => api.promotions.list({ status: "active" }), []);
  if (currency.error || promos.error)
    return <ErrorState title="We couldn't load the catalogue summary" />;
  if (!currency.data || !promos.data) return <p className="text-sm text-muted">Loading…</p>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <li>
        <Card
          to="/admin/commerce/currency"
          value={currency.data.missing_target}
          label="Prices still needed in USD"
          note="KES-priced products and membership prices without a USD price."
        />
      </li>
      {currency.data.readiness && (
        <li>
          <Card
            to="/admin/commerce/currency"
            value={currency.data.readiness.ready ? "Ready" : "Not yet"}
            label="USD readiness"
            note={`${currency.data.readiness.published_products_missing} published products, ${currency.data.readiness.published_plans_missing.length} plans and ${currency.data.readiness.paid_courses_missing.length} paid courses without USD.`}
          />
        </li>
      )}
      <li>
        <Card
          to="/admin/commerce/promotions"
          value={promos.data.length}
          label="Active promotions"
          note="Codes and automatic discounts that are switched on."
        />
      </li>
    </ul>
  );
}

export function CommerceOverviewPage() {
  const { canAny } = usePermissions();
  return (
    <CommerceStudioShell
      title="Commerce Studio"
      description="Products, orders, customers, memberships, promotions, currency and payments in one place. Figures come from verified records; test payments are never counted as revenue."
    >
      <div className="space-y-8">
        {canAny("finance.view") && (
          <section aria-labelledby="cs-revenue">
            <h2 id="cs-revenue" className="mb-3 text-lg font-medium">
              Revenue (live)
            </h2>
            <Revenue />
          </section>
        )}
        {canAny("finance.view") && (
          <section aria-labelledby="cs-funnel">
            <h2 id="cs-funnel" className="mb-3 text-lg font-medium">
              Checkout funnel
            </h2>
            <Funnel />
          </section>
        )}
        {canAny("products.view") && (
          <section aria-labelledby="cs-catalogue">
            <h2 id="cs-catalogue" className="mb-3 text-lg font-medium">
              Catalogue
            </h2>
            <Catalogue />
          </section>
        )}
      </div>
    </CommerceStudioShell>
  );
}
