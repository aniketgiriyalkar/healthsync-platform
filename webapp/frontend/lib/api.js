"use client";
import { useEffect, useState } from "react";

/** Minimal fetch hook — every page is a client component reading /api/*. */
export function useApi(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    fetch(path)
      .then((r) => {
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        return r.json();
      })
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [path]);

  return { data, error, loading: !data && !error };
}
