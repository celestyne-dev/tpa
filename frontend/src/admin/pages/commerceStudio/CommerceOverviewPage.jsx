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
