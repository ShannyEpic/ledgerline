"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Minimal data hook: load on mount / when deps change, expose reload(), and optionally
 * poll every 2s while `pollWhile(data)` is true (documents that are still extracting).
 */
export function useData<T>(
  load: () => Promise<T>,
  deps: unknown[],
  pollWhile?: (data: T) => boolean,
) {
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<string | null>(null);
  const loadRef = useRef(load);
  const pollRef = useRef(pollWhile);
  useEffect(() => {
    loadRef.current = load;
    pollRef.current = pollWhile;
  });

  const reload = useCallback(async () => {
    try {
      const d = await loadRef.current();
      setData(d);
      setError(null);
      return d;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    const tick = async () => {
      const d = await reload();
      if (!cancelled && d !== undefined && pollRef.current?.(d)) {
        timer = setTimeout(tick, 2000);
      }
    };
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, loading: data === undefined && error === null, reload, setData };
}
