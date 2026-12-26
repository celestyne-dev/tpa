# Quotes Studio: background image worker

Image Studio jobs are rendered by a dedicated background worker. Nobody needs to keep the Image jobs page open. Jobs carry on after the administrator closes the CMS, logs out or refreshes the page, and they resume after a restart.

| | |
| --- | --- |
| Command | `flask --app wsgi quotes image-worker --interval 5` |
| Production unit | `tpa-production-quote-images.service`. It is created by `deploy/quotes-studio/production-deploy.sh` and removed by the rollback script. The example is `deploy/systemd/tpa-quote-images.service.example`. |
| Runs as | the API's service user and group, with the publishing worker's environment files, from the release checkout |
| Writes | only `MEDIA_ROOT` (private job files and public Media Library files of saved graphics) and the instance folder. `ProtectSystem=strict` makes everything else read-only. |
| Status | `flask quotes image-worker-status` prints JSON and exits 1 when the worker isn't alive. The Image jobs page shows the same. |

## How it keeps work safe

- **One item at a time, claimed atomically.** An item moves from `pending` to `processing` with a conditional update. That update records the worker's name and a lease expiry, so two workers can never render the same image. If a second worker races for the same item, its update changes nothing and it moves on.
- **Crash recovery.** If the worker is killed mid-render (power loss, `kill -9`, out of memory), the item's lease expires (`QUOTE_IMAGE_LEASE_SECONDS`, default 180 s, always at least the time limit plus 30 s). The item then goes back to the queue. After `MAX_ATTEMPTS` (3) it is marked failed with a reason. Recovery runs at worker start-up and hourly.
- **Graceful stop.** On SIGTERM (systemd stop or restart, deployment), the worker finishes the image it is rendering, then exits. `TimeoutStopSec=90` allows for that.
- **Retries.** Unexpected errors and time-outs are retried with back-off: 30 s, then 60 s. "The text doesn't fit at this size" is final, because it would fail again; the text is never truncated. Admins can **Retry failed** at any time.
- **Cancellation.** **Cancel** stops new items immediately. An image already rendering is discarded when it finishes; nothing is written.
- **Time limit.** Each image has `QUOTE_IMAGE_ITEM_SECONDS` (default 60 s).
- **Storage limits, checked before every file is written:**
  - the Image Studio quota (`QUOTE_IMAGE_STORAGE_MB`, default 1024 MB);
  - minimum free disk space on the media volume (`QUOTE_IMAGE_MIN_FREE_MB`, default 2048 MB).

  When either is reached, the job **pauses** with an explanation. After space is freed, **Resume** continues it.
- **Rights.** Before rendering and again before writing, the worker checks that the quote's rights and review still allow graphics. If they don't, the item is skipped with a reason.
- **Clean-up.** Every hour the worker:
  - deletes finished jobs older than `QUOTE_IMAGE_JOB_RETENTION_DAYS` (default 14), with their private files. Media Library assets are never deleted.
  - re-checks every generated graphic against its quote's current rights and status (see ARCHITECTURE.md, "Graphics lifecycle").

## Why it can't slow the site down

- It is a separate process. API requests never render batch images; the old `/run` endpoint was removed.
- It runs at lower priority: `Nice=10`, `CPUWeight=20`, `IOSchedulingClass=idle`.
- It has hard caps: `CPUQuota=50%` (half of one core), `MemoryHigh=640M`, `MemoryMax=768M` and `TasksMax=32`.
- Database transactions are short. Rendering happens outside them, and the worker commits after each image.
- The publishing worker and site builds are independent. A rebuild is requested only when a quote's public graphic is withheld or reinstated.

## Operations

```bash
systemctl status tpa-production-quote-images
journalctl -u tpa-production-quote-images -n 100
cd <release>/backend && sudo -u <service user> .venv/bin/flask --app wsgi quotes image-worker-status
sudo -u <service user> .venv/bin/flask --app wsgi quotes image-worker --check   # storage writable?
```

If the worker is stopped, jobs simply wait in the queue. Starting it again resumes them.

Exit code 78 means media storage is not writable. systemd doesn't restart it in a loop: fix the permissions, then `systemctl restart tpa-production-quote-images`.
