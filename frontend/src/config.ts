// How often the UI re-reads a case (or the queue) while the agent is still working on it.
export const POLL_MS = import.meta.env.MODE === "test" ? 40 : 2000;

/** Statuses the agent is still working in: the UI keeps polling until the case leaves them. */
export const WORKING = new Set(["NEW", "CHECKING"]);

/** Task 17: a working case older than this shows "taking longer than usual" (free model: 1–3 min). */
export const SLOW_AFTER_MS = 15_000;
/** Task 17: a working case older than this shows "may be stuck: check the worker". */
export const STUCK_AFTER_MS = 180_000;
