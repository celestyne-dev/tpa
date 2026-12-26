import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatBytes, formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

const OPEN = ["queued", "running", "paused"];
const PAGE = 48;
const FILTERS = [
  ["all", "All"],
  ["failed", "Failed or skipped"],
  ["waiting", "Waiting"],
  ["done", "Done"],
];

const badge = (status) =>
  ({ completed: "published", partial: "pending", paused: "pending" })[status] ?? status;

function matches(item, filter) {
  if (filter === "failed") return ["failed", "skipped"].includes(item.status);
  if (filter === "waiting") return ["pending", "processing"].includes(item.status);
  if (filter === "done") return item.status === "done";
  return true;
}

/** Re-load while a job is open: the background worker does the rendering. */
function usePolling(active, reload, ms = 3000) {
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(() => reload(), ms);
    return () => clearInterval(t);
  }, [active, reload, ms]);
}

export function WorkerStatus({ worker }) {
  if (!worker) return null;
  if (worker.alive)
    return (
      <p className="text-sm text-sage-800" role="status">
        Background image worker is running
        {worker.queued_items ? ` · ${worker.queued_items} image(s) in the queue` : ""}. You can
        close this page; jobs carry on.
      </p>
    );
  return (
    <p className="rounded-lg bg-gold-100 p-3 text-sm text-gold-700" role="status">
      The background image worker isn&apos;t running
      {worker.last_seen ? ` (last seen ${formatDateTime(worker.last_seen)})` : ""}. Jobs wait in the
      queue and start automatically when it is back.
    </p>
  );
}

/** One job: progress, actions and its images. */
function JobDetail({ id, onChanged }) {
  const api = useAdminApi();
  const notify = useNotify();
  const job = useAdminQuery(() => api.quotesStudio.job(id), [id]);
  const [filter, setFilter] = useState("all");
  const [shown, setShown] = useState(PAGE);
  const d = job.data;
  usePolling(OPEN.includes(d?.status), job.reload);
  if (job.error) return <ErrorState title="We couldn't load this job" onRetry={job.reload} />;
  if (!d)
    return (
      <p role="status" className="text-muted">
        Loading job…
      </p>
    );
  const act = async (action) => {
    try {
      await api.quotesStudio.jobAction(id, action);
      job.reload();
      onChanged();
    } catch (err) {
      notify(err.message);
    }
  };
  const items = d.items.filter((i) => matches(i, filter));
  const failed = d.items.filter((i) => ["failed", "skipped"].includes(i.status)).length;
  return (
    <section className="rounded-xl border border-charcoal/10 bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">
          Job {d.id}: {d.template} <StatusBadge status={badge(d.status)} label={d.status} />
        </h2>
        <div className="flex flex-wrap gap-2">
          {d.status === "paused" && (
            <Button size="sm" onClick={() => act("resume")}>
              Resume
            </Button>
          )}
          {OPEN.includes(d.status) && (
            <Button size="sm" variant="secondary" onClick={() => act("cancel")}>
              Cancel
            </Button>
          )}
          {failed > 0 && d.status !== "cancelled" && (
            <Button size="sm" variant="secondary" onClick={() => act("retry")}>
              Retry failed ({failed})
            </Button>
          )}
          {d.done > 0 && (
            <a
              className="inline-flex min-h-9 items-center rounded-full bg-sage-700 px-4 text-sm font-semibold text-white hover:bg-sage-800"
              href={api.quotesStudio.jobZipUrl(d.id)}
            >
              Download all (ZIP)
            </a>
          )}
        </div>
      </div>
      {d.error && (
        <p className="mt-3 rounded-lg bg-gold-100 p-3 text-sm text-gold-700" role="alert">
          {d.error}
        </p>
      )}
      <div
        className="mt-3 h-2 overflow-hidden rounded-full bg-charcoal/10"
        role="progressbar"
        aria-valuenow={d.progress}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`Progress: ${d.done + d.failed} of ${d.total} images`}
      >
        <div className="h-full bg-sage-600 transition-all" style={{ width: `${d.progress}%` }} />
      </div>
      <p className="mt-2 text-sm text-muted" aria-live="polite">
        {d.progress}% · {d.done} done · {d.failed} failed or skipped · {d.pending} waiting
        {d.cancelled ? ` · ${d.cancelled} cancelled` : ""} · {formatBytes(d.bytes_written)}
      </p>
      <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="Show images">
        {FILTERS.map(([key, label]) => (
          <Button
            key={key}
            size="sm"
            variant={filter === key ? "primary" : "outline"}
            aria-pressed={filter === key}
            onClick={() => {
              setFilter(key);
              setShown(PAGE);
            }}
          >
            {label}
          </Button>
        ))}
      </div>
      <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {items.slice(0, shown).map((i) => (
          <li key={i.id} className="rounded-lg border border-charcoal/10 p-2 text-xs">
            {i.status === "done" && i.url ? (
              <a href={i.url} download className="block">
                <img
                  src={i.url}
                  alt=""
                  loading="lazy"
                  className="aspect-square w-full rounded bg-cream object-contain"
                />
              </a>
            ) : (
              <div className="flex aspect-square items-center justify-center rounded bg-cream p-2 text-center">
                {i.withheld
                  ? "Withheld: the quote's rights or status no longer allow distribution."
                  : ["failed", "skipped"].includes(i.status)
                    ? i.error
                    : i.status === "processing"
                      ? "Rendering…"
                      : i.status}
              </div>
            )}
            <p className="mt-1 line-clamp-2">“{i.quote_text}”</p>
            <p className="text-muted">
              {i.size} · {i.status}
              {i.attempts > 1 ? ` · ${i.attempts} attempts` : ""}
              {i.next_attempt_at ? ` · next try ${formatDateTime(i.next_attempt_at)}` : ""}
            </p>
            {i.warnings?.map((w) => (
              <p key={w} className="text-gold-700">
                {w}
              </p>
            ))}
          </li>
        ))}
      </ul>
      {items.length > shown && (
        <Button className="mt-4" variant="secondary" onClick={() => setShown((n) => n + PAGE)}>
          Show more ({items.length - shown} more)
        </Button>
      )}
      {items.length === 0 && <p className="mt-4 text-sm text-muted">No images in this view.</p>}
    </section>
  );
}

export function ImageJobsPage() {
  const api = useAdminApi();
  const [params, setParams] = useSearchParams();
  const jobs = useAdminQuery(() => api.quotesStudio.jobs(), []);
  const list = jobs.data?.jobs ?? [];
  usePolling(
    list.some((j) => OPEN.includes(j.status)),
    jobs.reload,
    5000,
  );
  const open = params.get("job");
  if (jobs.error) return <ErrorState title="We couldn't load image jobs" onRetry={jobs.reload} />;
  return (
    <QuotesStudioShell
      title="Image jobs"
      description="Batch graphics are made by a background worker on the server. Finished files stay downloadable for 14 days; graphics saved to the Media Library stay until you delete them there."
    >
      <WorkerStatus worker={jobs.data?.worker} />
      {open && <JobDetail id={Number(open)} onChanged={jobs.reload} />}
      <ul className="mt-6 divide-y divide-charcoal/10 rounded-xl border border-charcoal/10 bg-white">
        {list.map((j) => (
          <li key={j.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <button
              type="button"
              className="flex-1 text-left hover:underline"
              onClick={() => setParams({ job: String(j.id) })}
            >
              Job {j.id} · {j.template} · {j.done}/{j.total} ({j.progress}%)
            </button>
            <span className="text-xs text-muted">
              {formatDateTime(j.created_at)} · {j.created_by}
            </span>
            <StatusBadge status={badge(j.status)} label={j.status} />
            {!["queued", "running"].includes(j.status) && (
              <button
                type="button"
                className="text-xs text-red-700 hover:underline"
                onClick={async () => {
                  if (
                    window.confirm(
                      "Delete this job and its download files? Media Library images stay.",
                    )
                  ) {
                    await api.quotesStudio.deleteJob(j.id);
                    jobs.reload();
                  }
                }}
              >
                Delete
              </button>
            )}
          </li>
        ))}
        {list.length === 0 && (
          <li className="px-4 py-6 text-sm text-muted">
            No image jobs yet. Start one in Image Studio.
          </li>
        )}
      </ul>
    </QuotesStudioShell>
  );
}
