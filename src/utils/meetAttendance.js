import { hoursMinutes } from "./clockTime.js";

// What happened to your own time in a Meet, in one line. Empty before anyone has joined.
export function attendanceLine(m, clockOf) {
  const mins = Math.round(Number(m.recorded_hours || 0) * 60);
  if (m.waiting_for_timer) return "Your stopwatch is keeping this time.";
  if (m.attendance === "Joined" && !m.has_ended) return `Recording your time since ${clockOf(m.joined_at)}`;
  if (m.attendance === "Joined") return "Saving your time.";
  if (mins > 0) return `${hoursMinutes(mins)} recorded`;
  if (m.attendance === "Covered") return "This time was already recorded.";
  if (m.attendance) return "Saving your time.";
  return m.has_ended ? "You did not join, so nothing was recorded." : "";
}

// What Leave says: only time that reached the block is called saved
export const leftLine = (res) => {
  if (res.waiting_for_timer) return "Left. Your stopwatch is keeping this time.";
  if (res.attendance === "Recorded") return "Left. Your time is saved.";
  if (res.attendance === "Covered") return "Left. This time was already recorded.";
  return "Left. Less than a minute is not recorded.";
};
