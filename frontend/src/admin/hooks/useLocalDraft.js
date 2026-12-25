import { useEffect, useState } from "react";

function read(key) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function write(key, value) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage full or unavailable: recovery is a convenience, never required.
  }
}

/**
 * Draft recovery in this browser: while ``dirty``, ``value`` is kept under ``key``
 * (with ``version``, e.g. the record's lock version). ``recovered`` is a stored copy
 * from an earlier visit for the same version, offered once; ``clear()`` forgets it
 * (call after saving or discarding). Nothing is ever sent to the server from here.
 */
export function useLocalDraft(key, value, { dirty, version }) {
  const [recovered, setRecovered] = useState(() => {
    const stored = read(key);
    return stored && stored.version === version ? stored.value : null;
  });
  useEffect(() => {
    if (dirty) write(key, { version, value, saved_at: new Date().toISOString() });
  }, [key, value, dirty, version]);
  const clear = () => {
    write(key, null);
    setRecovered(null);
  };
  return { recovered, clear, dismiss: () => setRecovered(null) };
}
