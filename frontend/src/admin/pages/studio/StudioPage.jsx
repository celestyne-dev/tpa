import { Link } from "react-router";
import { AdminPageHeader } from "../../components/AdminPageHeader";
import { usePermissions } from "../../hooks/usePermissions";
import { STUDIO_GROUPS, visibleItems } from "./studioShortcuts";

export function StudioPage() {
  const { can } = usePermissions();
  const groups = STUDIO_GROUPS.map((g) => ({ ...g, items: visibleItems(g.items, can) })).filter(
    (g) => g.items.length,
  );
  return (
    <>
      <AdminPageHeader
        title="Publishing Studio"
        description="Start, import and manage content in one place. Imports always create drafts; publishing stays a separate, explicit step."
        breadcrumbs={[{ label: "Publishing Studio" }]}
      />
      <div className="space-y-8">
        {groups.map((group) => (
          <section key={group.title} aria-labelledby={`studio-${group.title}`}>
            <h2 id={`studio-${group.title}`} className="mb-3 text-lg font-medium">
              {group.title}
            </h2>
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.label}>
                    <Link
                      to={item.to}
                      className="hover:border-sage-400 flex h-full gap-4 rounded-2xl border border-charcoal/10 bg-white p-4 transition hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sage-600"
                    >
                      <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-sage-700" />
                      <span>
                        <span className="block font-medium text-charcoal">{item.label}</span>
                        <span className="mt-1 block text-sm text-muted">{item.description}</span>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        {!groups.length && (
          <p className="text-muted">Your role does not include any publishing tools.</p>
        )}
      </div>
    </>
  );
}
