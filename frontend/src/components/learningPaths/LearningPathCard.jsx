import { Route } from "lucide-react";
import { Link } from "react-router";
import { LEVEL_LABELS, formatMinutes } from "@/components/courses/courseFormat";
import { Badge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { ContentImage } from "@/components/ui/ContentImage";
import { routes } from "@/config/navigation";

export function LearningPathCard({ path, headingLevel: Heading = "h3" }) {
  return (
    <Card tone="white" className="group relative flex h-full flex-col overflow-hidden">
      <div className="relative aspect-[16/9] bg-cream">
        {path.thumbnail ? (
          <ContentImage
            image={path.thumbnail}
            fill
            sizes="(min-width: 1024px) 30vw, 100vw"
            className="object-cover"
          />
        ) : (
          <div className="grid size-full place-items-center bg-gradient-to-br from-sage-100 to-cream">
            <Route aria-hidden className="size-10 text-sage-700" />
          </div>
        )}
      </div>
      <div className="flex flex-1 flex-col p-6">
        <div className="flex flex-wrap gap-2">
          <Badge tone="sage">Learning path</Badge>
          {path.level && <Badge tone="outline">{LEVEL_LABELS[path.level]}</Badge>}
        </div>
        <Heading className="mt-4 text-xl font-medium">
          <Link
            to={routes.learningPath(path.slug)}
            className="after:absolute after:inset-0 hover:text-sage-800 focus-visible:outline-none"
          >
            {path.title}
          </Link>
        </Heading>
        {path.summary && <p className="mt-2 flex-1 text-muted">{path.summary}</p>}
        <p className="mt-4 text-sm text-muted">
          {path.programme_count} programme{path.programme_count === 1 ? "" : "s"}
          {path.total_minutes ? ` · ${formatMinutes(path.total_minutes)}` : ""}
        </p>
      </div>
    </Card>
  );
}
