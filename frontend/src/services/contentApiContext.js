import { useMemo } from "react";
import { useDispatch } from "react-redux";

/** The store's content API (the same instance thunks use; tests provide a fake). */
export function useContentApi() {
  const dispatch = useDispatch();
  return useMemo(() => dispatch((_d, _g, extra) => extra.api), [dispatch]);
}
