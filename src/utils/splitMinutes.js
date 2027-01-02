// Dividing one Work Session's minutes between projects. The shares always add up to the
// entry, so an hour worked is never booked twice. omnitrack/utils/time_split.py is the server's.
import { toMin, spanMins } from "./clockTime.js";

export const entryMinutes = (hours) => Math.round((Number(hours) || 0) * 60);

// Whole minutes, as even as they go; the first share takes what is over
export const evenShares = (total, n) => {
  const each = Math.floor(total / n);
  return Array.from({ length: n }, (_, i) => (i ? each : total - each * (n - 1)));
};

// What is left on the entry itself once the other projects have theirs
export const firstShare = (total, others) => total - others.reduce((sum, m) => sum + (Number(m) || 0), 0);

// [[from, to]] in minutes since midnight: the shares end to end over the entry's own clock span
export const shareTimes = (from, to, minutes) => {
  const start = toMin(from), span = spanMins(from, to);
  const total = minutes.reduce((a, b) => a + b, 0);
  let done = 0;
  const at = () => Math.round(start + (total ? (span * done) / total : 0)) % 1440;
  return minutes.map((m) => { const a = at(); done += m; return [a, at()]; });
};
