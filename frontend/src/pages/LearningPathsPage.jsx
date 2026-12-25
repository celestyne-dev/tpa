import { Route } from "lucide-react";
import { LearningPathCard } from "@/components/learningPaths/LearningPathCard";
import { Seo } from "@/components/seo/Seo";
import { ButtonLink } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { PageHeader } from "@/components/ui/PageHeader";
import { Section } from "@/components/ui/Section";
import { CardGridSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { useLearningPaths } from "@/hooks/useContent";
import { breadcrumbJsonLd } from "@/utils/structuredData";

export function LearningPathsPage() {
  const { data: paths, isLoading, isError, retry } = useLearningPaths();
  const empty = !isLoading && !isError && (paths ?? []).length === 0;
  const crumbs = [
    { name: "Home", href: routes.home },
    { name: "Learning paths", href: routes.learningPaths },
  ];
  return (
    <>
      <Seo
        title="Learning Paths — Guided Routes Through Our Courses"
        description="Learning paths bring Think Positive Always courses, masterclasses and challenges together in a recommended order, so you always know what to learn next."
        path={routes.learningPaths}
        noIndex={empty}
        jsonLd={[breadcrumbJsonLd(crumbs)]}
      />
      <PageHeader
        eyebrow="Learning paths"
        title="Know what to learn next"
        description="Guided routes through our courses, masterclasses and challenges. Each programme keeps its own access."
        breadcrumbs={crumbs}
      />
      <Section aria-labelledby="paths-heading">
        <h2 id="paths-heading" className="sr-only">
          Learning paths
        </h2>
        {isError && <ErrorState title="We couldn't load the learning paths" onRetry={retry} />}
        {isLoading && <CardGridSkeleton />}
        {empty && (
          <EmptyState
            icon={Route}
            title="Learning paths are coming soon"
            description="Meanwhile, browse all courses."
            action={<ButtonLink to={routes.courses}>Browse courses</ButtonLink>}
          />
        )}
        {(paths ?? []).length > 0 && (
          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {paths.map((p) => (
              <LearningPathCard key={p.slug} path={p} headingLevel="h3" />
            ))}
          </div>
        )}
      </Section>
    </>
  );
}
