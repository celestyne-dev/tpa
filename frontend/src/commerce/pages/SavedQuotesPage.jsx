import { Bookmark, Trash2 } from "lucide-react";
import { useState } from "react";
import { useShopApi } from "@/components/products/shopApiContext";
import { QuoteGrid } from "@/components/quotes/QuoteCard";
import { savedStore } from "@/components/quotes/savedQuotes";
import { Button, ButtonLink } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { routes } from "@/config/navigation";
import { AccountShell } from "../AccountShell";
import { useLoad } from "../hooks";
import { RequireCustomer } from "../RequireCustomer";

const input = "min-h-11 rounded-full border border-charcoal/15 bg-white px-4 text-sm";

function Boards() {
  const api = useShopApi();
  const boards = useLoad(() => api.quoteBoards(), []);
  const [open, setOpen] = useState(null);
  const board = useLoad(() => (open ? api.quoteBoard(open) : Promise.resolve(null)), [open]);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const create = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await api.createQuoteBoard(name);
      setName("");
      boards.reload();
    } catch (err) {
      setError(err.message || "The board couldn't be created.");
    }
  };
  return (
    <section aria-labelledby="boards-heading" className="mt-14">
      <h2 id="boards-heading" className="font-serif text-2xl">
        Your boards
      </h2>
      <p className="mt-1 text-sm text-muted">Private collections of quotes, only visible to you.</p>
      <form onSubmit={create} className="mt-4 flex flex-wrap gap-2">
        <label htmlFor="new-board" className="sr-only">
          New board name
        </label>
        <input
          id="new-board"
          className={input}
          value={name}
          maxLength={80}
          onChange={(e) => setName(e.target.value)}
          placeholder="New board, e.g. Monday mornings"
        />
        <Button type="submit" disabled={!name.trim()}>
          Create board
        </Button>
      </form>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
      {boards.data?.length > 0 && (
        <ul className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {boards.data.map((b) => (
            <li key={b.id} className="rounded-2xl border border-charcoal/10 bg-white p-4">
              <button
                type="button"
                className="text-left font-semibold hover:text-sage-800"
                onClick={() => setOpen(open === b.id ? null : b.id)}
                aria-expanded={open === b.id}
              >
                {b.name} <span className="font-normal text-muted">· {b.count}</span>
              </button>
              <div className="mt-3 flex gap-2 text-sm">
                <button
                  type="button"
                  className="text-sage-700 hover:underline"
                  onClick={async () => {
                    const next = window.prompt("Rename board", b.name);
                    if (next && next.trim()) {
                      await api.renameQuoteBoard(b.id, next.trim());
                      boards.reload();
                    }
                  }}
                >
                  Rename
                </button>
                <button
                  type="button"
                  className="text-red-700 hover:underline"
                  onClick={async () => {
                    if (window.confirm(`Delete the board “${b.name}”? Saved quotes stay saved.`)) {
                      await api.deleteQuoteBoard(b.id);
                      if (open === b.id) setOpen(null);
                      boards.reload();
                    }
                  }}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {open && board.data && (
        <div className="mt-6">
          <h3 className="font-serif text-xl">{board.data.name}</h3>
          {board.data.items.length ? (
            <QuoteGrid quotes={board.data.items} className="mt-4" />
          ) : (
            <p className="mt-2 text-sm text-muted">No quotes on this board yet.</p>
          )}
        </div>
      )}
    </section>
  );
}

function AddToBoard({ quote, boards, onDone }) {
  const api = useShopApi();
  if (!boards?.length) return null;
  return (
    <label className="mt-2 flex items-center gap-2 text-xs">
      <span className="text-muted">Add to board</span>
      <select
        className="min-h-9 rounded-full border border-charcoal/15 bg-white px-2"
        defaultValue=""
        onChange={async (e) => {
          if (!e.target.value) return;
          await api.addToQuoteBoard(Number(e.target.value), quote.id);
          e.target.value = "";
          onDone?.();
        }}
      >
        <option value="">Choose…</option>
        {boards.map((b) => (
          <option key={b.id} value={b.id}>
            {b.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function SavedList() {
  const api = useShopApi();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [category, setCategory] = useState("");
  const saved = useLoad(
    () =>
      api.savedQuotes({
        q: q || undefined,
        type: type || undefined,
        category: category || undefined,
      }),
    [q, type, category],
  );
  const boards = useLoad(() => api.quoteBoards(), []);
  if (saved.error)
    return <ErrorState title="We couldn't load your saved quotes" onRetry={saved.reload} />;
  const items = saved.data?.items ?? [];
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="saved-search" className="sr-only">
          Search saved quotes
        </label>
        <input
          id="saved-search"
          type="search"
          className={input}
          placeholder="Search saved quotes"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <label className="sr-only" htmlFor="saved-type">
          Type
        </label>
        <select
          id="saved-type"
          className={input}
          value={type}
          onChange={(e) => setType(e.target.value)}
        >
          <option value="">Quotes and affirmations</option>
          <option value="quotes">Saved quotes</option>
          <option value="affirmations">Saved affirmations</option>
        </select>
        {saved.data?.categories?.length > 0 && (
          <>
            <label className="sr-only" htmlFor="saved-category">
              Category
            </label>
            <select
              id="saved-category"
              className={input}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">All categories</option>
              {saved.data.categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.count})
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      {saved.loading ? (
        <p role="status" className="mt-6 text-muted">
          Loading your saved quotes…
        </p>
      ) : items.length === 0 ? (
        <EmptyState
          className="mt-6"
          icon={Bookmark}
          title={q || type || category ? "Nothing matches" : "No saved quotes yet"}
          description="Tap the bookmark on any quote or affirmation to keep it here."
          action={<ButtonLink to={routes.quotes}>Browse quotes</ButtonLink>}
        />
      ) : (
        <ul className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((quote) => (
            <li key={quote.id} className="flex flex-col">
              <QuoteGrid quotes={[quote]} className="!grid-cols-1" />
              <div className="mt-2 flex items-center justify-between gap-2">
                <AddToBoard quote={quote} boards={boards.data} />
                <button
                  type="button"
                  className="inline-flex items-center gap-1 text-xs text-red-700 hover:underline"
                  onClick={async () => {
                    await api.unsaveQuote(quote.id);
                    savedStore.reset();
                    saved.reload();
                  }}
                >
                  <Trash2 aria-hidden className="size-3.5" /> Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Boards />
    </>
  );
}

/** /account/saved-quotes: private favourites and boards (never public). */
export function SavedQuotesPage() {
  return (
    <RequireCustomer>
      {() => (
        <AccountShell title="Saved quotes" path={routes.savedQuotes}>
          <SavedList />
        </AccountShell>
      )}
    </RequireCustomer>
  );
}
