import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatBytes, formatDateTime } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotesStudioShell } from "./QuotesStudioShell";

/** One job: progress (the page drives short processing steps while it is open). */
function JobDetail({ id, onChanged }) {
  const api = useAdminApi();
  const notify = useNotify();
  const job = useAdminQuery(() => api.quotesStudio.job(id), [id]);
  const running = useRef(false);
  const status = job.data?.status;
  const reload = job.reload;
  useEffect(() => {
    if (!["queued", "running"].includes(status)) return undefined;
    let live = true;
    const step = async () => {
      if (running.current || !live) return;
      running.current = true;
      try {
        await api.quotesStudio.jobAction(id, "run");
        if (live) await reload();
      } catch (err) {
        notify(err.message);
      } finally {
        running.current = false;
      }
    };
    const t = setInterval(step, 1500);
    step();
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [api, id, status, reload, notify]);
  if (job.error) return <ErrorState title="We couldn't load this job" onRetry={job.reload} />;
  const d = job.data;
  if (!d)
    return (
      <p role="status" className="text-muted">
        Loading job…
      </p>
    );
  const pct = d.total ? Math.round(((d.done + d.failed) / d.total) * 100) : 0;
  const act = async (action) => {
    try {
      await api.quotesStudio.jobAction(id, action);
      job.reload();
      onChanged();
    } catch (err) {
      notify(err.message);
    }
  };
  return (
    <section className="rounded-xl border border-charcoal/10 bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">
          Job {d.id}: {d.template}{" "}
          <StatusBadge
            status={
              d.status === "completed" ? "published" : d.status === "partial" ? "pending" : d.status
            }
            label={d.status}
          />
        </h2>
        <div className="flex flex-wrap gap-2">
          {["queued", "running"].includes(d.status) && (
            <Button size="sm" variant="secondary" onClick={() => act("cancel")}>
              Cancel
            </Button>
          )}
          {d.failed > 0 && !["queued", "running"].includes(d.status) && (
            <Button size="sm" variant="secondary" onClick={() => act("retry")}>
              Retry failed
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
      <div
        className="mt-3 h-2 overflow-hidden rounded-full bg-charcoal/10"
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Progress"
      >
        <div className="h-full bg-sage-600 transition-all" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-2 text-sm text-muted">
        {d.done} done · {d.failed} failed · {d.pending} waiting · {formatBytes(d.bytes_written)}
        {["queued", "running"].includes(d.status) &&
          " · keep this page open, or the server timer continues later"}
      </p>
      <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {d.items.map((i) => (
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
                {i.status === "failed" ? i.error : i.status}
              </div>
            )}
            <p className="mt-1 line-clamp-2">“{i.quote_text}”</p>
            <p className="text-muted">
              {i.size} · {i.status}
              {i.attempts > 1 ? ` · ${i.attempts} attempts` : ""}
            </p>
            {i.warnings?.map((w) => (
              <p key={w} className="text-gold-700">
                {w}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ImageJobsPage() {
  const api = useAdminApi();
  const [params, setParams] = useSearchParams();
  const jobs = useAdminQuery(() => api.quotesStudio.jobs(), []);
  const open = params.get("job");
  if (jobs.error) return <ErrorState title="We couldn't load image jobs" onRetry={jobs.reload} />;
  return (
    <QuotesStudioShell
      title="Image jobs"
      description="Batch graphics. Finished files stay downloadable for 14 days; graphics saved to the Media Library stay until you delete them there."
    >
      {open && <JobDetail id={Number(open)} onChanged={jobs.reload} />}
      <ul className="mt-6 divide-y divide-charcoal/10 rounded-xl border border-charcoal/10 bg-white">
        {(jobs.data ?? []).map((j) => (
          <li key={j.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <button
              type="button"
              className="flex-1 text-left hover:underline"
              onClick={() => setParams({ job: String(j.id) })}
            >
              Job {j.id} · {j.template} · {j.done}/{j.total}
            </button>
            <span className="text-xs text-muted">
              {formatDateTime(j.created_at)} · {j.created_by}
            </span>
            <StatusBadge
              status={j.status === "completed" ? "published" : j.status}
              label={j.status}
            />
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
        {jobs.data?.length === 0 && (
          <li className="px-4 py-6 text-sm text-muted">
            No image jobs yet. Start one in Image Studio.
          </li>
        )}
      </ul>
    </QuotesStudioShell>
  );
}
