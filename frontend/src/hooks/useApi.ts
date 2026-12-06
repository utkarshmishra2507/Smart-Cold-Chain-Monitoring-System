import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

interface State<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  lastUpdated: Date | null;
}

/**
 * Load data and optionally refresh it periodically. Polling pauses while the tab is hidden and
 * keeps showing the last good data (with the error) if a refresh fails.
 */
export function useApi<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: unknown[],
  options: { refreshMs?: number; enabled?: boolean } = {},
) {
  const { refreshMs, enabled = true } = options;
  const [state, setState] = useState<State<T>>({ data: undefined, error: null, loading: enabled, lastUpdated: null });
  const loaderRef = useRef(loader);
  loaderRef.current = loader;
  const controllerRef = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await loaderRef.current(controller.signal);
      if (!controller.signal.aborted) setState({ data, error: null, loading: false, lastUpdated: new Date() });
    } catch (err) {
      if (controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      const message = err instanceof ApiError ? err.detail : err instanceof Error ? err.message : String(err);
      setState((s) => ({ ...s, error: message, loading: false }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    if (!enabled) return;
    void load();
    if (!refreshMs) return () => controllerRef.current?.abort();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, refreshMs);
    return () => {
      window.clearInterval(id);
      controllerRef.current?.abort();
    };
  }, [load, refreshMs, enabled]);

  return { ...state, reload: load };
}

/** Run a mutation with busy/error state. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <R,>(fn: () => Promise<R>): Promise<R | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : err instanceof Error ? err.message : String(err));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, setError, run };
}
