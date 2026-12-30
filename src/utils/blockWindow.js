// A block's hours on one day, in minutes from that day's midnight. A block that ends before it
// starts runs into the next morning: 22:00-02:00 is 1320 to 1560 on its own day, and -120 to 120
// on the next. null when the block has no times.
// Bug this guards: the dashboard compared the two clock times as they stood, so a night block
// read "Not logged" from its first minute, and again after midnight while it was still running.
import { spanMins, toMin } from "./clockTime.js";

export function blockWindowOn(block, iso) {
  if (!block?.start_time || !block?.end_time) return null;
  const fromLastNight = !!(iso && block.work_date && block.work_date < iso);
  const s = toMin(block.start_time) - (fromLastNight ? 1440 : 0);
  return { s, e: s + spanMins(block.start_time, block.end_time) };
}
