import { useParams } from "react-router";
import { LearningPathDetail } from "@/components/learningPaths/LearningPathDetail";
import { Seo } from "@/components/seo/Seo";
import { Container } from "@/components/ui/Container";
import { ErrorState } from "@/components/ui/ErrorState";
import { ArticleSkeleton } from "@/components/ui/Skeleton";
import { routes } from "@/config/navigation";
import { useLearningPath } from "@/hooks/useContent";
import { NotFoundPage } from "./NotFoundPage";

export function LearningPathDetailPage() {
  const { slug } = useParams();
  const { data: path, isLoading, isNotFound, isError, retry } = useLearningPath(slug);
  if (isNotFound) return <NotFoundPage />;
  if (isError)
    return (
      <Container className="py-20">
        <Seo title="Learning path unavailable" path={routes.learningPath(slug)} noIndex />
        <ErrorState title="We couldn't load this learning path" onRetry={retry} />
      </Container>
    );
  if (isLoading || !path) return <ArticleSkeleton />;
  return <LearningPathDetail path={path} />;
}
