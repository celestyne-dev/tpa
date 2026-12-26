import { useState } from "react";
import { Link } from "react-router";
import { Button, ButtonLink } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { useAdminApi } from "../../adminApiContext";
import { SelectField, TextField } from "../../components/Fields";
import { Modal } from "../../components/Modal";
import { useNotify } from "../../components/notifyContext";
import { StatusBadge } from "../../components/StatusBadge";
import { useAdminQuery } from "../../hooks/useAdminQuery";
import { QuotePicker } from "./QuotePicker";
import { QuotesStudioShell } from "./QuotesStudioShell";

const iso = (d) => d.toISOString().slice(0, 10);
function monthRange(offset) {
  const now = new Date();
  const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + offset, 1));
  const end = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0));
  return [
    iso(start),
    iso(end),
    start.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }),
  ];
}

function Settings({ onSaved }) {
  const api = useAdminApi();
  const notify = useNotify();
  const q = useAdminQuery(() => api.quotesStudio.dailySettings(), []);
  const [form, setForm] = useState(null);
  const data = form ?? q.data;
  if (!data) return null;
  const save = async () => {
    try {
      await api.quotesStudio.saveDailySettings({
        timezone: data.timezone,
        fallback: data.fallback,
        repeat_days: Number(data.repeat_days),
      });
      notify("Daily settings saved.");
      setForm(null);
      q.reload();
      onSaved();
    } catch (err) {
      notify(err.message);
    }
  };
  return (
    <details className="mb-6 rounded-xl border border-charcoal/10 bg-white p-4">
      <summary className="cursor-pointer font-semibold">
        Settings: timezone {q.data.timezone}, today is {q.data.today}
      </summary>
      <p className="mt-3 max-w-3xl text-sm text-muted">
        Each day's item is shown from 00:00 to 23:59 in this timezone, the same item for every
        visitor worldwide (Africa/Nairobi is UTC+3: a new day starts at 21:00 UTC). The site
        rebuilds automatically a few minutes after midnight, and pages also fetch today's item when
        they open.
      </p>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <TextField
          label="Timezone (IANA)"
          value={data.timezone}
          onChange={(e) => setForm({ ...data, timezone: e.target.value })}
        />
        <SelectField
          label="When nothing is scheduled"
          value={data.fallback}
          onChange={(e) => setForm({ ...data, fallback: e.target.value })}
          options={[
            { value: "rotate", label: "Rotate through eligible quotes" },
            { value: "none", label: "Show nothing" },
          ]}
        />
        <TextField
          label="Don't repeat within (days)"
          type="number"
          min={0}
          max={365}
          value={data.repeat_days}
          onChange={(e) => setForm({ ...data, repeat_days: e.target.value })}
        />
      </div>
      <Button className="mt-3" size="sm" onClick={save} disabled={!form}>
        Save settings
      </Button>
    </details>
  );
}

/** Quote of the Day / Affirmation of the Day: a month calendar, auto-fill, import. */
export function DailyContentPage() {
  const api = useAdminApi();
  const notify = useNotify();
  const [kind, setKind] = useState("quote");
  const [offset, setOffset] = useState(0);
  const [from, to, monthLabel] = monthRange(offset);
  const cal = useAdminQuery(() => api.quotesStudio.daily({ kind, from, to }), [kind, from, to]);
  const [picking, setPicking] = useState(null);
  const schedule = async (day, quote, extra = {}) => {
    try {
      await api.quotesStudio.schedule({ kind, day, quote_id: quote.id, ...extra });
      setPicking(null);
      cal.reload();
    } catch (err) {
      const details = err.details ?? {};
      if (
        (details.replace || details.allow_repeat) &&
        window.confirm(`${err.message}\n\nContinue?`)
      ) {
        return schedule(day, quote, { ...extra, replace: true, allow_repeat: true });
      }
      notify(err.message);
    }
  };
  const fill = async () => {
    try {
      const res = await api.quotesStudio.fillDaily({ kind, from, to });
      notify(`Filled ${res.data.filled} day(s) from ${res.data.pool} eligible quotes.`);
      cal.reload();
    } catch (err) {
      notify(err.message);
    }
  };
  if (cal.error) return <ErrorState title="We couldn't load the schedule" onRetry={cal.reload} />;
  const days = cal.data?.days ?? [];
  const lead = days.length ? (new Date(`${days[0].day}T12:00:00Z`).getUTCDay() + 6) % 7 : 0;
  return (
    <QuotesStudioShell
      title="Daily content"
      description="Schedule a Quote of the Day and an Affirmation of the Day for any date. Drafts don't show: publish the quote, or the fallback is used."
      actions={
        <>
          <ButtonLink variant="secondary" to="/admin/studio/import?kind=daily_schedule">
            Import a schedule
          </ButtonLink>
          <a
            className="text-sm font-semibold text-sage-700 hover:underline"
            href={api.quotesStudio.exportUrl("daily.csv", { kind })}
          >
            Export (CSV)
          </a>
        </>
      }
    >
      <Settings onSaved={cal.reload} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {[
          ["quote", "Quote of the Day"],
          ["affirmation", "Affirmation of the Day"],
        ].map(([k, text]) => (
          <button
            key={k}
            type="button"
            aria-pressed={kind === k}
            className={`rounded-full px-3 py-1.5 text-sm ${kind === k ? "bg-charcoal text-white" : "bg-white hover:bg-sage-50"}`}
            onClick={() => setKind(k)}
          >
            {text}
          </button>
        ))}
        <span className="mx-2 h-6 w-px bg-charcoal/10" />
        <Button
          variant="secondary"
          size="sm"
          onClick={() => setOffset((o) => o - 1)}
          aria-label="Previous month"
        >
          ←
        </Button>
        <span className="min-w-36 text-center font-semibold">{monthLabel}</span>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => setOffset((o) => o + 1)}
          aria-label="Next month"
        >
          →
        </Button>
        <Button size="sm" onClick={fill}>
          Fill empty days
        </Button>
        {cal.data && (
          <span className="text-xs text-muted">{cal.data.eligible} eligible quotes</span>
        )}
      </div>
      <div className="overflow-x-auto">
        <ol className="grid min-w-[56rem] grid-cols-7 gap-2" aria-label={`${monthLabel} schedule`}>
          {Array.from({ length: lead }, (_, i) => (
            <li key={`pad-${i}`} aria-hidden />
          ))}
          {days.map((d) => (
            <li
              key={d.day}
              className={`min-h-32 rounded-lg border p-2 text-xs ${d.is_today ? "border-sage-600 bg-sage-50" : "border-charcoal/10 bg-white"} ${d.is_past ? "opacity-70" : ""}`}
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold">{Number(d.day.slice(8))}</span>
                {d.source === "fallback" && <span className="text-muted">auto</span>}
              </div>
              {d.quote ? (
                <p className="mt-1 line-clamp-4">
                  <Link
                    className="hover:underline"
                    to={`/admin/quotes-studio/quotes/${d.quote.id}`}
                  >
                    “{d.quote.text}”
                  </Link>
                </p>
              ) : (
                <p className="mt-1 text-muted">Nothing</p>
              )}
              {d.warning && <StatusBadge status="pending" label="not published" />}
              {!d.is_past && (
                <div className="mt-1 flex gap-2">
                  <button
                    type="button"
                    className="text-sage-700 hover:underline"
                    onClick={() => setPicking(d.day)}
                  >
                    {d.source === "scheduled" ? "Replace" : "Choose"}
                  </button>
                  {d.source === "scheduled" && (
                    <button
                      type="button"
                      className="text-red-700 hover:underline"
                      onClick={async () => {
                        await api.quotesStudio.unschedule(kind, d.day);
                        cal.reload();
                      }}
                    >
                      Remove
                    </button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
      </div>
      {picking && (
        <Modal open title={`Choose for ${picking}`} onClose={() => setPicking(null)}>
          <QuotePicker
            kind={kind === "affirmation" ? "affirmations" : "quotes"}
            onPick={(q) => schedule(picking, q, { replace: true })}
          />
        </Modal>
      )}
    </QuotesStudioShell>
  );
}
