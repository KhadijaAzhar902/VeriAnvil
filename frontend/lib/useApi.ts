"use client";
import { useCallback, useEffect, useRef, useState } from "react";

type Interval<T> = number | ((data: T | null) => number);

/** Fetch + optional polling. `deps` re-fetch; `interval` may be a function of the latest data (return 0 to stop). */
export function useApi<T>(fn: () => Promise<T>, interval: Interval<T> = 0, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const intervalRef = useRef(interval);
  intervalRef.current = interval;
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const alive = useRef(true);

  const load = useCallback(async () => {
    clearTimeout(timer.current);
    let latest: T | null = null;
    try {
      latest = await fnRef.current();
      if (!alive.current) return;
      setData(latest); setError(null);
    } catch (e) {
      if (!alive.current) return;
      setError(String((e as Error).message ?? e));
    }
    const iv = typeof intervalRef.current === "function" ? intervalRef.current(latest) : intervalRef.current;
    if (iv > 0 && alive.current) timer.current = setTimeout(load, iv);
  }, []);

  useEffect(() => {
    alive.current = true;
    load();
    return () => { alive.current = false; clearTimeout(timer.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, ...deps]);

  return { data, error, reload: load };
}
