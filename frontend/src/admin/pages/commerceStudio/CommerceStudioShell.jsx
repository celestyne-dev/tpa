import { NavLink } from "react-router";
import { cn } from "@/utils/format";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { usePermissions } from "../../hooks/usePermissions";

/**
 * Commerce Studio: one entry point for everything that sells. It links to the existing
 * product, order, customer, membership and payment screens (nothing is duplicated) and
 * adds Promotions and Currency. Each tab only shows for staff who can open it.
 */
export const COMMERCE_TABS = [
  {
    to: "/admin/commerce",
    label: "Overview",
    anyOf: ["products.view", "orders.view", "finance.view"],
  },
  { to: "/admin/products", label: "Products", anyOf: ["products.view"] },
  { to: "/admin/product-collections", label: "Categories & collections", anyOf: ["products.view"] },
  { to: "/admin/bundles", label: "Bundles", anyOf: ["products.view"] },
  { to: "/admin/orders", label: "Orders & refunds", anyOf: ["orders.view"] },
  { to: "/admin/customers", label: "Customers", anyOf: ["customers.view"] },
  {
    to: "/admin/entitlements",
    label: "Entitlements",
    anyOf: ["entitlements.view", "downloads.audit"],
  },
  { to: "/admin/membership-plans", label: "Memberships", anyOf: ["memberships.view"] },
  { to: "/admin/commerce/promotions", label: "Promotions", anyOf: ["products.view"] },
  { to: "/admin/commerce/currency", label: "Currency", anyOf: ["products.view"] },
  { to: "/admin/reports/revenue", label: "Reports", anyOf: ["finance.view"] },
  {
    to: "/admin/payments",
    label: "Payments",
    anyOf: ["payments.configure", "payments.view_events"],
  },
  { to: "/admin/studio/import?kind=product", label: "Import & export", anyOf: ["products.create"] },
];

export function CommerceStudioShell({ title, description, actions, children }) {
  const { canAny } = usePermissions();
  const tabs = COMMERCE_TABS.filter((t) => canAny(...t.anyOf));
  return (
    <>
      <AdminPageHeader
        title={title}
        description={description}
        breadcrumbs={[{ label: "Commerce Studio", to: "/admin/commerce" }, { label: title }]}
        actions={actions}
      />
      <nav
        aria-label="Commerce Studio"
        className="-mx-1 mb-6 overflow-x-auto pb-1 md:overflow-visible"
      >
        <ul className="flex gap-1 px-1 text-sm whitespace-nowrap md:flex-wrap">
          {tabs.map((t) => (
            <li key={t.to}>
              <NavLink
                to={t.to}
                end
                className={({ isActive }) =>
                  cn(
                    "inline-flex min-h-9 items-center rounded-full px-3 font-medium",
                    isActive
                      ? "bg-sage-700 text-white"
                      : "text-muted hover:bg-sage-50 hover:text-charcoal",
                  )
                }
              >
                {t.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      {children}
    </>
  );
}
