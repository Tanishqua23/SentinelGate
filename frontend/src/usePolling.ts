import { useEffect, useRef, useState } from "react";

/** Polls `fn` every `ms`, keeping the last good value so the UI never flickers empty. */
export function usePolling<T>(fn: () => Promise<T>, ms: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    const run = () => fnRef.current().then((d) => alive && (setData(d), setError(null)))
      .catch((e: Error) => alive && setError(e.message));
    run();
    const id = setInterval(run, ms);
    return () => { alive = false; clearInterval(id); };
  }, [ms, tick]);
  return { data, error, refresh: () => setTick((t) => t + 1) };
}
