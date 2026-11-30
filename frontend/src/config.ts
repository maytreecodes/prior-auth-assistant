// How often the UI re-reads a case (or the queue) while the agent is still working on it.
export const POLL_MS = import.meta.env.MODE === "test" ? 40 : 2000;

/** Statuses the agent is still working in: the UI keeps polling until the case leaves them. */
export const WORKING = new Set(["NEW", "CHECKING"]);
