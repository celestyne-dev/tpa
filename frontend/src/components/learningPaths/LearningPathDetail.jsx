import { ArrowRight, CheckCircle2, Circle, Clock, Layers, Lock, PlayCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { FORMAT_LABELS, LEVEL_LABELS, formatMinutes } from "@/components/courses/courseFormat";
import { useShopApi } from "@/components/products/shopApiContext";
import { Seo } from "@/components/seo/Seo";
import { Badge } from "@/components/ui/Badge";
import { Breadcrumbs } from "@/components/ui/Breadcrumbs";
import { Button, ButtonLink } from "@/components/ui/Button";
import { Container } from "@/components/ui/Container";
import { ContentImage } from "@/components/ui/ContentImage";
import { routes } from "@/config/navigation";
import { useAccountStatus } from "@/hooks/useAccountStatus";
import { breadcrumbJsonLd, learningPathJsonLd } from "@/utils/structuredData";
import { LearningPathCard } from "./LearningPathCard";

const STATE_LABELS = {
  completed: "Completed",
  in_progress: "In progress",
  not_started: "Not started",
  needs_access: "Needs purchase or membership",
  access_ended: "Access ended",
  unavailable: "Currently unavailable",
};

/**
 * The learner's own progress (loaded in the browser; prerendered HTML shows the neutral
 * call to action). Starting a path never enrols you in its programmes.
 */
function PathProgress({ path }) {
  const { status } = useAccountStatus();
  const shopApi = useShopApi();
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (status !== "signed_in") return undefined;
    let live = true;
    shopApi
      .learningPathProgress(path.slug)
      .then((res) => live && setProgress(res.data))
      .catch(() => live && setProgress(null));
    return () => {
      live = false;
    };
  }, [status, shopApi, path.slug]);

  const start = async () => {
    setError("");
    try {
      setProgress((await shopApi.startLearningPath(path.slug)).data);
    } catch (err) {
      setError(err.message);
    }
  };

  if (status !== "signed_in") {
    return (
      <div className="space-y-3">
        <ButtonLink
          to={`${routes.signIn}?next=${encodeURIComponent(routes.learningPath(path.slug))}`}
          size="lg"
        >
          Sign in to start this path <ArrowRight aria-hidden className="size-5" />
        </ButtonLink>
        <p className="text-sm text-muted">
          Track your progress across every programme in the path.
        </p>
      </div>
    );
  }
  if (!progress) return <p className="text-sm text-muted">Loading your progress…</p>;
  const next = progress.next;
  return (
    <div className="space-y-3" aria-live="polite">
      {progress.started ? (
        <>
          <div>
            <div className="flex justify-between text-sm">
              <span>{progress.completed ? "Path complete" : "Your progress"}</span>
              <span>{progress.percent}%</span>
            </div>
            <div
              className="mt-1 h-2 rounded-full bg-sage-100"
              role="progressbar"
              aria-valuenow={progress.percent}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Path progress"
            >
              <div
                className="h-2 rounded-full bg-sage-600"
                style={{ width: `${progress.percent}%` }}
              />
            </div>
            <p className="mt-1 text-xs text-muted">
              {progress.required_completed} of {progress.required_total} required programmes
              complete
            </p>
          </div>
          {next && !progress.completed && (
            <ButtonLink to={routes.course(next)} size="lg">
              Continue learning <ArrowRight aria-hidden className="size-5" />
            </ButtonLink>
          )}
        </>
      ) : (
        <Button size="lg" onClick={start}>
          Start this learning path
        </Button>
      )}
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
      <p className="text-xs text-muted">{progress.rules}</p>
      <ul className="sr-only">
        {progress.items.map((i) => (
          <li key={i.course.slug ?? i.course.title}>
            {i.course.title}: {STATE_LABELS[i.state]}
          </li>
        ))}
      </ul>
      <ProgressStates items={progress.items} />
    </div>
  );
}

function ProgressStates({ items }) {
  return (
    <ul aria-label="Programme progress" className="space-y-1 text-sm">
      {items.map((i) => {
        const Icon =
          i.state === "completed"
            ? CheckCircle2
            : i.locked
              ? Lock
              : i.state === "in_progress"
                ? PlayCircle
                : Circle;
        return (
          <li key={i.course.slug ?? i.course.title} className="flex items-center gap-2">
            <Icon aria-hidden className="size-4 text-sage-700" />
            <span className="flex-1">{i.course.title}</span>
            <span className="text-xs text-muted">
              {i.locked ? "Locked (finish earlier steps first)" : STATE_LABELS[i.state]}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function LearningPathDetail({ path }) {
  const crumbs = [
    { name: "Home", href: routes.home },
    { name: "Learning paths", href: routes.learningPaths },
    { name: path.title, href: routes.learningPath(path.slug) },
  ];
  const stages = new Map((path.stages ?? []).map((s) => [s.key, s]));
  // A stage heading before the first programme of each stage.
  const headings = path.curriculum.map((item, n) => {
    const key = item.stage?.key ?? null;
    const previous = n > 0 ? (path.curriculum[n - 1].stage?.key ?? null) : null;
    return key && key !== previous ? (stages.get(key) ?? item.stage) : null;
  });
  return (
    <>
      <Seo
        title={path.seo?.title ?? path.title}
        description={path.seo?.description ?? path.summary}
        path={routes.learningPath(path.slug)}
        image={path.seo?.image ?? undefined}
        noIndex={path.seo?.noindex}
        jsonLd={[learningPathJsonLd(path), breadcrumbJsonLd(crumbs)]}
      />
      <div className="border-b border-charcoal/[0.06] bg-cream">
        <Container size="wide" className="py-10 sm:py-14">
          <Breadcrumbs items={crumbs} />
          <div className="mt-6 grid gap-10 lg:grid-cols-[1fr_22rem] lg:items-start">
            <div>
              <div className="flex flex-wrap gap-2">
                <Badge tone="sage">Learning path</Badge>
                {path.level && <Badge tone="outline">{LEVEL_LABELS[path.level]}</Badge>}
                {path.category && <Badge tone="outline">{path.category.name}</Badge>}
              </div>
              <h1 className="mt-4 text-4xl font-medium sm:text-5xl">{path.title}</h1>
              {path.subtitle && <p className="mt-3 text-xl text-sage-800">{path.subtitle}</p>}
              <p className="mt-5 max-w-2xl text-lg text-muted">{path.summary}</p>
              <ul className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-[0.95rem]">
                <li className="inline-flex items-center gap-2">
                  <Layers aria-hidden className="size-5 text-sage-700" /> {path.programme_count}{" "}
                  programmes
                </li>
                {path.total_minutes > 0 && (
                  <li className="inline-flex items-center gap-2">
                    <Clock aria-hidden className="size-5 text-sage-700" /> About{" "}
                    {formatMinutes(path.total_minutes)}
                  </li>
                )}
              </ul>
              {path.author && (
                <p className="mt-6 text-sm text-muted">
                  Guided by <span className="font-medium text-charcoal">{path.author.name}</span>
                </p>
              )}
            </div>
            <aside
              aria-label="Your learning path"
              className="rounded-[var(--radius-card)] border border-charcoal/10 bg-white p-6 shadow-soft"
            >
              {path.cover && (
                <div className="relative mb-4 aspect-[16/9] overflow-hidden rounded-xl">
                  <ContentImage
                    image={path.cover}
                    fill
                    priority
                    sizes="22rem"
                    className="object-cover"
                  />
                </div>
              )}
              <PathProgress path={path} />
            </aside>
          </div>
        </Container>
      </div>
      <Container size="wide" className="grid gap-10 py-12 lg:grid-cols-[1fr_22rem]">
        <div className="space-y-10">
          {path.introduction && <p className="text-lg whitespace-pre-line">{path.introduction}</p>}
          {path.objectives?.length > 0 && (
            <section aria-labelledby="outcomes-heading">
              <h2 id="outcomes-heading" className="text-2xl font-medium">
                What you will learn
              </h2>
              <ul className="mt-4 list-disc space-y-1 pl-5">
                {path.objectives.map((o) => (
                  <li key={o}>{o}</li>
                ))}
              </ul>
            </section>
          )}
          <section aria-labelledby="curriculum-heading">
            <h2 id="curriculum-heading" className="text-2xl font-medium">
              The path
            </h2>
            <p className="mt-2 text-sm text-muted">
              {path.order_mode === "sequential"
                ? "Take the programmes in order."
                : "Recommended order; you can start anywhere."}{" "}
              Each programme keeps its own access: free programmes open after you enrol, premium
              ones need a purchase or membership.
            </p>
            <ol className="mt-6 space-y-3">
              {path.curriculum.map((item, n) => {
                const stage = headings[n];
                return (
                  <li key={item.course.slug}>
                    {stage && <h3 className="mt-6 mb-2 text-lg font-semibold">{stage.title}</h3>}
                    <div className="rounded-2xl border border-charcoal/10 bg-white p-5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm text-muted">{item.position}.</span>
                        <Link
                          to={routes.course(item.course.slug)}
                          className="font-medium underline-offset-4 hover:underline"
                        >
                          {item.course.title}
                        </Link>
                        <Badge tone="outline">
                          {FORMAT_LABELS[item.course.format] ?? "Course"}
                        </Badge>
                        <Badge tone={item.course.is_free ? "sage" : "gold"}>
                          {item.course.is_free ? "Free" : "Premium"}
                        </Badge>
                        {!item.required && <Badge tone="outline">Optional</Badge>}
                        {item.course.availability === "coming_soon" && (
                          <Badge tone="outline">Coming soon</Badge>
                        )}
                      </div>
                      {item.course.summary && (
                        <p className="mt-2 text-sm text-muted">{item.course.summary}</p>
                      )}
                      {item.note && <p className="mt-2 text-sm">{item.note}</p>}
                    </div>
                  </li>
                );
              })}
            </ol>
            {path.unavailable_count > 0 && (
              <p className="mt-3 text-sm text-muted">
                {path.unavailable_count} more programme
                {path.unavailable_count === 1 ? " is" : "s are"} coming later.
              </p>
            )}
          </section>
          {path.completion_guidance && (
            <section aria-labelledby="completion-heading">
              <h2 id="completion-heading" className="text-2xl font-medium">
                Completing the path
              </h2>
              <p className="mt-2 whitespace-pre-line">{path.completion_guidance}</p>
            </section>
          )}
        </div>
        <aside className="space-y-6 text-sm">
          {path.audience?.length > 0 && (
            <section>
              <h2 className="font-semibold">Who it is for</h2>
              <ul className="mt-2 list-disc pl-5">
                {path.audience.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </section>
          )}
          {path.skills?.length > 0 && (
            <section>
              <h2 className="font-semibold">Skills</h2>
              <div className="mt-2 flex flex-wrap gap-2">
                {path.skills.map((s) => (
                  <Badge key={s} tone="outline">
                    {s}
                  </Badge>
                ))}
              </div>
            </section>
          )}
        </aside>
      </Container>
      {path.related?.length > 0 && (
        <Container size="wide" className="pb-16">
          <h2 className="text-2xl font-medium">Related learning paths</h2>
          <div className="mt-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {path.related.map((p) => (
              <LearningPathCard key={p.slug} path={p} />
            ))}
          </div>
        </Container>
      )}
    </>
  );
}
