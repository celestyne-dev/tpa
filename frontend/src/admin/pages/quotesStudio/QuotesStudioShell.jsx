import { NavLink } from "react-router";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { cn } from "@/utils/format";

const TABS = [
  ["", "Overview"],
  ["quotes", "All quotes"],
  ["/admin/quotes", "Quote collections"],
  ["affirmations", "Affirmations"],
  ["categories", "Categories & themes"],
  ["authors", "Authors & sources"],
  ["daily", "Daily content"],
  ["images", "Image Studio"],
  ["jobs", "Image jobs"],
  ["import-export", "Import & export"],
  ["quality", "Editorial quality"],
  ["analytics", "Analytics"],
  ["homepage", "Quotes pages"],
];

/** Quotes Studio: one area with its own sub-navigation (keeps the main menu short). */
export function QuotesStudioShell({ title, description, actions, children }) {
  return (
    <>
      <AdminPageHeader
        title={title}
        description={description}
        breadcrumbs={[{ label: "Quotes Studio", to: "/admin/quotes-studio" }, { label: title }]}
        actions={actions}
      />
      <nav aria-label="Quotes Studio" className="-mx-1 mb-6 overflow-x-auto pb-1">
        <ul className="flex gap-1 px-1 text-sm whitespace-nowrap">
          {TABS.map(([to, text]) => (
            <li key={text}>
              <NavLink
                to={to.startsWith("/") ? to : `/admin/quotes-studio${to ? `/${to}` : ""}`}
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
                {text}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      {children}
    </>
  );
}
