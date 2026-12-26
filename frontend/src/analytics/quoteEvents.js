import { useCallback } from "react";
import { siteConfig } from "@/config/site";
import { useSite } from "@/hooks/useContent";
import { statisticsDecision, usePrivacyChoice } from "@/privacy/choices";
import { beacon, shouldTrack } from "./pageViews";

/**
 * Anonymous quote interaction counters (copy, share-button clicks, downloads). The server
 * keeps daily totals only: no identifier, address or account is sent or stored, and a
 * share click is never treated as a confirmed share. Same rules as page views: Do Not
 * Track, Global Privacy Control and the visitor's Cookie settings are respected.
 */
export function useQuoteEvent() {
  const privacy = useSite().data?.privacy;
  const choice = usePrivacyChoice();
  const { allowed, consent } = statisticsDecision(privacy, choice);
  return useCallback(
    (event, { quote, collection } = {}) => {
      if (!allowed || typeof window === "undefined") return false;
      if (!shouldTrack(window.location.pathname)) return false;
      const body = JSON.stringify({
        event,
        quote,
        collection,
        ...(consent ? { consent: true } : {}),
      });
      return beacon.send(`${siteConfig.apiBaseUrl}/analytics/quote-event`, body);
    },
    [allowed, consent],
  );
}
