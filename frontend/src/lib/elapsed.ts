// How long a case has been in its current status, for the "Checking · 0:42" timers (Task 17).
import { useEffect, useState } from "react";

/** Milliseconds since the epoch, or null for a missing or unparseable timestamp. */
export function parseTime(value: string | null | undefined): number | null {
  if (!value) return null;
  const ms = Date.parse(value);
  return Number.isNaN(ms) ? null : ms;
}

/** m:ss, never negative (a browser clock behind the server shows 0:00). */
export function formatElapsed(ms: number): string {
  const seconds = Math.floor(Math.max(0, ms) / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/** The current time, re-read every second so timers tick without new data from the API. */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

/** Elapsed milliseconds since `since` (never negative), or null when `since` is unusable. */
export function useElapsed(since: string | null | undefined): number | null {
  const now = useNow();
  const start = parseTime(since);
  return start === null ? null : Math.max(0, now - start);
}
