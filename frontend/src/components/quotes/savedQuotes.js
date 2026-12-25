import { useCallback, useEffect, useSyncExternalStore } from "react";
import { useShopApi } from "@/components/products/shopApiContext";
import { useCustomer } from "@/hooks/useShop";

/**
 * Saved quotes. Signed in: kept in the account (private; erased with the account).
 * Not signed in: kept only in this browser (localStorage key below, a functional
 * feature the visitor asked for; nothing is sent anywhere) and added to the account
 * after signing in.
 */
export const GUEST_KEY = "tpa:saved-quotes";
const listeners = new Set();
let ids = null; // Set of public quote ids
let synced = false;
const EMPTY = new Set();

function readGuest() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(GUEST_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((v) => typeof v === "string").slice(0, 500) : [];
  } catch {
    return [];
  }
}

function writeGuest(list) {
  try {
    window.localStorage.setItem(GUEST_KEY, JSON.stringify(list.slice(0, 500)));
  } catch {
    /* storage refused: favourites last for this visit */
  }
}

function emit(next) {
  ids = next;
  for (const fn of listeners) fn();
}

export const savedStore = {
  subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  snapshot() {
    if (ids === null && typeof window !== "undefined") ids = new Set(readGuest());
    return ids ?? EMPTY;
  },
  server: () => EMPTY,
  reset() {
    ids = null;
    synced = false;
  },
};

export function useSavedQuotes() {
  const api = useShopApi();
  const { isSignedIn, isLoading } = useCustomer();
  const saved = useSyncExternalStore(savedStore.subscribe, savedStore.snapshot, savedStore.server);

  useEffect(() => {
    if (!isSignedIn || synced) return;
    synced = true;
    const guest = readGuest();
    const load = guest.length ? api.mergeSavedQuotes(guest) : api.savedQuotes({});
    load
      .then((res) => {
        writeGuest([]);
        emit(new Set(res.data?.ids ?? []));
      })
      .catch(() => {
        synced = false;
      });
  }, [api, isSignedIn]);

  const toggle = useCallback(
    async (quoteId) => {
      const previous = savedStore.snapshot();
      const has = previous.has(quoteId);
      const next = new Set(previous);
      if (has) next.delete(quoteId);
      else next.add(quoteId);
      emit(next);
      if (!isSignedIn) {
        writeGuest([...next]);
        return !has;
      }
      try {
        const res = has ? await api.unsaveQuote(quoteId) : await api.saveQuote(quoteId);
        emit(new Set(res.data?.ids ?? [...next]));
      } catch {
        emit(previous); // not saved: show the real state again
        return has;
      }
      return !has;
    },
    [api, isSignedIn],
  );

  return { saved, isSaved: (id) => saved.has(id), toggle, isSignedIn, isLoading };
}
